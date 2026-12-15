"""Pull-request check for the Hazebox library.

Run by .github/workflows/check.yml on the PR's merge commit (read-only token, no secrets):
    python -I tools/check_pr.py --base <base sha> --author <PR author login> --owner <repo owner> --out result
Writes result/summary.md (posted on the PR) and result/result.json, and exits 1 when a rule fails.
It reads the PR's files as data only.
"""
import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import library_check as L  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ITEMS = os.path.join(ROOT, "items")


def git(*a):
    return subprocess.run(["git", "-C", ROOT] + list(a), capture_output=True, text=True, check=True).stdout


def safe(s):
    """text from a PR, made harmless in a comment: no @-mentions, no HTML, one line"""
    s = re.sub(r"[\r\n]+", " ", str(s))
    return s.replace("@", "@​").replace("<", "&lt;").replace(">", "&gt;")[:300]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--author", required=True)
    ap.add_argument("--owner", required=True)
    ap.add_argument("--out", default="result")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    author, owner = a.author.lower(), a.owner.lower()
    is_owner = author == owner
    changed = [x for x in git("diff", "--name-only", "--no-renames", a.base, "HEAD").splitlines() if x.strip()]
    schemas = L.load_schemas(os.path.join(ROOT, "schemas"))

    problems, lines, items = [], [], []
    outside = [f for f in changed if not re.match(r"^items/[a-z]+/[^/]+/[^/]+$", f)]
    if outside:
        if is_owner:
            lines.append("Changes outside items/ (owner): " + ", ".join(safe(f) for f in outside[:20]))
        else:
            problems.append("Only files under items/<type>/<your-login>.<name>/ can be changed in a contribution. "
                            "Changed: " + ", ".join(safe(f) for f in outside[:20]))
    folders = sorted({tuple(f.split("/")[1:3]) for f in changed if f.startswith("items/") and f.count("/") >= 3})

    # every GLB hash already in the library, for the duplicate check
    known = {}
    for fo in L.FOLDERS:
        d = os.path.join(ITEMS, fo)
        for iid in os.listdir(d) if os.path.isdir(d) else []:
            if (fo, iid) in folders:
                continue
            p = os.path.join(d, iid)
            for n in os.listdir(p) if os.path.isdir(p) else []:
                if n.endswith(".glb"):
                    with open(os.path.join(p, n), "rb") as fh:
                        known[L.sha256(fh.read())] = "%s/%s" % (fo, iid)

    ids_elsewhere = {}
    for fo in L.FOLDERS:
        d = os.path.join(ITEMS, fo)
        for iid in os.listdir(d) if os.path.isdir(d) else []:
            ids_elsewhere.setdefault(iid, set()).add(fo)

    for fo, iid in folders:
        p = os.path.join(ITEMS, fo, iid)
        rec = {"folder": fo, "id": iid, "ok": False}
        items.append(rec)
        if fo not in L.FOLDERS:
            problems.append("items/%s/ isn't a library folder (%s)" % (safe(fo), ", ".join(L.FOLDERS)))
            continue
        if not is_owner and iid.split(".")[0] != author:
            problems.append("%s/%s: you can only add or change items whose id starts with %s." % (fo, safe(iid), author))
            continue
        if not os.path.isdir(p):
            rec.update(ok=True, removed=True)
            lines.append("- **%s/%s**: removed" % (fo, safe(iid)))
            continue
        r = L.check_item(p, fo, schemas, share=True, owner=None if is_owner else author)
        errs = list(r["errors"])
        it = r["item"] or {}
        if len(ids_elsewhere.get(iid, ())) > 1:
            errs.append("the id %s is used in more than one folder (%s)" % (iid, ", ".join(sorted(ids_elsewhere[iid]))))
        try:   # an update must raise the version
            old = json.loads(git("show", "%s:items/%s/%s/item.json" % (a.base, fo, iid)))
            if not isinstance(it.get("version"), int) or it["version"] <= int(old.get("version", 1)):
                errs.append("this updates an existing item: raise version above %s" % old.get("version", 1))
            rec["update"] = True
        except (subprocess.CalledProcessError, ValueError):
            rec["update"] = False
        for f in r["files"]:
            if f["name"].endswith(".glb") and f["sha256"] in known:
                errs.append("%s is the same model file as %s" % (f["name"], known[f["sha256"]]))
        for req in it.get("requires") or []:
            if not any(os.path.isdir(os.path.join(ITEMS, x, req)) for x in L.FOLDERS):
                errs.append("requires %s, which isn't in the library (share it in the same pull request)" % safe(req))
        rec.update(ok=not errs, name=it.get("name"), version=it.get("version"), summary=L.summary_line(r),
                   nonCommercial=bool(it.get("nonCommercial")), preview="preview.jpg" in [f["name"] for f in r["files"]])
        head = "- **%s/%s** %s v%s: %s" % (fo, safe(iid), safe(it.get("name") or ""), it.get("version"),
                                          "OK" if not errs else "%d problem%s" % (len(errs), "" if len(errs) == 1 else "s"))
        lines.append(head + ("  (non-commercial)" if it.get("nonCommercial") else ""))
        lines.append("  - " + safe(L.summary_line(r)))
        for a_ in it.get("assets") or []:
            if isinstance(a_, dict):
                lines.append("  - %s: %s, %s, %s" % (safe(a_.get("file")), safe(a_.get("creator") or "?"),
                                                    safe(a_.get("licence") or "?"), safe(a_.get("sourceUrl") or "")))
        for e in errs:
            lines.append("  - :x: " + safe(e))
        for w in r["warnings"]:
            lines.append("  - :warning: " + safe(w))
        problems += ["%s/%s: %s" % (fo, iid, e) for e in errs]

    if not folders and not outside:
        problems.append("No item changes found.")
    ok = not problems
    md = ["### Hazebox library check: %s" % ("passed" if ok else "failed"), ""] + lines
    if problems and not lines:
        md += ["- :x: " + safe(p) for p in problems]
    elif outside and not is_owner:
        md += ["", ":x: " + safe(problems[0])]
    with open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    with open(os.path.join(a.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump({"ok": ok, "itemsOnly": not outside, "items": items, "problems": problems}, fh, indent=1)
    print("\n".join(md))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
