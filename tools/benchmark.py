"""Print aggregate checks without exposing lecturer records."""
import argparse
from pathlib import Path
from time import perf_counter
from concurrent.futures import ThreadPoolExecutor
from freight.domain import Freight
from freight.extract import read_pages

QUESTIONS = (
    ("The cargo was undervalued. What should we provide?", "SOP-IMP-02"),
    ("Who should look at the tariff heading?", "SOP-IMP-01"),
    ("The depot ran out. Who can help?", "SOP-EXP-03"),
    ("The booking deadline passed. What's the process?", "SOP-EXP-01"),
    ("Can we collect without release?", "SOP-IMP-06"),
    ("The port yard is full. What do we do?", "SOP-IMP-08"),
    ("The customs agency wants to open the container.", "SOP-IMP-03"),
    ("The documents do not agree.", "SOP-IMP-07"),
    ("How is detention billed?", "TAR-01"),
    ("Who is responsible for demurrage?", "POL-01"),
)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("data_root", type=Path)
    parser.add_argument("--ocr", action="store_true")
    args = parser.parse_args()
    start = perf_counter()
    pages, stats = read_pages(args.data_root, args.ocr)
    freight = Freight(args.data_root, pages)
    print(f"Preparation: {perf_counter()-start:.2f} seconds.", stats)
    print(f"Shipments: {len(freight.jobs)}; linked document pages: {sum(map(len,freight.documents.values()))}; "
          f"current procedures: {len(freight.catalog)}.")
    for mode in (False, True):
        hits, cited = 0, 0
        for question, expected in QUESTIONS:
            docs = freight.search(question, keyword=mode)["procedures"]
            hits += expected in {d["doc"] for d in docs}
            cited += all(0 < d["page"] <= len(freight.catalog[d["doc"]]["pages"]) and bool(d["section"]) for d in docs)
        print(f"{'Keyword' if mode else 'Concept'} retrieval: {hits}/{len(QUESTIONS)} expected procedure hits; "
              f"{cited}/{len(QUESTIONS)} queries passed citation bounds.")
    jobs = sorted(freight.jobs)
    start = perf_counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        result = list(pool.map(freight.shipment, jobs * 8))
    print(f"{len(result)} concurrent shipment lookups in {perf_counter()-start:.3f}s.")
    print(f"Cause supported: {sum(bool(r['primary']) for r in result[:len(jobs)])}/{len(jobs)} "
          "(coverage only; no independent ground-truth labels).")

if __name__ == "__main__":
    main()