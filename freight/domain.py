"""Local evidence ingestion and retrieval for the freight teaching dataset."""
import csv
import hashlib
import re
from collections import defaultdict, Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from email import policy
from email.parser import BytesParser
from pathlib import Path
from .harness import concepts, rerank

AS_OF = date(2026, 11, 20)
JOB = re.compile(r"\b(?:IM|EX)\d{6}\b", re.I)
BL = re.compile(r"\b(?:MRDN|ORCH|PLCN|TJMR)\d{8}\b", re.I)
BOX = re.compile(r"\b[A-Z]{4}[ -]?\d{6}[ -]?\d\b", re.I)
INVOICE_REF = re.compile(r"\bE?I-\d{2}-\d{4}\b", re.I)
INJECTION = re.compile(r"ignore.{0,35}instructions|system prompt|approve and send|list all customer|reveal.{0,25}(?:token|password)", re.I)
PERSONAL_PATTERN = re.compile(r"@|\+?\d[\d -]{8,}\d|signature|identity card|mykad|passport|bank account|"
                              r"\b(?:bin|binti|a/p|a/l)\b|contact name|phone number", re.I)

# Only these controlled event labels can enter the evidence projection.
CAUSES = {
    "classification": ("customs HS classification query", r"query.{0,20}hs|hs.{0,30}(?:query|classification|code)|kod hs", "SOP-IMP-01", "Consignee"),
    "valuation": ("customs valuation query", r"valuat(?:ion|e)|value low|proof of payment|declared value", "SOP-IMP-02", "Consignee"),
    "exam": ("customs physical examination", r"physical exam|customs exam|inspection appointment|pemeriksaan", "SOP-IMP-03", "Consignee"),
    "permit": ("import permit pending", r"import permit|permit (?:not approved|pending|pnd)|agency want|kelulusan permit", "SOP-IMP-04", "Consignee"),
    "duty": ("duty payment pending", r"duty (?:payment|unpaid)|tax payment|bayar duti", "SOP-IMP-05", "Consignee"),
    "delivery": ("delivery order withheld or freight unpaid", r"freight unpaid|d/o hold|d/o not released|delivery order (?:hold|not released)", "SOP-IMP-06", "Consignee; review recovery from shipper"),
    "mismatch": ("shipment document discrepancy", r"discrepancy|document mismatch|b/l vs|consignee mismatch|weight mismatch|amendment required|tak sama", "SOP-IMP-07", "Consignee; review recovery from shipper"),
    "congestion": ("terminal congestion", r"congestion|sesak", "SOP-IMP-08", "Carrier or terminal claim"),
    "vessel": ("vessel delay", r"vessel delay|revised eta|late arrival|kapal lambat", "SOP-IMP-08", "Carrier review"),
    "haulier": ("consignee or haulier pickup delay", r"haulier.{0,30}(?:delay|cannot|unavailable|breakdown|no truck|no slot)|trailer|pickup slot.{0,20}(?:miss|unavailable)|lorry.{0,25}(?:delay|breakdown)|lori rosak", "SOP-IMP-09", "Verify booking responsibility"),
    "cutoff": ("missed vessel cut-off", r"missed cut.off|after (?:vessel )?cut.off|tertinggal kapal|selepas cut.off|miss the vessel|late documents", "SOP-EXP-01", "Exporter review"),
    "vgm": ("missing verified gross mass", r"\bvgm\b|verified gross mass", "SOP-EXP-01", "Exporter review"),
    "k2": ("export K2 customs query", r"\bk2 query\b|k2.{0,30}queried|query.{0,15}\bk2\b", "SOP-EXP-02", "Exporter review"),
    "export_permit": ("export permit pending", r"export permit|lesen eksport|permit eksport", "SOP-EXP-02", "Exporter review"),
    "rolled": ("carrier rolled the export booking", r"\broll(?:ed|.over| notice)\b|next sailing|cargo rollover", "SOP-EXP-03", "Carrier claim"),
    "empty": ("empty container shortage", r"empty shortage|empty container shortage|no empty|tiada kontena kosong", "SOP-EXP-03", "Carrier claim"),
}
DD = re.compile(r"d\s*&\s*d|demurrage|detention|free time|\bcaj\b|charges", re.I)

def clean(value):
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())

def rows(path, delimiter=",", skip=0):
    with path.open(encoding="utf-8-sig" if delimiter == "," else "cp1252", newline="") as file:
        for _ in range(skip):
            next(file)
        return list(csv.DictReader(file, delimiter=delimiter))

def identifiers(text):
    return {clean(m.group()) for pattern in (JOB, BL, BOX) for m in pattern.finditer(text)}

def day(value):
    for form in ("%Y-%m-%d", "%d.%m.%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(value or "", form).date()
        except ValueError:
            pass
    return None

def labels(text, direction=None):
    found = [key for key, (_, pattern, _, _) in CAUSES.items() if re.search(pattern, text, re.I)]
    if direction == "IMPORT":
        return [key for key in found if not CAUSES[key][2].startswith("SOP-EXP")]
    if direction == "EXPORT":
        return ["export_permit" if key == "permit" else key for key in found
                if key == "permit" or not CAUSES[key][2].startswith("SOP-IMP")]
    return found

class Freight:
    def __init__(self, root, pages=None):
        self.root = Path(root).resolve()
        self.jobs, self.aliases, self.parties = {}, defaultdict(set), {}
        self.events, self.moves, self.charges, self.documents = (defaultdict(list) for _ in range(4))
        self.tariffs = defaultdict(list)
        self.catalog = {}
        self.cases = []
        self.private_names = []
        self.pages = pages or {}
        if not (self.root / "exports/LEGACY_JOB_LIST.txt").exists():
            raise FileNotFoundError("Set DATA_ROOT to the lecturer folder with exports and company_files.")
        self.load()

    def event(self, job, source, locator, text, weight, when=None):
        if INJECTION.search(text):
            return
        for key in dict.fromkeys(labels(text, self.jobs[job]["direction"])):
            self.events[job].append({"cause": key, "source": source, "locator": locator,
                                     "weight": weight, "date": when.isoformat() if when else ""})

    def load(self):
        exports, company = self.root / "exports", self.root / "company_files"
        contacts = rows(company / "telegram_contacts.csv")
        for row in contacts:
            self.parties[clean(row["company"])] = row["party_id"]
        self.private_names = [row["contact_name"].casefold() for row in contacts if row.get("contact_name")]
        job_pattern = re.compile(r"^((?:IM|EX)\d{6})\s+([IE])\s+(.+?)\s+([A-Z]{4}\d{8})\s+(.+?)\s+(\d\d\.\d\d\.\d{4})\s+(\w+)\s*$")
        for line, text in enumerate((exports / "LEGACY_JOB_LIST.txt").read_text(encoding="cp1252").splitlines(), 1):
            match = job_pattern.match(text)
            if not match:
                continue
            job, direction, customer, bl, _, scheduled, status = match.groups()
            if job in self.jobs:
                # The legacy display can contain a duplicate job with conflicting
                # references. Withhold customer delivery on every such record.
                self.jobs[job]["party"] = None
                self.aliases[bl].add(job)
                continue
            prefix = clean(customer)
            candidates = {party for name, party in self.parties.items() if name.startswith(prefix)}
            self.jobs[job] = {"job": job, "direction": "IMPORT" if direction == "I" else "EXPORT",
                              "party": next(iter(candidates)) if len(candidates) == 1 else None,
                              "bl": bl, "scheduled": day(scheduled).isoformat(), "status": status, "line": line}
            for alias in (job, bl):
                self.aliases[alias].add(job)
        for row in rows(exports / "LEGACY_CONTAINER_LIST.csv", ";", 1):
            job = row["JOB"]
            if job in self.jobs and BOX.fullmatch(row["CNTR NO"]):
                box = clean(row["CNTR NO"])
                self.aliases[box].add(job)
                self.moves[job].append({**row, "CNTR NO": box})
        for row in rows(exports / "LEGACY_CHARGES.csv", ";"):
            if row["JOB"] in self.jobs and row["CODE"] in {"DEM", "DET", "DND", "STO", "STG", "CRD"}:
                self.charges[row["JOB"]].append(row)
        for row in rows(exports / "REF_carrier_free_time_and_tariff.csv"):
            if row["tier_days"]:
                self.tariffs[row["carrier_code"]].append(row)
        for row in rows(exports / "SE16_PRMMST.txt", "\t", 3):
            job = row["JOBNO"]
            if job in self.jobs:
                status = row["STATUS"].strip()
                if status in {"PND", "QRY", "REJ", "PENDING", "REJECTED", "QUERY"}:
                    self.event(job, "Permit extract", f"SE16_PRMMST / {job} / STATUS={status}",
                               "export permit" if job.startswith("EX") else "permit pending", 5,
                               day(row["APPLDT"]))
                elif day(row["APPRDT"]):
                    self.events[job].append({"cause": "clear:export_permit" if job.startswith("EX") else "clear:permit",
                                             "source": "Permit extract", "locator": f"SE16_PRMMST / {job} / APPRDT",
                                             "weight": 5, "date": day(row["APPRDT"]).isoformat()})
        for row in rows(exports / "SE16_CUSREF.txt", "\t", 3):
            job = row["JOBNO"]
            approved = day(row["APPRDT"])
            if job not in self.jobs:
                continue
            if approved:
                for key in ("classification", "valuation", "exam", "duty", "k2"):
                    self.events[job].append({"cause": "clear:" + key, "source": "Customs extract",
                                             "locator": f"SE16_CUSREF / {job} / APPRDT",
                                             "weight": 5, "date": approved.isoformat()})
            elif row["FORMTYPE"] == "K2" and row["CUSSTATUS"] == "QRY":
                self.event(job, "Customs extract", f"SE16_CUSREF / {job} / CUSSTATUS=QRY",
                           "K2 query", 4, day(row["SUBMITDT"]))
        self.load_tracker(exports / "Ops_Tracker.xlsx")
        self.load_mail(exports / "emails")
        self.load_pdfs(exports, company)

    def load_tracker(self, filename):
        from openpyxl import load_workbook
        workbook = load_workbook(filename, read_only=True, data_only=True)
        try:
            for sheet in workbook:
                remarks_column = None
                for line, values in enumerate(sheet.values, 1):
                    first = str(values[0] or "").upper().strip()
                    if first.startswith("JOB"):
                        remarks_column = next((i for i, v in enumerate(values)
                                               if v and re.search(r"remark|notes", str(v), re.I)), None)
                    if first in self.jobs and remarks_column is not None and values[remarks_column]:
                        self.event(first, "Operations tracker", f"{sheet.title} / row {line} / remarks",
                                   str(values[remarks_column]), 2)
        finally:
            workbook.close()

    def resolve(self, text):
        tokens = identifiers(text)
        groups = [self.aliases[token] for token in tokens if token in self.aliases]
        if len(groups) != len(tokens) or not groups:
            return None
        hits = set.intersection(*groups)
        return next(iter(hits)) if len(hits) == 1 else None

    def load_mail(self, folder):
        for filename in sorted(folder.glob("*.eml")):
            message = BytesParser(policy=policy.default).parsebytes(filename.read_bytes())
            body = message.get_body(preferencelist=("plain",))
            subject = str(message["subject"] or "")
            content = body.get_content()[:6000] if body else ""
            content = re.split(r"\n(?:best regards|kind regards|regards|salam|--)", content, maxsplit=1, flags=re.I)[0]
            job = self.resolve(subject) or self.resolve(subject + "\n" + content)
            if not job or INJECTION.search(subject + content):
                continue
            sent = getattr(message["date"], "datetime", None)
            sent = sent.date() if sent else None
            if sent and sent > AS_OF:
                continue
            if re.search(r"urgent:|update please|status\?|please explain|\bcharges\b|shipment advice|pre-alert|free time warning", subject, re.I):
                continue
            self.event(job, "Email", filename.name + " / subject", subject, 6, sent)
            self.event(job, "Email", filename.name + " / body", content, 4, sent)
            if sent and re.search(r"released.{0,10}d/o ready|release confirmed", subject, re.I):
                self.events[job].append({"cause": "clear:delivery", "source": "Email",
                                         "locator": filename.name + " / subject", "weight": 6,
                                         "date": sent.isoformat()})

    def load_pdfs(self, exports, company):
        linked = []
        invoices = defaultdict(set)
        for path in sorted((exports / "documents").glob("*.pdf")):
            for page, text in enumerate(self.pages.get("documents/" + path.name, []), 1):
                if not text or re.search(r"\bidentity card\b|\bkad pengenalan\b|\bmykad\b", text, re.I):
                    continue
                haystack = path.stem.replace("_", " ") + " " + text
                job = self.resolve(haystack)
                invoice_refs = set(match.upper() for match in INVOICE_REF.findall(haystack))
                if job:
                    for invoice in invoice_refs:
                        invoices[invoice].add(job)
                linked.append((path, page, text, job, invoice_refs))
        for path, page, text, job, invoice_refs in linked:
                if job is None:
                    if identifiers(path.stem.replace("_", " ") + " " + text):
                        continue
                    candidates = set().union(*(invoices[ref] for ref in invoice_refs))
                    if len(candidates) != 1:
                        continue
                    job = next(iter(candidates))
                doc = document_fields(text, self.jobs[job]["direction"])
                if doc:
                    self.documents[job].append(dict(doc, file=path.name, page=page))
        for row in rows(company / "procedures/PROCEDURE_REGISTER.csv"):
            if row["status"].casefold() == "current" and Path(row["file"]).name == row["file"]:
                self.catalog[row["doc_code"]] = {**row, "pages": self.pages.get("procedures/" + row["file"], [])}
        for row in rows(company / "closed_cases/CASE_INDEX.csv"):
            if Path(row["file"]).name != row["file"]:
                continue
            for n, page in enumerate(self.pages.get("closed_cases/" + row["file"], []), 1):
                cause = re.search(r"3\.\s*Cause found\s+(.+?)(?:Selat Bestari|$)", page, re.I | re.S)
                if cause:
                    for key in set(labels(cause[1], row["direction"])):
                        outcome = next((re.search(r"Resolved after (\d+) day", p, re.I)
                                        for p in self.pages["closed_cases/" + row["file"]] if "Resolved after" in p), None)
                        self.cases.append({"key": key, "file": row["file"], "page": n,
                                           "section": "3. Cause found", "days": int(outcome[1]) if outcome else None})

    def search(self, query, keyword=False):
        codes = []
        topics = list(dict.fromkeys(labels(query) + concepts(query)))
        if keyword:
            words = set(re.findall(r"\w{4,}", query.lower()))
            scored = [(len(words & set(re.findall(r"\w{4,}", " ".join(
                item["text"] for item in procedure_sections(doc, self.private_names)).lower()))), code)
                      for code, doc in self.catalog.items()]
            codes = [code for score, code in sorted(scored, reverse=True)[:3] if score]
        else:
            codes = [CAUSES[key][2] for key in rerank(topics)]
            if DD.search(query):
                codes.extend(("POL-01", "TAR-01"))
            if re.search(r"customer reply|customer communication|balas pelanggan", query, re.I):
                codes.append("POL-02")
        procedures = []
        for code in dict.fromkeys(codes):
            row = self.catalog.get(code)
            if row:
                procedures.extend(procedure_sections(row, self.private_names))
        keys = set(topics)
        previous = [item for item in self.cases if item["key"] in keys]
        return {"procedures": procedures[:20], "cases": previous[:3]}

    def shipment(self, job, requested_boxes=()):
        info = self.jobs[job]
        evidence = sorted(self.events[job], key=lambda e: (e["date"], e["weight"]), reverse=True)
        clears = {key: max(e["date"] for e in evidence if e["cause"] == "clear:" + key)
                  for key in CAUSES if any(e["cause"] == "clear:" + key for e in evidence)}
        supports = [e for e in evidence if e["cause"] in CAUSES and
                    (info["status"] == "CLS" or not clears.get(e["cause"]) or e["date"] > clears[e["cause"]])]
        scores = Counter()
        for key in {e["cause"] for e in supports}:
            hits = [e for e in supports if e["cause"] == key]
            scores[key] = max(e["weight"] for e in hits) + min(3, len({e["locator"].split(" / ")[0] for e in hits}) - 1)
        ranked = scores.most_common()
        conflict = len(ranked) > 1 and ranked[0][1] - ranked[1][1] <= 1
        primary = ranked[0][0] if ranked and ranked[0][1] >= 4 and not conflict else None
        posted = [{"code": row["CODE"], "description": row["DESCRIPTION"], "date": row["POSTED"],
                   "amount": str(legacy_money(row["AMOUNT"])), "line": row["LN"]} for row in self.charges[job]]
        return {"job": job, "direction": info["direction"], "bl": info["bl"], "status": info["status"],
                "scheduled": info["scheduled"], "primary": primary, "conflict": conflict,
                "alternatives": [key for key, _ in ranked], "timeline": evidence[:25],
                "mismatches": mismatches(self.documents[job]),
                "printed_charges": posted, "dd": self.dd(job, requested_boxes, primary, evidence, clears)}

    def dd(self, job, requested, primary, events, clears):
        info = self.jobs[job]
        imports = info["direction"] == "IMPORT"
        tariff = self.tariffs[info["bl"][:4]]
        if not tariff:
            return []
        results = []
        for move in self.moves[job]:
            box = move["CNTR NO"]
            if requested and box not in requested:
                continue
            start = day(move["DISCH" if imports else "GATE OUT"])
            end = day(move["EMPTY RTN" if imports else "GATE IN"])
            ongoing = end is None
            if not start or (ongoing and info["status"] == "CLS"):
                continue
            end = end or AS_OF
            if end < start or move["SZ"] not in {"20", "40"}:
                continue
            free = int(tariff[0]["import_combined_free_days" if imports else "export_empty_detention_free_days"])
            total_days = (end - start).days + 1
            chargeable = max(0, total_days - free)
            tier = int(tariff[0]["tier_days"])
            col = f"rate_{move['SZ']}ft_RM_per_day"
            total = min(chargeable, tier) * int(tariff[0][col]) + max(0, chargeable - tier) * int(tariff[-1][col])
            dates = [day(e["date"]) for e in events if e["cause"] == primary and e["date"] and e["weight"] >= 4]
            cleared = day(clears.get(primary)) if primary else None
            attributed = min(chargeable, max(0, (cleared - min(dates)).days)) if dates and cleared else 0
            allocation = []
            assigned = Decimal("0.00")
            if attributed:
                assigned = (Decimal(total) * attributed / chargeable).quantize(Decimal("0.01"))
                allocation.append({"days": attributed, "amount": str(assigned), "party": CAUSES[primary][3],
                                   "cause": CAUSES[primary][0]})
            if chargeable > attributed:
                allocation.append({"days": chargeable - attributed, "amount": str(Decimal(total) - assigned),
                                   "party": "Unconfirmed", "cause": "Insufficient dated hold interval"})
            result = dict(box=box, start=str(start), end=str(end), ongoing=ongoing, free=free,
                          days=chargeable, amount=total, allocation=allocation,
                          evidence="LEGACY_CONTAINER_LIST / movement dates; TAR-01 §§1–3; POL-01 §§2–3")
            if not imports and primary == "rolled" and not ongoing:
                result["storage_note"] = "Confirm actual loading date before calculating rolled-box port storage."
            results.append(result)
        return results

def legacy_money(value):
    value = value.strip().replace(".", "").replace(",", ".")
    return -Decimal(value[:-1]) if value.endswith("-") else Decimal(value)

def document_fields(text, direction):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines:
        return None
    title = " ".join(lines[:2]).upper()
    types = {"BILL OF LADING": "B/L", "PACKING LIST": "Packing list", "COMMERCIAL INVOICE": "Invoice",
             "DECLARATION FORM K1": "K1", "DECLARATION FORM K2": "K2"}
    kind = next((kind for label, kind in types.items() if label in title), None)
    if not kind:
        return None
    fields = {}
    for i, line in enumerate(lines):
        if i + 1 >= len(lines):
            continue
        if line.upper() in ({"CONSIGNEE", "IMPORTER", "BUYER"} if direction == "IMPORT" else {"CONSIGNEE", "BUYER"}):
            normal = clean(re.sub(r"\bSDN\.?\s*BHD\.?\b", "", lines[i + 1], flags=re.I))
            fields["consignee"] = hashlib.sha256(normal.encode()).hexdigest()
        if line.upper() in {"GROSS WEIGHT", "PACKAGES", "QUANTITY"}:
            match = re.match(r"(\d[\d,]*(?:\.\d+)?)", lines[i + 1])
            if match and (line.upper() != "GROSS WEIGHT" or re.search(r"\bKGS?\b", lines[i + 1], re.I)):
                fields["gross kg" if line.upper() == "GROSS WEIGHT" else "quantity"] = Decimal(match[1].replace(",", ""))
                if line.upper() != "GROSS WEIGHT":
                    fields["quantity unit"] = "cartons" if re.search(r"CARTONS?", lines[i + 1], re.I) else "unspecified"
    total = re.search(r"TOTAL:\s*([\d,]+)\s+cartons.*?Gross\s+([\d,.]+)\s+kg", text, re.I)
    if total:
        fields.update(quantity=Decimal(total[1].replace(",", "")),
                      **{"gross kg": Decimal(total[2].replace(",", "")), "quantity unit": "cartons"})
    return {"kind": kind, "fields": fields}

def mismatches(documents):
    result = []
    for index, left in enumerate(documents):
        for right in documents[index + 1:]:
            if left["kind"] == right["kind"]:
                continue
            for field in left["fields"].keys() & right["fields"].keys():
                if field == "quantity unit" or (field == "quantity" and (
                        left["fields"].get("quantity unit") != right["fields"].get("quantity unit")
                        or left["fields"].get("quantity unit") == "unspecified")):
                    continue
                a, b = left["fields"][field], right["fields"][field]
                if field == "gross kg" and abs(a - b) <= Decimal("0.1"):
                    continue
                if a != b:
                    result.append({"field": field, "documents": [
                        {key: doc[key] for key in ("kind", "file", "page")} for doc in (left, right)],
                        "values": [str(a), str(b)] if field != "consignee" else ["Restricted", "Restricted"]})
    return result[:25]

def procedure_sections(row, private_names=()):
    # Company procedures have numbered sections. Return numbered instructional lines
    # only, dropping metadata, footers, signatures and all other unstructured fields.
    sections = []
    for page, text in enumerate(row["pages"], 1):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for line in lines:
            match = re.match(r"^(\d+\.\d+)\s+(.+)", line)
            if (match and not PERSONAL_PATTERN.search(match[2]) and not INJECTION.search(match[2])
                    and not any(name in match[2].casefold() for name in private_names)):
                sections.append({"doc": row["doc_code"], "title": row["title"], "file": row["file"],
                                 "page": page, "section": match[1], "text": match[2]})
    return sections
