"""Merge step for library pull requests (.github/workflows/merge.yml). Trusted code from the default branch.

Finds the pull request the finished check belongs to, posts (or updates) one comment with the check summary and
the preview pictures, and merges when:
  * the check passed (the workflow's own conclusion, not the uploaded file),
  * every changed file is under items/<type>/<author>.<name>/ (so the check that ran was this branch's own code),
  * the author is the owner or already has a merged pull request here (returning contributor).
Otherwise it leaves the pull request for the owner to review. Standard library only.
"""
import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request

API = "https://api.github.com"
REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GH_TOKEN"]
MARK = "<!-- hazebox-library-check -->"


def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + TOKEN, "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "hazebox-library"})
    with urllib.request.urlopen(req, timeout=30) as r:
        t = r.read()
        return json.loads(t) if t else {}


def pages(path):
    out, n = [], 1
    while True:
        sep = "&" if "?" in path else "?"
        got = call("GET", "%s%sper_page=100&page=%d" % (path, sep, n))
        out += got
        if len(got) < 100:
            return out
        n += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    a = ap.parse_args()
    head, conclusion, owner = os.environ["HEAD_SHA"], os.environ["CONCLUSION"], os.environ["OWNER"]
    pr = next((p for p in pages("/repos/%s/pulls?state=open" % REPO) if p["head"]["sha"] == head), None)
    if not pr:
        print("no open pull request has head", head)
        return 0
    n, author = pr["number"], pr["user"]["login"]
    files = pages("/repos/%s/pulls/%d/files" % (REPO, n))
    names = [f["filename"] for f in files] + [f["previous_filename"] for f in files if f.get("previous_filename")]
    own = re.compile(r"^items/[a-z]+/%s\.[a-z0-9][a-z0-9-]*/[^/]+$" % re.escape(author.lower()))
    is_owner = author.lower() == owner.lower()
    items_only = bool(names) and all(own.match(x) or (is_owner and x.startswith("items/")) for x in names)
    if is_owner:
        returning = True
    else:
        q = urllib.parse.quote("repo:%s is:pr is:merged author:%s" % (REPO, author))
        returning = call("GET", "/search/issues?q=" + q).get("total_count", 0) > 0
    passed = conclusion == "success"

    try:
        with open(os.path.join(a.result, "summary.md"), encoding="utf-8") as fh:
            summary = fh.read()[:20000]
    except OSError:
        summary = "### Hazebox library check\n\nNo result was uploaded (the check didn't finish)."
    summary = summary.replace("@", "@​")
    if not items_only and not is_owner:   # the check that ran may not be this branch's: don't show its words
        summary = "### Hazebox library check\n\nThis pull request changes files outside your own item folders."

    pics = []
    folders = sorted({"/".join(x.split("/")[:3]) for x in names if x.startswith("items/") and x.count("/") >= 3})
    hr = pr["head"]["repo"]["full_name"] if pr["head"].get("repo") else REPO
    for fo in folders[:10]:
        # passing items always have preview.jpg; otherwise only show it if this PR adds or changes it
        if passed or any(f["filename"] == fo + "/preview.jpg" and f["status"] != "removed" for f in files):
            pics.append("**%s**<br><img src=\"https://raw.githubusercontent.com/%s/%s/%s/preview.jpg\" width=\"480\">"
                        % (fo[len("items/"):], hr, head, fo))
    if passed and items_only and returning:
        verdict = "All checks passed: merging."
    elif passed and items_only:
        verdict = "All checks passed. This is a first contribution, so it waits for a review by the library owner."
    elif passed:
        verdict = "The checks passed, but this changes more than the contributor's own items: it waits for a review."
    else:
        verdict = "Some checks failed. Fix the items in Hazebox (Library tab > Mine) and share again, or push a fix."
    body = "%s\n%s\n\n%s\n\n%s" % (MARK, summary.strip(), "\n\n".join(pics), verdict)

    mine = [c for c in pages("/repos/%s/issues/%d/comments" % (REPO, n))
            if MARK in (c.get("body") or "") and c["user"]["login"] == "github-actions[bot]"]
    if mine:
        call("PATCH", "/repos/%s/issues/comments/%d" % (REPO, mine[0]["id"]), {"body": body})
    else:
        call("POST", "/repos/%s/issues/%d/comments" % (REPO, n), {"body": body})

    if passed and items_only and returning:
        call("PUT", "/repos/%s/pulls/%d/merge" % (REPO, n), {"merge_method": "squash", "sha": head,
                                                          "commit_title": "%s (#%d)" % (pr["title"][:200], n)})
        # merges made with the workflow token don't start other workflows: start the index build by hand
        call("POST", "/repos/%s/actions/workflows/index.yml/dispatches" % REPO, {"ref": pr["base"]["ref"]})
        print("merged #%d" % n)
    else:
        print("left #%d for review (passed=%s itemsOnly=%s returning=%s)" % (n, passed, items_only, returning))
    return 0


if __name__ == "__main__":
    sys.exit(main())
