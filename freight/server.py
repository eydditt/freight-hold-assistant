"""Local HTTP staff application and background transport worker."""
import argparse
from collections import deque
from getpass import getpass
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

from . import ui
from .domain import BOX, Freight, clean
from .extract import read_pages
from .tickets import Store, Telegram, ROLES, REVIEWERS, check_password, dispatch, poll, reminders

APP = Path(__file__).resolve().parents[1]
USERNAME = re.compile(r"[a-z][a-z0-9_.-]{1,39}")
MAIL = re.compile(r"[a-zA-Z0-9_.+\-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
FILES = {"case": ("company_files/closed_cases", ".pdf"), "procedure": ("company_files/procedures", ".pdf"),
         "document": ("exports/documents", ".pdf"), "email": ("exports/emails", ".eml")}

def config():
    path = APP / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"'))
    return os.environ

class App:
    def __init__(self, store, freight, port, minutes, synthetic, smtp_port=1026):
        self.store, self.freight, self.port, self.minutes = store, freight, port, minutes
        self.smtp_port = smtp_port
        self.synthetic = synthetic
        self.attempts = deque()
        self.login_lock = threading.Lock()

    def worker(self, api, stop):
        last = 0
        retry_at = 0
        while not stop.wait(2):
            if api and time.monotonic() >= retry_at:
                try:
                    poll(self.store, self.freight, api)
                except (OSError, ValueError, sqlite3.Error, KeyError):
                    retry_at = time.monotonic() + 8
                try:
                    while dispatch(self.store, api):
                        if stop.is_set():
                            break
                except (OSError, ValueError, sqlite3.Error):
                    retry_at = time.monotonic() + 8
            if time.monotonic() - last >= 10:
                try:
                    reminders(self.store, self.minutes, self.port, self.smtp_port)
                except (OSError, ValueError, sqlite3.Error):
                    pass
                last = time.monotonic()

def user_values(data):
    name, password, role, email = (data.get(k, "") for k in ("name", "password", "role", "email"))
    if not USERNAME.fullmatch(name) or not 12 <= len(password) <= 200 or role not in ROLES or not MAIL.fullmatch(email):
        raise ValueError("Use a valid username and staff mailbox, a listed role, and a 12–200 character password.")
    return name, password, role, email

def handler(app):
    class Handler(BaseHTTPRequestHandler):
        timeout = 12

        def log_message(self, *_):
            # URLs may contain private search terms. Only controlled audit events are persisted.
            pass

        def reply(self, status, content, kind="text/html; charset=utf-8", headers=None):
            body = content.encode() if isinstance(content, str) else content
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def redirect(self, path, cookie=None):
            headers = {"Location": path}
            if cookie is not None:
                headers["Set-Cookie"] = "freight=" + cookie + "; Path=/; HttpOnly; SameSite=Strict" + ("; Max-Age=0" if not cookie else "")
            self.reply(303, b"", headers=headers)

        def token(self):
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", ""))
            except Exception:
                return ""
            return cookie["freight"].value[:150] if "freight" in cookie else ""

        def page(self, who, title, body, status=200):
            pending = 0
            if who:
                with app.store.db() as db:
                    pending = sum(t["status"] == "Pending review" for t in app.store.visible(db, who))
            self.reply(status, ui.frame(title, body, who, pending))

        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path
            if path in ("/style.css", "/counts.js"):
                kind = "text/css" if path.endswith(".css") else "application/javascript"
                return self.reply(200, (APP / "static" / path[1:]).read_bytes(), kind)
            who = app.store.identity(self.token())
            if not who:
                return self.page(None, "Staff sign-in", ui.login()) if path == "/login" else self.redirect("/login")
            if path == "/login":
                return self.redirect("/")
            if who["role"] == "admin":
                if path == "/":
                    return self.redirect("/admin")
                if path == "/admin":
                    with app.store.db() as db:
                        users = db.execute("SELECT name,role FROM users ORDER BY name").fetchall()
                        links = db.execute("SELECT chat FROM links").fetchall()
                    return self.page(who, "Administration", ui.admin(who, app.freight.catalog.values(), users, links))
                return self.page(who, "Access denied", "", 403)
            if path in ("/", "/pending"):
                with app.store.db() as db:
                    tickets = app.store.visible(db, who)
                if path == "/pending":
                    return self.reply(200, json.dumps({"pending": sum(t["status"] == "Pending review" for t in tickets)}), "application/json")
                return self.page(who, "Review queue", ui.queue(tickets, app.minutes))
            if path in ("/shipments", "/assistant"):
                query = parse_qs(url.query).get("q", [""])[0][:600]
                label = "Job, container or bill of lading" if path == "/shipments" else "Ask about a procedure, past case or ticket"
                body = f'<section class="card"><form class="search" method="get"><label>{label}<input name="q" value="{ui.h(query)}" required maxlength="600"></label><button>Search</button></form></section>'
                if query and path == "/shipments":
                    job = app.freight.resolve(query)
                    if job:
                        boxes = {clean(m.group()) for m in BOX.finditer(query)}
                        body += ui.shipment(app.freight.shipment(job, boxes))
                    else:
                        body += '<section class="card">No unique shipment matches that reference.</section>'
                if query and path == "/assistant":
                    if re.search(r"\btickets?\b|overdue|review queue|tiket|tertunggak", query, re.I):
                        with app.store.db() as db:
                            found = re.search(r"(?:#|\btickets?\s+|\btiket\s+)(\d+)\b", query, re.I)
                            tickets = app.store.visible(db, who, int(found[1]) if found else None)
                        if re.search(r"overdue|tertunggak", query, re.I):
                            tickets = [t for t in tickets if t["status"] == "Pending review" and time.time()-t["created"] > app.minutes*60]
                        body += '<section class="card"><h2>Visible tickets</h2>' + ui.ticket_rows(tickets, app.minutes) + "</section>"
                    else:
                        body += ui.references(app.freight.search(query))
                return self.page(who, "Shipment evidence" if path == "/shipments" else "Staff assistant", body)
            if match := re.fullmatch(r"/ticket/(\d{1,10})", path):
                ticket = int(match[1])
                with app.store.db() as db:
                    rows = app.store.visible(db, who, ticket)
                    events = db.execute("SELECT * FROM audit WHERE ticket=? ORDER BY id", (ticket,)).fetchall()
                return self.page(who, f"Ticket #{ticket:04d}", ui.ticket(rows[0], events, who)) if rows else self.page(who, "Ticket unavailable", "", 404)
            if path.startswith("/source/"):
                return self.source(who, path)
            return self.page(who, "Page unavailable", "", 404)

        def source(self, who, path):
            parts = path.split("/")
            if len(parts) != 4 or parts[2] not in FILES:
                return self.page(who, "Source unavailable", "", 404)
            directory, extension = FILES[parts[2]]
            name = unquote(parts[3])
            if not re.fullmatch(r"[\w.-]+" + re.escape(extension), name):
                return self.page(who, "Source unavailable", "", 404)
            folder = (app.freight.root / directory).resolve()
            source = (folder / name).resolve()
            if source.parent != folder or not source.is_file() or source.stat().st_size > 25_000_000:
                return self.page(who, "Source unavailable", "", 404)
            if parts[2] == "document" and name not in {d["file"] for docs in app.freight.documents.values() for d in docs}:
                return self.page(who, "Source unavailable", "", 404)
            if parts[2] == "email":
                from email import policy
                from email.parser import BytesParser
                mail = BytesParser(policy=policy.default).parsebytes(source.read_bytes())
                text = mail.get_body(preferencelist=("plain",))
                return self.page(who, "Restricted evidence", f'<section class="card"><h2>{ui.h(mail["subject"])}</h2><pre>{ui.h(text.get_content() if text else "")}</pre></section>')
            return self.reply(200, source.read_bytes(), "application/pdf", {"Content-Disposition": "inline"})

        def do_POST(self):
            authority = self.headers.get("Host", "")
            if authority not in {f"127.0.0.1:{app.port}", f"localhost:{app.port}"}:
                return self.reply(403, "Request denied.", "text/plain")
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + authority:
                return self.reply(403, "Request denied.", "text/plain")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16_384 and self.path != "/login":
                    raise ValueError()
                if not 0 <= length <= 16_384:
                    raise ValueError()
                raw = self.rfile.read(length).decode()
                data = {k: v[0] for k, v in parse_qs(raw, max_num_fields=24).items()}
            except (ValueError, UnicodeError):
                return self.reply(400, "Invalid form.", "text/plain")
            if self.path == "/login":
                with app.login_lock:
                    now = time.monotonic()
                    while app.attempts and app.attempts[0] < now - 60:
                        app.attempts.popleft()
                    if len(app.attempts) >= 12:
                        return self.page(None, "Try again in one minute", ui.login(), 429)
                    app.attempts.append(now)
                with app.store.db() as db:
                    user = db.execute("SELECT * FROM users WHERE name=?", (data.get("name"),)).fetchone()
                if user and len(data.get("password", "")) <= 200 and check_password(data.get("password", ""), user["password"]):
                    return self.redirect("/", app.store.session(user["name"]))
                return self.page(None, "Sign-in failed", ui.login(), 401)
            who = app.store.identity(self.token())
            if not who or not __import__("hmac").compare_digest(who["csrf"].encode(), data.get("csrf", "").encode()):
                return self.page(who, "Request denied", "", 403)
            try:
                if self.path == "/logout":
                    with app.store.db() as db:
                        db.execute("DELETE FROM sessions WHERE token=?", (app.store.digest(self.token()),))
                    return self.redirect("/login", "")
                if match := re.fullmatch(r"/ticket/(\d{1,10})", self.path):
                    app.store.act(who, int(match[1]), data.get("action"), data.get("value", ""), app.synthetic)
                    return self.redirect(self.path)
                if self.path.startswith("/admin/") and who["role"] == "admin":
                    return self.administration(who, data)
            except PermissionError as error:
                return self.page(who, "Access denied", f"<p>{ui.h(error)}</p>", 403)
            except (ValueError, sqlite3.IntegrityError) as error:
                message = str(error) if isinstance(error, ValueError) else "Account or reference already exists."
                return self.page(who, "Check the request", f"<p>{ui.h(message)}</p>", 400)
            return self.page(who, "Request denied", "", 403)

        def administration(self, who, data):
            name = data.get("name", "")
            if self.path == "/admin/user":
                app.store.new_user(*user_values(data), actor=who["name"])
            elif self.path == "/admin/role":
                role = data.get("role")
                if role not in ROLES or name == who["name"]:
                    raise ValueError("Choose another account and a valid role.")
                with app.store.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if not db.execute("UPDATE users SET role=? WHERE name=?", (role, name)).rowcount:
                        raise ValueError("Unknown account.")
                    if role != "operations":
                        db.execute("UPDATE tickets SET owner=NULL WHERE owner=?", (name,))
                    db.execute("DELETE FROM sessions WHERE name=?", (name,))
                    app.store.audit(db, who["name"], "Role updated: " + name)
            elif self.path in {"/admin/link", "/admin/unlink"}:
                chat, party = data.get("chat", ""), data.get("party", "").upper()
                if not re.fullmatch(r"[1-9]\d{1,18}", chat):
                    raise ValueError("Enter a private chat ID.")
                with app.store.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if self.path == "/admin/unlink":
                        db.execute("DELETE FROM links WHERE chat=?", (chat,))
                        app.store.audit(db, who["name"], "Removed chat link")
                    else:
                        if data.get("verified") != "yes" or party not in app.freight.parties.values():
                            raise ValueError("Independently verify the customer and enter an existing party code.")
                        db.execute("INSERT OR REPLACE INTO links VALUES(?,?,?)", (chat, party, who["name"]))
                        app.store.audit(db, who["name"], "Verified chat link")
            elif self.path == "/admin/reload":
                # Rebuild from locally approved source files and swap the complete snapshot.
                if not app.synthetic:
                    pages, _ = read_pages(app.freight.root, ocr=False)
                    for key, value in app.freight.pages.items():
                        if key.startswith("documents/"):
                            pages[key] = value
                    app.freight = Freight(app.freight.root, pages)
                with app.store.db() as db:
                    app.store.audit(db, who["name"], "Procedure register reloaded")
            else:
                return self.page(who, "Page unavailable", "", 404)
            return self.redirect("/admin")
    return Handler

def main():
    env = config()
    args = argparse.ArgumentParser()
    args.add_argument("--create-user", nargs=3, metavar=("USERNAME", "ROLE", "MAILBOX"))
    args.add_argument("--synthetic", action="store_true", help="Use only built-in fictional data for safe recording or a live Telegram demo.")
    args.add_argument("--no-ocr", action="store_true")
    args.add_argument("--port", type=int, default=int(env.get("APP_PORT", "8090")))
    options = args.parse_args()
    data_root = Path(env.get("DATA_ROOT", str(APP.parent)))
    store = Store(APP / "runtime" / ("synthetic.sqlite3" if options.synthetic else "staff.sqlite3"))
    if options.create_user:
        name, role, mailbox = options.create_user
        password = getpass("Password (12+ characters): ")
        if password != getpass("Repeat password: "):
            raise SystemExit("Passwords differ.")
        store.new_user(*user_values(dict(name=name, role=role, email=mailbox, password=password)))
        return
    with store.db() as db:
        if not db.execute("SELECT 1 FROM users").fetchone():
            raise SystemExit("Create the staff accounts first. See README.")
    if options.synthetic:
        from .synthetic import make_freight
        freight = make_freight(APP / "runtime/synthetic-data")
    else:
        pages, stats = read_pages(data_root, ocr=not options.no_ocr)
        freight = Freight(data_root, pages)
        print("Local index built:", len(freight.jobs), "shipments;", stats, flush=True)
    base = env.get("TELEGRAM_BASE", "http://127.0.0.1:8082")
    token = env.get("TELEGRAM_BOT_TOKEN", "local-simulator")
    api = Telegram(base, token, options.synthetic)
    minutes = float(env.get("REVIEW_REMINDER_MINUTES", "120"))
    if minutes < 0:
        raise SystemExit("Reminder minutes must be zero or greater.")
    app = App(store, freight, options.port, minutes, options.synthetic, int(env.get("SMTP_PORT", "1026")))
    stop = threading.Event()
    worker = threading.Thread(target=app.worker, args=(api, stop), daemon=True)
    with ThreadingHTTPServer(("127.0.0.1", options.port), handler(app)) as server:
        worker.start()
        print(f"Port Desk: http://127.0.0.1:{options.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            worker.join(timeout=25)

if __name__ == "__main__":
    main()
