"""Builds index.json, the catalogue Hazebox's Library tab reads.

    python -I tools/build_index.py --commit <sha> --repo <owner/name> --out _index/index.json

Every item that passes the checks goes in; one that doesn't is left out and printed. Files are fetched from
https://raw.githubusercontent.com/<repo>/<commit>/<path><file>, so an index always points at one fixed commit.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import library_check as L  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    schemas = L.load_schemas(os.path.join(ROOT, "schemas"))
    items, skipped = [], []
    for fo in sorted(L.FOLDERS):
        d = os.path.join(ROOT, "items", fo)
        for iid in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            p = os.path.join(d, iid)
            if iid.startswith(".") or not os.path.isdir(p):
                continue
            r = L.check_item(p, fo, schemas, share=True)
            if not r["ok"]:
                skipped.append("%s/%s: %s" % (fo, iid, "; ".join(r["errors"])))
                continue
            e = L.index_entry(p, fo, r)
            e["path"] = "items/%s/%s/" % (fo, iid)
            items.append(e)
    idx = {"schema": 1, "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "repo": a.repo,
           "commit": a.commit, "raw": "https://raw.githubusercontent.com/%s/%s/" % (a.repo, a.commit),
           "items": items}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(idx, fh, indent=1, ensure_ascii=False)
    print("index.json: %d items" % len(items))
    for s in skipped:
        print("left out:", s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
