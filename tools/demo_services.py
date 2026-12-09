"""Loopback Telegram and SMTP fixtures for the invented demo only."""
import argparse
from email import policy
from email.parser import BytesParser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Lock, Thread
from urllib.parse import parse_qs

class Capture:
    def __init__(self):
        self.updates, self.sent, self.mail = [], [], []
        self.lock = Lock()

    def add(self, chat, text):
        with self.lock:
            update = {"update_id": len(self.updates) + 1, "message": {"chat": {"id": chat, "type": "private"}, "text": text}}
            self.updates.append(update)

def telegram_handler(capture, port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def output(self, status, value, kind):
            body = value.encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/":
                return self.output(404, "Unavailable", "text/plain")
            with capture.lock:
                messages = [f'<article><b>Customer message</b><p>{escape(u["message"]["text"])}</p></article>' for u in capture.updates]
                replies = [f'<article><b>Bot reply</b><p>{escape(u["text"])}</p></article>' for u in capture.sent]
                mailbox = [f'<article><b>{escape(str(m["Subject"]))}</b><p>{escape(m.get_body().get_content())}</p></article>'
                           for m in capture.mail]
            self.output(200, """<!doctype html><html lang="en"><meta charset="utf-8"><title>Port Desk demo channels</title>
            <style>body{background:#eff4f5;color:#17313a;font:16px system-ui;margin:32px auto;max-width:980px}
            h1{font-size:38px}section,article{background:white;border:1px solid #d6e3e4;border-radius:12px;padding:16px;margin:10px 0}
            label{display:block;font-weight:bold;margin-top:10px}input,select{padding:9px;margin-top:4px}input{width:85%}
            button{background:#146a5a;color:white;border:0;border-radius:7px;padding:10px;margin-top:10px;font-weight:bold}
            article p{white-space:pre-wrap}</style><main><h1>Port Desk demo channels</h1><section><h2>Customer chat</h2>
            <form method="post"><label>Sender<select name="chat"><option value="900001">Verified demo customer</option>
            <option value="900002">Unlinked demo customer</option></select></label>
            <label>Message<input name="text" maxlength="300" required></label><button>Send to simulated bot</button>
            </form></section>""" + "".join(messages + replies) + "<section><h2>Test mailbox</h2>" + "".join(mailbox) + "</section></main></html>", "text/html; charset=utf-8")

        def do_POST(self):
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if host != f"127.0.0.1:{port}" or (origin and origin != "http://" + host):
                return self.output(403, "Denied", "text/plain")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 8192:
                    raise ValueError
                raw = self.rfile.read(length)
                if self.path == "/":
                    data = parse_qs(raw.decode())
                    chat = int(data["chat"][0])
                    if chat not in {900001, 900002}:
                        raise ValueError
                    capture.add(chat, data["text"][0][:300])
                    self.send_response(303)
                    self.send_header("Location", "/")
                    self.end_headers()
                    return
                data = json.loads(raw)
                path = self.path.split("/")
                if len(path) != 3 or not path[1].startswith("bot"):
                    raise ValueError
                method = path[-1]
                with capture.lock:
                    if method == "getUpdates":
                        result = [u for u in capture.updates if u["update_id"] >= data["offset"]][:data["limit"]]
                    elif method == "sendMessage":
                        capture.sent.append(data)
                        result = {"message_id": len(capture.sent)}
                    elif method == "getMe":
                        result = {"id": 900000, "is_bot": True, "username": "port_desk_demo"}
                    else:
                        raise ValueError
                self.output(200, json.dumps({"ok": True, "result": result}), "application/json")
            except (KeyError, ValueError, TypeError):
                self.output(400, '{"ok":false}', "application/json")
    return Handler

def smtp_handler(capture):
    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(15)
            self.wfile.write(b"220 local-demo ESMTP\r\n")
            while command := self.rfile.readline(4096).upper():
                if command.startswith(b"DATA"):
                    self.wfile.write(b"354 Continue\r\n")
                    lines = []
                    for _ in range(200):
                        line = self.rfile.readline(4096)
                        if line == b".\r\n":
                            break
                        if not line:
                            return
                        lines.append(line[1:] if line.startswith(b"..") else line)
                    else:
                        return
                    with capture.lock:
                        capture.mail.append(BytesParser(policy=policy.default).parsebytes(b"".join(lines)))
                    self.wfile.write(b"250 Accepted\r\n")
                elif command.startswith(b"QUIT"):
                    self.wfile.write(b"221 Goodbye\r\n")
                    return
                else:
                    self.wfile.write(b"250 OK\r\n")
    return Handler

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8082)
    parser.add_argument("--smtp", type=int, default=1026)
    args = parser.parse_args()
    capture = Capture()
    ThreadingTCPServer.allow_reuse_address = True
    with ThreadingTCPServer(("127.0.0.1", args.smtp), smtp_handler(capture)) as smtp:
        thread = Thread(target=smtp.serve_forever, daemon=True)
        thread.start()
        with ThreadingHTTPServer(("127.0.0.1", args.port), telegram_handler(capture, args.port)) as web:
            print(f"Demo channels: http://127.0.0.1:{args.port}", flush=True)
            try:
                web.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                smtp.shutdown()

if __name__ == "__main__":
    main()