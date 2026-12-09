"""Server-rendered staff workspace."""
from html import escape
import json
import time
from urllib.parse import quote

from .domain import CAUSES

def h(value):
    return escape(str(value), quote=True)

def frame(title, main, who=None, pending=0):
    menus = ""
    if who:
        choices = '<a href="/admin">Administration</a>' if who["role"] == "admin" else (
            '<a href="/">Review queue <b id="pending">' + str(pending) + '</b></a>'
            '<a href="/shipments">Shipments</a><a href="/assistant">Staff assistant</a>')
        menus = choices + '<span class="role">' + h(who["role"].title()) + '</span>' + \
            form("/logout", who, '<button class="quiet">Sign out</button>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="referrer" content="no-referrer"><title>{h(title)} | Port Desk</title>
    <link rel="stylesheet" href="/style.css"><script src="/counts.js" defer></script></head>
    <body><header><div class="bar"><a class="brand" href="/">Port<span>Desk</span></a><nav>{menus}</nav></div></header>
    <main><h1>{h(title)}</h1>{main}</main></body></html>"""

def form(path, who, body):
    field = f'<input type="hidden" name="csrf" value="{h(who["csrf"])}">' if who else ""
    return f'<form method="post" action="{path}">{field}{body}</form>'

def login():
    return '<div class="card login">' + form("/login", None, """
    <label>Username<input name="name" autocomplete="username" required></label>
    <label>Password<input type="password" name="password" autocomplete="current-password" required></label>
    <button>Sign in</button>""") + "</div>"

def queue(tickets, minutes):
    counts = {s: sum(t["status"] == s for t in tickets) for s in ("Pending review", "Manual reply needed", "Sent")}
    stats = "".join(f'<div class="card metric"><strong>{count}</strong><span>{status}</span></div>' for status,count in counts.items())
    return f'<div class="metrics">{stats}</div><section class="card"><h2>Tickets</h2>{ticket_rows(tickets, minutes)}</section>'

def ticket_rows(tickets, minutes):
    if not tickets:
        return '<p class="muted">There are no tickets in this view.</p>'
    return '<div class="table"><table><thead><tr><th>Ticket</th><th>Shipment</th><th>Status</th><th>Reviewer</th><th>Review age</th></tr></thead><tbody>' + "".join(
        f'<tr><td><a href="/ticket/{t["id"]}">#{t["id"]:04d}</a></td><td>{h(t["job"] or "—")}</td>'
        f'<td><span class="status">{h(t["status"])}</span></td><td>{h(t["owner"] or "Unassigned")}</td>'
        f'<td>{round((time.time()-t["created"])/60,1)} min'
        f'{" · Overdue" if t["status"]=="Pending review" and time.time()-t["created"] > minutes*60 else ""}</td></tr>'
        for t in tickets) + "</tbody></table></div>"

def source_link(group, file, page=None, label=None):
    anchor = f"#page={page}" if page else ""
    return f'<a href="/source/{group}/{quote(file, safe="")}{anchor}" target="_blank" rel="noopener">{h(label or file)}</a>'

def references(result):
    html = '<section class="card"><h2>Current procedure</h2>'
    if not result["procedures"]:
        html += "<p>No matching procedure.</p>"
    for item in result["procedures"]:
        cite = source_link("procedure", item["file"], item["page"], f'{item["doc"]} §{item["section"]} · p. {item["page"]}')
        html += f'<div class="evidence"><p>{h(item["text"])}</p>{cite}</div>'
    html += '</section><section class="card"><h2>Similar closed cases</h2><p class="muted">Historical examples for staff comparison.</p>'
    if not result["cases"]:
        html += "<p>No matching case.</p>"
    for item in result["cases"]:
        cite = source_link("case", item["file"], item["page"], f'{item["file"]} · {item["section"]} · p. {item["page"]}')
        html += f'<div class="evidence"><p>Recorded cause category: {h(CAUSES[item["key"]][0])}.</p>{cite}</div>'
    return html + "</section>"

def shipment(evidence):
    label = CAUSES[evidence["primary"]][0].capitalize() if evidence["primary"] else (
        "Conflicting evidence. Staff investigation required." if evidence["conflict"] else "Insufficient evidence to identify a cause.")
    out = f'<section class="card"><div class="tag">{h(evidence["direction"])} · {h(evidence["status"])}</div>'
    out += f'<h2>{h(label)}</h2><p>{h(evidence["job"])} · B/L {h(evidence["bl"])} · Scheduled {h(evidence["scheduled"])}</p></section>'
    out += '<section class="card"><h2>Evidence timeline</h2>'
    for event in sorted(evidence["timeline"], key=lambda item: item["date"] or "9999"):
        code = event["cause"]
        cause = ("Clearance: " + CAUSES[code[6:]][0]) if code.startswith("clear:") else CAUSES[code][0]
        ref = event["locator"]
        source = source_link("email", ref.split(" / ")[0], label=ref) if event["source"] == "Email" else h(ref)
        out += f'<div class="evidence"><p>{h(event["date"] or "Undated")} · {h(cause)}</p>{source}</div>'
    out += '</section><section class="card"><h2>Demurrage and detention</h2>'
    if not evidence["dd"]:
        out += "<p>Movement or tariff evidence is insufficient for an estimate.</p>"
    for row in evidence["dd"]:
        out += f'<div class="evidence"><p><strong>{h(row["box"])}</strong> · {row["days"]} chargeable days · MYR {row["amount"]:.2f}</p>'
        out += f'<p>{h(row["start"])} through {h(row["end"])} · {row["free"]} free days{" · ongoing estimate" if row["ongoing"] else ""}</p>'
        out += f'<small>{h(row["evidence"])}</small>'
        for item in row["allocation"]:
            out += f'<p>{item["days"]} day(s) · MYR {h(item["amount"])} · {h(item["party"])} · {h(item["cause"])}</p>'
        if row.get("storage_note"):
            out += f'<p>{h(row["storage_note"])}</p>'
        out += '</div>'
    if evidence.get("printed_charges"):
        out += '<h3>Posted job charges</h3><p class="muted">Invoice rows can cover several containers.</p>'
        for item in evidence["printed_charges"]:
            out += (f'<p>{h(item["date"])} · {h(item["description"])} · MYR {h(item["amount"])} '
                    f'<small>LEGACY_CHARGES line #{h(item["line"])}</small></p>')
    out += '</section><section class="card"><h2>Document discrepancies</h2>'
    if not evidence["mismatches"]:
        out += "<p>No discrepancy found among available comparable fields.</p>"
    for mismatch in evidence["mismatches"]:
        sources = " and ".join(source_link("document", d["file"], d["page"], f'{d["kind"]} p. {d["page"]}')
                               for d in mismatch["documents"])
        values = " / ".join(mismatch["values"])
        out += f'<div class="evidence"><p>{h(mismatch["field"])} differs · {h(values)}</p>{sources}</div>'
    return out + "</section>"

def ticket(row, audits, who):
    out = f'<section class="card"><span class="status">{h(row["status"])}</span><p>Reviewer: {h(row["owner"] or "Unassigned")}</p>'
    if row["reason"]:
        out += f'<p>{h(row["reason"])}</p>'
    path = f'/ticket/{row["id"]}'
    if row["status"] in {"Pending review", "Manual reply needed"}:
        if row["job"]:
            controls = f'<label>Reply to review<textarea rows="5" name="value" maxlength="1200">{h(row["draft"] or "")}</textarea></label>'
            out += form(path, who, controls + '<button name="action" value="approve">Approve and queue send</button>')
        out += form(path, who, '<button class="secondary" name="action" value="reject">Reject</button>')
    if row["approved"]:
        out += f'<h2>Approved reply</h2><p>{h(row["approved"])}</p><p>Approved by {h(row["approved_by"])}</p>'
    if who["role"] == "supervisor":
        out += form(path, who, '<label>Assign to operations username<input name="value" required></label><button class="secondary" name="action" value="reassign">Reassign</button>')
    if row["status"] in {"Sent", "Rejected", "Manual reply needed", "Delivery uncertain", "Ownership changed"}:
        out += form(path, who, '<button class="secondary" name="action" value="close">Close ticket</button>')
    out += "</section>"
    evidence = json.loads(row["evidence"])
    if evidence:
        out += shipment(evidence)
        if "reference" in evidence:
            out += references(evidence["reference"])
    out += '<section class="card"><h2>Review history</h2>'
    for event in audits:
        out += f'<p>{h(event["who"])} · {h(event["action"])} · {time.strftime("%d %b %Y %H:%M", time.localtime(event["ts"]))}</p>'
    return out + "</section>"

def admin(who, catalogs, users, links):
    options = '<option>operations</option><option>supervisor</option><option>admin</option>'
    link = form("/admin/link", who, """<label>Private chat ID<input name="chat" required></label>
        <label>Customer party code<input name="party" required></label><label class="check"><input required type="checkbox"
        name="verified" value="yes"> Customer identity verified through an existing trusted channel</label><button>Save link</button>""")
    user = form("/admin/user", who, f"""<label>Username<input name="name" required></label>
        <label>Role<select name="role">{options}</select></label>
        <label>Staff mailbox<input name="email" type="email" required></label>
        <label>Temporary password<input name="password" type="password" minlength="12" required></label><button>Create account</button>""")
    role = form("/admin/role", who, f'<label>Existing username<input name="name" required></label><label>New role<select name="role">{options}</select></label><button>Update role</button>')
    unlink = form("/admin/unlink", who, '<label>Private chat ID<input name="chat" required></label><button class="secondary">Remove link</button>')
    index = form("/admin/reload", who, '<button>Reload procedure register</button>')
    current = "".join(f'<li>{h(c["doc_code"])} · v{h(c["version"])} · {h(c["title"])}</li>' for c in catalogs)
    account_list = "".join(f'<li>{h(u["name"])} · {h(u["role"])}</li>' for u in users)
    return (f'<div class="metrics two"><section class="card"><h2>Telegram ownership</h2><p>{len(links)} verified link(s)</p>{link}{unlink}</section>'
            f'<section class="card"><h2>Staff accounts</h2><ul>{account_list}</ul>{user}{role}</section></div>'
            f'<section class="card"><h2>Current procedures</h2><p>After replacing the approved local PDF and updating its register, reload here.</p>'
            f'{index}<ul>{current}</ul></section>')
