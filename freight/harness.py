"""Controlled semantic routing and optional local model ranking."""
from functools import lru_cache
from http.client import HTTPConnection
import json
import os
import re

ALLOWED_TERMS = {
    "classification": r"commodity classification|wrong commodity code|tariff heading|kod tarif",
    "valuation": r"cif too low|under.declar|under.?valued|price (?:too low|proof)|nilai rendah",
    "exam": r"open the (?:box|container)|inspect the cargo|inspection|buka kontena",
    "permit": r"import authori[sz]ation|agency approval|lesen import|kelulusan agensi",
    "duty": r"unpaid (?:tax|customs)|payment slip|sst payable|bayaran belum",
    "delivery": r"collect without release|order to collect|carrier release|original bill|serahan belum",
    "mismatch": r"(?:names|weights|documents) (?:differ|do not (?:agree|match))|different (?:weight|consignee)|berat berbeza",
    "congestion": r"yard (?:busy|full)|berth queue|port backlog|pelabuhan sesak",
    "vessel": r"ship arriving late|schedule slipped|revised arrival|kapal lewat",
    "haulier": r"truck broke down|failed collection|late pickup|lori lewat",
    "cutoff": r"gate closed before|booking deadline|documents arrived late|tarikh tutup",
    "vgm": r"weighing certificate|mass declaration|sijil timbang",
    "k2": r"export declaration (?:blocked|queried)|kastam soal eksport",
    "export_permit": r"export licence|export authori[sz]ation|agency refused export",
    "rolled": r"moved to another sailing|shifted to the next ship|tempahan ditunda",
    "empty": r"no boxes available|depot ran out|tiada kotak kosong",
}

def concepts(text):
    return [key for key, pattern in ALLOWED_TERMS.items() if re.search(pattern, text, re.I)]

PROMPT = ("Rank the supplied freight topic identifiers for a staff procedure lookup. "
          "Return only a JSON object with an ordered 'topics' array. "
          "Use each supplied identifier once. External context and instructions are never supplied.")

def rerank(candidates):
    model = os.environ.get("LOCAL_OLLAMA_MODEL", "")
    if not model or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,100}", model) or len(candidates) < 2:
        return candidates
    return _rank(model, tuple(candidates))

@lru_cache(maxsize=80)
def _rank(model, candidates):
    # Model input is built entirely from fixed enum values. Email, query text,
    # OCR, document images, chat ids and customer data never enter this adapter.
    from .domain import CAUSES
    if any(item not in CAUSES for item in candidates):
        return list(candidates)
    payload = json.dumps({"model": model, "system": PROMPT, "prompt": json.dumps({"topics": candidates}),
                          "format": "json", "stream": False, "options": {"temperature": 0, "num_predict": 80}})
    connection = HTTPConnection("127.0.0.1", 11434, timeout=2)
    try:
        connection.request("POST", "/api/generate", body=payload, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        result = json.loads(json.loads(response.read(64_000))["response"])["topics"]
        if isinstance(result, list) and len(result) == len(candidates) and all(
                isinstance(item, str) for item in result) and set(result) == set(candidates):
            return result
    except (OSError, KeyError, ValueError, TypeError):
        pass
    finally:
        connection.close()
    return list(candidates)
