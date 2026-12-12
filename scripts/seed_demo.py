"""Load an industry pack into the app's database (same loader the Home page uses).

    python scripts/seed_demo.py                    # e-commerce (NexaCart)
    python scripts/seed_demo.py --pack hr --wipe   # replace the current workspace with the HR pack
    python scripts/seed_demo.py --list
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pagely import db, templates  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default="ecommerce", choices=list(templates.TEMPLATES))
    ap.add_argument("--wipe", action="store_true", help="delete the current documents, logs and tickets first")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        for t in templates.TEMPLATES.values():
            print(f"{t.id:<10} {t.icon} {t.title:<26} {len(t.doc_files())} documents · {t.pain}")
        sys.exit(0)
    db.init_db()
    out = templates.load_template(a.pack, wipe=a.wipe, progress=print)
    print(f"Loaded '{a.pack}': {out['loaded']} new document(s), {len(out['skipped'])} already present.")
    for d in db.list_documents():
        print(f"  {d['filename']:<34} pages={d['pages']} chunks={d['chunks']} status={d['status']} audience={d['audience']}")
