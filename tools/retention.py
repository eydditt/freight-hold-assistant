"""Operator-run retention for the local prototype database."""
import argparse
from pathlib import Path
from time import time
from freight.tickets import Store

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("At least one retention day is required.")
    path = Path(__file__).resolve().parents[1] / "runtime/staff.sqlite3"
    if not path.is_file():
        parser.error("No staff database is present.")
    store = Store(path)
    cutoff = time() - 86400 * args.days
    with store.db() as db:
        if args.apply:
            db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        ids = db.execute("SELECT id FROM tickets WHERE status='Closed' AND created<?", (cutoff,)).fetchall()
        print(f"{len(ids)} closed ticket(s) eligible.")
        if args.apply:
            db.executemany("DELETE FROM audit WHERE ticket=?", ids)
            db.executemany("DELETE FROM tickets WHERE id=?", ids)
            db.execute("DELETE FROM sessions WHERE expires<?", (time(),))
            store.audit(db, "local-operator", f"Retention purge: {len(ids)} closed tickets")
    if args.apply:
        with store.db() as db:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            db.execute("VACUUM")

if __name__ == "__main__":
    main()