"""Ticket state, identity checks and persistent transport queues."""
import hashlib
import hmac
from http.client import HTTPConnection, HTTPSConnection
import json
import re
import secrets
import smtplib
import sqlite3
import time
from contextlib import contextmanager
from email.message import EmailMessage
from urllib.parse import urlsplit

from .domain import CAUSES, DD, INJECTION, BOX, clean

PROMPT_VERSION = "freight-draft-v1"
ROLES = {"operations", "supervisor", "admin"}
REVIEWERS = {"operations", "supervisor"}
NEXT_STEP = {
    "classification": "Our team will check the commodity description and supporting product documents.",
    "valuation": "Our team will review the commercial invoice and proof of payment.",
    "exam": "Our team will confirm the examination arrangements.",
    "permit": "Our team will verify the agency approval and any outstanding documents.",
    "duty": "Our team will confirm the assessment and payment status.",
    "delivery": "Our team will check the carrier's release requirements.",
    "mismatch": "Our team will confirm which document needs correction.",
    "congestion": "Our team will check the next available terminal slot.",
    "vessel": "Our team will confirm the revised vessel schedule.",
    "haulier": "Our team will check collection arrangements.",
    "cutoff": "Our team will check the next available booking.",
    "vgm": "Our team will confirm the required weight submission.",
    "k2": "Our team will review the export declaration query.",
    "export_permit": "Our team will verify the outstanding export approval.",
    "rolled": "Our team will confirm the carrier's revised sailing.",
    "empty": "Our team will check empty-container availability.",
}

def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return salt + ":" + digest.hex()

def check_password(password, encoded):
    return hmac.compare_digest(password_hash(password, encoded.split(":")[0]), encoded)

class Store:
    def __init__(self, path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.recover()

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def recover(self):
        with self.db() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, password TEXT NOT NULL,
                role TEXT NOT NULL, email TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, name TEXT REFERENCES users(name),
                csrf TEXT NOT NULL, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS links(chat TEXT PRIMARY KEY, party TEXT NOT NULL, verified_by TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, update_id INTEGER UNIQUE,
                chat TEXT NOT NULL, party TEXT, job TEXT, owner TEXT REFERENCES users(name),
                status TEXT NOT NULL, reason TEXT, draft TEXT, approved TEXT, evidence TEXT NOT NULL,
                created REAL NOT NULL, reminder TEXT DEFAULT '', approved_by TEXT, approved_at REAL);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ticket INTEGER, who TEXT NOT NULL,
                action TEXT NOT NULL, ts REAL NOT NULL, revision TEXT);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            db.execute("UPDATE tickets SET status='Delivery uncertain' WHERE status='Sending'")
            db.execute("UPDATE tickets SET reminder='uncertain' WHERE reminder='sending'")

    def audit(self, db, user, action, ticket=None, revision=None):
        db.execute("INSERT INTO audit(ticket,who,action,ts,revision) VALUES(?,?,?,?,?)",
                   (ticket, user, action, time.time(), revision))

    def new_user(self, name, password, role, email, actor="bootstrap"):
        with self.db() as db:
            db.execute("INSERT INTO users VALUES(?,?,?,?)", (name, password_hash(password), role, email))
            self.audit(db, actor, "Created account: " + name)

    def session(self, name):
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (self.digest(token), name, csrf, time.time()+28800))
        return token

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def identity(self, token):
        with self.db() as db:
            return db.execute("""SELECT users.name,users.role,sessions.csrf FROM sessions JOIN users USING(name)
                                 WHERE token=? AND expires>?""", (self.digest(token), time.time())).fetchone()

    def visible(self, db, user, ticket=None):
        if user["role"] not in REVIEWERS:
            return []
        clauses, params = [], []
        if user["role"] == "operations":
            clauses.append("owner=?")
            params.append(user["name"])
        if ticket is not None:
            clauses.append("id=?")
            params.append(ticket)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        return db.execute("SELECT * FROM tickets" + where + " ORDER BY id DESC LIMIT 200", params).fetchall()

    def intake(self, freight, update):
        update_id = update["update_id"]
        message = update.get("message") or {}
        chat_data = message.get("chat") or {}
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            setting = db.execute("SELECT value FROM settings WHERE key='offset'").fetchone()
            if setting and int(setting["value"]) > update_id:
                return
            if "id" in chat_data and chat_data.get("type", "private") == "private":
                chat = str(chat_data["id"])
                link = db.execute("SELECT party FROM links WHERE chat=?", (chat,)).fetchone()
                text = str(message.get("text") or "")[:4096]
                job = freight.resolve(text) if link and not INJECTION.search(text) else None
                if job and freight.jobs[job]["party"] != link["party"]:
                    job = None
                ending = ""
                draft = None
                evidence = {}
                recent = db.execute("SELECT count(*) FROM tickets WHERE chat=? AND created>?",
                                    (chat, time.time() - 60)).fetchone()[0]
                if recent >= 8:
                    ending = "Sender rate limit reached; review manually."
                    job = None
                elif not link or not job:
                    ending = "Verify the customer and shipment reference through the approved channel."
                elif not message.get("text"):
                    ending = "A staff member must review this attachment or unsupported message type."
                else:
                    requested = {clean(m.group()) for m in BOX.finditer(text)}
                    evidence = freight.shipment(job, requested)
                    cause = evidence["primary"]
                    dd = DD.search(text)
                    if dd and evidence["dd"] and (requested or len(evidence["dd"]) == 1):
                        lines = [f"{row['days']} day(s) above {row['free']} free days: estimated MYR {row['amount']:.2f}."
                                 for row in evidence["dd"]]
                        draft = " ".join(lines) + " Our team will confirm the billing and responsibility against movement records."
                    elif dd:
                        ending = "Confirm the container, movement dates and tariff before giving a charge."
                    elif cause:
                        draft = f"Available shipment records indicate {CAUSES[cause][0]}. {NEXT_STEP[cause]}"
                    else:
                        ending = "Current records have conflicting or insufficient evidence for a supported response."
                    if cause or dd:
                        evidence["reference"] = freight.search((CAUSES[cause][0] if cause else "") + (" demurrage" if dd else ""))
                owner = db.execute("SELECT name FROM users WHERE role='operations' ORDER BY name LIMIT 1").fetchone()
                cursor = db.execute("""INSERT OR IGNORE INTO tickets(update_id,chat,party,job,owner,status,reason,draft,evidence,created)
                              VALUES(?,?,?,?,?,?,?,?,?,?)""",
                            (update_id, chat, link["party"] if link else None, job, owner["name"] if owner else None,
                             "Pending review" if draft else "Manual reply needed", ending, draft,
                             json.dumps(evidence), time.time()))
                if cursor.rowcount:
                    self.audit(db, "telegram-worker", "Intake " + PROMPT_VERSION, cursor.lastrowid)
            db.execute("""INSERT INTO settings VALUES('offset',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                       (str(update_id + 1),))

    def act(self, user, ticket, action, value, synthetic=False):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            visible = self.visible(db, user, ticket)
            if not visible:
                raise PermissionError("Ticket access denied.")
            row = visible[0]
            if action == "reassign" and user["role"] == "supervisor":
                if not db.execute("SELECT 1 FROM users WHERE name=? AND role='operations'", (value,)).fetchone():
                    raise ValueError("Select an operations reviewer.")
                db.execute("UPDATE tickets SET owner=? WHERE id=?", (value, ticket))
                self.audit(db, user["name"], "Reassigned to " + value, ticket)
            elif action == "close" and row["status"] in {"Sent", "Rejected", "Manual reply needed", "Delivery uncertain", "Ownership changed"}:
                db.execute("UPDATE tickets SET status='Closed' WHERE id=?", (ticket,))
                self.audit(db, user["name"], "Closed", ticket)
            elif row["status"] in {"Pending review", "Manual reply needed"} and action in {"approve", "reject"}:
                if action == "reject":
                    db.execute("UPDATE tickets SET status='Rejected' WHERE id=?", (ticket,))
                    self.audit(db, user["name"], "Rejected", ticket)
                    return
                if not row["job"]:
                    raise PermissionError("Verify ownership before a shipment reply.")
                value = value.strip()
                if not value or len(value) > 1200:
                    raise ValueError("A reply must be 1 to 1,200 characters.")
                live_choice = "Our operations team is reviewing this synthetic demo shipment."
                if synthetic and value not in {row["draft"], live_choice}:
                    raise ValueError("Live demo replies must use the generated wording or the synthetic status sentence.")
                if INJECTION.search(value) or any(sign in value for sign in ("@", "http://", "https://")):
                    raise ValueError("Remove contact details, URLs, or instruction-like text.")
                if re.search(r"(?<!\w)(?:\+?\d[\d -]{8,}\d)(?!\w)", value):
                    raise ValueError("Remove identity or phone numbers.")
                db.execute("UPDATE tickets SET status='Approved',approved=?,approved_by=?,approved_at=? WHERE id=?",
                           (value, user["name"], time.time(), ticket))
                self.audit(db, user["name"], "Approved with edit" if row["draft"] != value else "Approved",
                           ticket, json.dumps({"draft": row["draft"], "approved": value}))
            else:
                raise ValueError("This action is unavailable for the ticket state.")

class Telegram:
    def __init__(self, base, token, synthetic=False):
        if base not in {"http://host.docker.internal:8082", "https://api.telegram.org"} and not re.fullmatch(
                r"http://127\.0\.0\.1:[1-9]\d{0,4}", base):
            raise ValueError("Choose the simulator base or the official Telegram endpoint.")
        if base.startswith("https") and not synthetic:
            raise ValueError("Live Telegram is restricted to the synthetic demo.")
        if not token or not all(ch.isascii() and (ch.isalnum() or ch in "_:-") for ch in token):
            raise ValueError("Invalid bot token format.")
        self.base = urlsplit(base)
        self.path = "/bot" + token + "/"

    def call(self, method, **data):
        connect = HTTPSConnection if self.base.scheme == "https" else HTTPConnection
        conn = connect(self.base.hostname, self.base.port, timeout=7)
        try:
            conn.request("POST", self.path + method, body=json.dumps(data),
                         headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status == 429:
                raise TelegramThrottle()
            body = json.loads(response.read(4_000_000))
            if not body.get("ok"):
                raise ValueError("Telegram declined the request.")
            return body["result"]
        finally:
            conn.close()

class TelegramThrottle(ValueError):
    pass

def poll(store, freight, api):
    with store.db() as db:
        setting = db.execute("SELECT value FROM settings WHERE key='offset'").fetchone()
    updates = api.call("getUpdates", offset=int(setting["value"]) if setting else 0, limit=30, timeout=0)
    for update in sorted(updates, key=lambda item: item["update_id"]):
        store.intake(freight, update)

def dispatch(store, api):
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM tickets WHERE status='Approved' ORDER BY id LIMIT 1").fetchone()
        if not row:
            return False
        current = db.execute("SELECT party FROM links WHERE chat=?", (row["chat"],)).fetchone()
        if not current or current["party"] != row["party"]:
            db.execute("UPDATE tickets SET status='Ownership changed' WHERE id=?", (row["id"],))
            store.audit(db, "telegram-worker", "Send prevented: chat link changed", row["id"])
            return True
        db.execute("UPDATE tickets SET status='Sending' WHERE id=?", (row["id"],))
    # Hold the link write lock across the final check and bounded send. A crash
    # leaves 'Sending' durable and requires reconciliation, avoiding auto-resend.
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT party FROM links WHERE chat=?", (row["chat"],)).fetchone()
        if not current or current["party"] != row["party"]:
            state = "Ownership changed"
        else:
            try:
                api.call("sendMessage", chat_id=int(row["chat"]), text=row["approved"])
                state = "Sent"
            except TelegramThrottle:
                state = "Approved"
            except (OSError, ValueError):
                state = "Delivery uncertain"
        db.execute("UPDATE tickets SET status=? WHERE id=?", (state, row["id"]))
        store.audit(db, "telegram-worker", state, row["id"])
    return state != "Approved"

def reminders(store, minutes, web_port, smtp_port=1026):
    cutoff = time.time() - minutes * 60
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT t.id,u.email FROM tickets t JOIN users u ON t.owner=u.name
                            WHERE status='Pending review' AND created<? AND reminder='' ORDER BY t.id LIMIT 1""",
                         (cutoff,)).fetchone()
        supervisors = [u["email"] for u in db.execute("SELECT email FROM users WHERE role='supervisor'")]
        if not row or not supervisors:
            return
        db.execute("UPDATE tickets SET reminder='sending' WHERE id=?", (row["id"],))
    email = EmailMessage()
    email["From"] = "freight-review@assistant.example"
    email["To"] = ", ".join(dict.fromkeys([row["email"], *supervisors]))
    email["Subject"] = "Draft approval overdue"
    email.set_content(f"A draft is waiting for review.\nhttp://127.0.0.1:{web_port}/ticket/{row['id']}\n")
    state = "sent"
    try:
        with smtplib.SMTP("127.0.0.1", smtp_port, timeout=4) as client:
            if client.send_message(email):
                state = "uncertain"
    except (ConnectionRefusedError, smtplib.SMTPConnectError):
        state = ""
    except (OSError, smtplib.SMTPException):
        state = "uncertain"
    with store.db() as db:
        db.execute("UPDATE tickets SET reminder=? WHERE id=?", (state, row["id"]))
        if state:
            store.audit(db, "reminder-worker", "Reminder " + state, row["id"])
