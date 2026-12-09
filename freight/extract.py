"""Read text PDFs and optionally perform local Windows or Tesseract OCR."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

import pypdfium2 as pdf

def read_pages(root, ocr=True):
    pages, work = {}, {}
    script = Path(__file__).resolve().parents[1] / "tools/ocr.ps1"
    tesseract = shutil.which("tesseract")
    powershell = shutil.which("powershell.exe") if os.name == "nt" else None
    with TemporaryDirectory(prefix="freight-ocr-") as temp:
        temp = Path(temp)
        for group in ("exports/documents", "company_files/procedures", "company_files/closed_cases"):
            for path in sorted((Path(root) / group).glob("*.pdf")):
                if path.stat().st_size > 25_000_000:
                    continue
                key = group.split("/")[-1] + "/" + path.name
                try:
                    with pdf.PdfDocument(path) as document:
                        pages[key] = [""] * min(len(document), 25)
                        for i in range(len(pages[key])):
                            page = document[i]
                            text_page = page.get_textpage()
                            try:
                                text = text_page.get_text_range().replace("\r\r\n", "\n").replace("\r\n", "\n")
                                pages[key][i] = text
                                if text.strip() or not ocr or group != "exports/documents" or not (tesseract or powershell):
                                    continue
                                raster = page.render(scale=2.3).to_pil()
                                stem = str(len(work))
                                work[stem] = (key, i)
                                # Image-only pages stay on the workstation, including ID images.
                                for turn in (0, 90, 180, 270):
                                    raster.rotate(turn, expand=True).save(temp / f"{stem}-{turn}.png")
                            finally:
                                text_page.close()
                                page.close()
                except (OSError, pdf.PdfiumError, ValueError):
                    continue
        decoded = {}
        if work and tesseract:
            for image in temp.glob("*.png"):
                try:
                    result = subprocess.run([tesseract, str(image), "stdout", "--psm", "11"],
                                            capture_output=True, encoding="utf-8", errors="replace", timeout=12)
                    decoded[image.name] = result.stdout
                except subprocess.TimeoutExpired:
                    continue
        elif work and powershell:
            try:
                result = subprocess.run([powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                         str(script), str(temp)], capture_output=True, encoding="utf-8",
                                        errors="replace", timeout=480)
                for line in result.stdout.splitlines():
                    row = json.loads(line)
                    decoded[row["file"]] = row["text"]
            except (subprocess.TimeoutExpired, ValueError, OSError):
                pass
        hits = 0
        for stem, (key, index) in work.items():
            options = [decoded.get(f"{stem}-{turn}.png", "") for turn in (0, 90, 180, 270)]
            def quality(text):
                anchors = re.findall(r"bill of lading|invoice|consignee|cartons|packing list|declaration|gross weight|"
                                     r"approval|identity card|mykad|kad pengenalan", text, re.I)
                return len(anchors) * 1000 + len(re.findall(r"\b[a-zA-Z]{3,}\b", text))
            selected = max(options, key=quality)
            if any(re.search(r"identity card|mykad|kad pengenalan", option, re.I) for option in options):
                continue
            if selected.strip():
                pages[key][index] = selected
                hits += 1
    return pages, {"pdf_files": len(pages), "scan_pages_attempted": len(work), "scan_pages_read": hits}
