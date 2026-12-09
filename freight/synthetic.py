"""Self-contained invented records, safe for the course recording."""
from collections import defaultdict
from pathlib import Path
from .domain import Freight
from .extract import read_pages

def make_freight(root):
    root = Path(root).resolve()
    directory = root / "company_files/procedures"
    directory.mkdir(parents=True, exist_ok=True)
    # A tiny PDF with a real page target, built without additional dependencies.
    pdf = directory / "DEMO-SOP.pdf"
    lines = ["Synthetic customs valuation procedure", "1.1 Request supporting invoice and payment evidence.",
             "1.2 Submit the response through the approved customs channel."]
    stream = ("BT /F1 12 Tf 30 770 Td " + " -16 TL T* ".join(f"({line}) Tj" for line in lines) + " ET").encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"]
    payload = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for n, obj in enumerate(objects, 1):
        offsets.append(len(payload))
        payload += f"{n} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(payload)
    payload += b"xref\n0 6\n0000000000 65535 f \n"
    for offset in offsets[1:]:
        payload += f"{offset:010d} 00000 n \n".encode()
    payload += f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    pdf.write_bytes(payload)
    freight = Freight.__new__(Freight)
    freight.root = root
    freight.parties = {"DEMOORGANISATION": "P9001", "OTHERDEMO": "P9002"}
    freight.jobs = {
        "IM269001": {"job": "IM269001", "direction": "IMPORT", "party": "P9001", "bl": "MRDN26900001",
                     "scheduled": "2026-11-15", "status": "QRY"},
        "EX269002": {"job": "EX269002", "direction": "EXPORT", "party": "P9001", "bl": "ORCH26900002",
                     "scheduled": "2026-11-18", "status": "HLD"}
    }
    freight.aliases = defaultdict(set, {"IM269001": {"IM269001"}, "MRDN26900001": {"IM269001"},
                                        "EX269002": {"EX269002"}, "ORCH26900002": {"EX269002"}})
    freight.catalog = {"SOP-IMP-02": {"doc_code": "SOP-IMP-02", "title": lines[0], "version": "1",
                                     "file": pdf.name, "pages": ["\n".join(lines)]}}
    freight.events, freight.moves, freight.documents, freight.charges = (defaultdict(list) for _ in range(4))
    freight.tariffs = defaultdict(list)
    freight.cases, freight.pages = [], {}
    freight.private_names = []
    freight.events["IM269001"].append({"cause": "valuation", "source": "Synthetic customs notice",
                                       "locator": "DEMO-VAL-001 / declared value evidence request",
                                       "weight": 6, "date": "2026-11-16"})
    return freight
