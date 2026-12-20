"""Hazebox library item checks [library-15dec].

One file, used in two places:
  * Hazebox (server.py): checks an item before it is saved, installed or shared.
  * the public library repo (tools/library_check.py, a copy): the pull-request check and the index build.
Standard library only. It reads files as data and never runs anything from an item.

An item is one folder: item.json + its files (model.glb, images, thumb.jpg, preview.jpg).
Hazebox_Packaging_Plan.md R2 / R6 / R8 / R10.
"""
import hashlib
import json
import os
import re
import struct

SCHEMA_VERSION = 1
# library folder -> the item `type` it holds (same as server.py ITEM_FOLDERS)
FOLDERS = {"props": "gear", "gear": "gear", "fixtures": "fixture", "venues": "venue", "rigging": "rigging"}
# no "rooms": a saved venue carries its whole room, so room presets are not shared on their own (Dave 20 Dec) [no-rooms-20dec]
SCHEMA_OF = {"gear": "gear.schema.json", "fixture": "fixture.schema.json", "venue": "venue.schema.json",
             "rigging": "rigging.schema.json"}

LIMIT_GLB = 3 * 1024 * 1024        # R10: one GLB <= 3 MB
LIMIT_TRIS = 30000                 # R10: <= 30k triangles
LIMIT_TEX = 1024                   # R10: textures <= 1024 px
LIMIT_IMAGE_FILE = 1024 * 1024     # a loose image (gobo, thumb, preview) <= 1 MB
LIMIT_FOLDER = 8 * 1024 * 1024     # whole item folder
LIMIT_JSON = 512 * 1024
ALLOWED_EXT = {".json", ".glb", ".jpg", ".jpeg", ".png"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*$")

# Packaging plan R8 / R10: CC0, CC BY, MIT, own work; NC only with the nonCommercial flag; never ND or NoAI.
LICENCES = {
    "cc0": "CC0", "cc0 1.0": "CC0", "public domain": "CC0",
    "cc by": "CC BY", "cc by 3.0": "CC BY", "cc by 4.0": "CC BY", "cc-by": "CC BY", "cc-by-4.0": "CC BY",
    "cc by-nc": "CC BY-NC", "cc by-nc 3.0": "CC BY-NC", "cc by-nc 4.0": "CC BY-NC", "cc-by-nc-4.0": "CC BY-NC",
    "mit": "MIT", "own": "own", "own work": "own",
}


def licence_class(s):
    """'CC BY 4.0' -> 'CC BY'; None when it isn't on the allow-list"""
    s = re.sub(r"\s+", " ", str(s or "").strip().lower().replace("attribution", "by"))
    if not s:
        return None
    if "nd" in re.split(r"[\s\-/]+", s) or "noderiv" in s.replace(" ", ""):
        return None
    return LICENCES.get(s)


# ------------------------------------------------------------------------------------------------- JSON schema
# A small draft 2020-12 validator for the keywords Hazebox's schemas use: type, enum, const, pattern, minimum,
# required, properties, items, minItems, maxItems, allOf, anyOf, if / then / else, $ref (by file name).

def _type_ok(v, t):
    if isinstance(t, list):
        return any(_type_ok(v, x) for x in t)
    return {"object": isinstance(v, dict), "array": isinstance(v, list), "string": isinstance(v, str),
            "boolean": isinstance(v, bool), "null": v is None,
            "integer": isinstance(v, int) and not isinstance(v, bool),
            "number": isinstance(v, (int, float)) and not isinstance(v, bool)}.get(t, True)


def validate(v, s, schemas, path="item"):
    """errors (list of text) for value v against schema s; schemas: {file name: schema} for $ref"""
    errs = []
    if not isinstance(s, dict):
        return errs
    if "$ref" in s:
        ref = schemas.get(os.path.basename(s["$ref"]))
        if ref is None:
            errs.append("%s: schema %s not found" % (path, s["$ref"]))
        else:
            errs += validate(v, ref, schemas, path)
    if "type" in s and not _type_ok(v, s["type"]):
        return errs + ["%s: should be %s" % (path, s["type"])]
    if "const" in s and v != s["const"]:
        errs.append("%s: should be %r" % (path, s["const"]))
    if "enum" in s and v not in s["enum"]:
        errs.append("%s: %r is not one of %s" % (path, v, ", ".join(map(str, s["enum"]))))
    if isinstance(v, str) and "pattern" in s and not re.search(s["pattern"], v):
        errs.append("%s: %r doesn't match %s" % (path, v, s["pattern"]))
    if isinstance(v, (int, float)) and not isinstance(v, bool) and "minimum" in s and v < s["minimum"]:
        errs.append("%s: below %s" % (path, s["minimum"]))
    if isinstance(v, dict):
        for k in s.get("required", []):
            if k not in v:
                errs.append("%s: %s is missing" % (path, k))
        for k, sub in (s.get("properties") or {}).items():
            if k in v:
                errs += validate(v[k], sub, schemas, "%s.%s" % (path, k))
    if isinstance(v, list):
        if "minItems" in s and len(v) < s["minItems"]:
            errs.append("%s: needs at least %d entries" % (path, s["minItems"]))
        if "maxItems" in s and len(v) > s["maxItems"]:
            errs.append("%s: at most %d entries" % (path, s["maxItems"]))
        if isinstance(s.get("items"), dict):
            for i, x in enumerate(v):
                errs += validate(x, s["items"], schemas, "%s[%d]" % (path, i))
    for sub in s.get("allOf", []):
        errs += validate(v, sub, schemas, path)
    if s.get("anyOf") and not any(not validate(v, sub, schemas, path) for sub in s["anyOf"]):
        errs.append("%s: matches none of the allowed forms (%s)" % (path, "; ".join(
            "/".join(sub.get("required", [])) or "form %d" % i for i, sub in enumerate(s["anyOf"]))))
    if "if" in s:
        if not validate(v, s["if"], schemas, path):
            errs += validate(v, s.get("then", {}), schemas, path)
        else:
            errs += validate(v, s.get("else", {}), schemas, path)
    return errs


def load_schemas(folder):
    out = {}
    for n in os.listdir(folder):
        if n.endswith(".schema.json"):
            with open(os.path.join(folder, n), encoding="utf-8") as fh:
                out[n] = json.load(fh)
    return out


# ------------------------------------------------------------------------------------------------- images / GLB

def image_size(b):
    """(w, h) of PNG or JPEG bytes, or None"""
    if b[:8] == b"\x89PNG\r\n\x1a\n" and len(b) >= 24:
        return struct.unpack(">II", b[16:24])
    if b[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                i += 1
                continue
            m = b[i + 1]
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                i += 2
                continue
            ln = struct.unpack(">H", b[i + 2:i + 4])[0]
            if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", b[i + 5:i + 9])
                return w, h
            i += 2 + ln
    return None


def glb_stats(b):
    """{'tris', 'textures': [(w, h)], 'extensions'} of a GLB, or raises ValueError"""
    if len(b) < 20 or b[:4] != b"glTF":
        raise ValueError("not a GLB file")
    ver, total = struct.unpack("<II", b[4:12])
    if ver != 2:
        raise ValueError("GLB version %d (needs 2)" % ver)
    if total > len(b):
        raise ValueError("GLB is cut short")
    clen, ctype = struct.unpack("<II", b[12:20])
    if ctype != 0x4E4F534A:
        raise ValueError("GLB has no JSON chunk first")
    g = json.loads(b[20:20 + clen].decode("utf-8"))
    binc = b""
    o = 20 + clen
    if o + 8 <= len(b):
        blen, btype = struct.unpack("<II", b[o:o + 8])
        if btype == 0x004E4942:
            binc = b[o + 8:o + 8 + blen]
    acc = g.get("accessors") or []

    def mesh_tris(m):
        t = 0
        for p in m.get("primitives") or []:
            mode = p.get("mode", 4)
            if "indices" in p:
                n = acc[p["indices"]].get("count", 0)
            else:
                pos = (p.get("attributes") or {}).get("POSITION")
                n = acc[pos].get("count", 0) if pos is not None else 0
            t += n // 3 if mode == 4 else max(n - 2, 0) if mode in (5, 6) else 0
        return t
    meshes = g.get("meshes") or []
    uses = {}                       # a mesh drawn by several nodes counts once per node
    for nd in g.get("nodes") or []:
        if "mesh" in nd:
            uses[nd["mesh"]] = uses.get(nd["mesh"], 0) + 1
    tris = sum(mesh_tris(meshes[i]) * k for i, k in uses.items()) if uses else sum(mesh_tris(m) for m in meshes)
    tex = []
    bvs = g.get("bufferViews") or []
    for im in g.get("images") or []:
        if "uri" in im and not str(im["uri"]).startswith("data:"):
            raise ValueError("GLB points at an outside file (%s): textures must be inside the GLB" % im["uri"])
        if "bufferView" in im:
            bv = bvs[im["bufferView"]]
            s = bv.get("byteOffset", 0)
            sz = image_size(binc[s:s + bv.get("byteLength", 0)])
            tex.append(sz or (0, 0))
    for bf in g.get("buffers") or []:
        if "uri" in bf and not str(bf["uri"]).startswith("data:"):
            raise ValueError("GLB points at an outside buffer file")
    return {"tris": tris, "textures": tex, "extensions": sorted(g.get("extensionsUsed") or [])}


def sha256(b):
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------------------------------------- one item

def check_item(path, folder, schemas, share=False, owner=None):
    """Check one item folder. folder: props | gear | fixtures | venues | rigging.
    share=True adds the rules for the public library (credits, licences, preview picture, id = folder name, owner).
    owner: the GitHub login that may publish under this id (its author part), or None to skip that rule.
    Returns {'ok', 'errors', 'warnings', 'item', 'files': [{name, size, sha256}], 'stats'}."""
    errs, warn, files = [], [], []
    stats = {"bytes": 0, "tris": 0, "maxTex": 0, "glbs": 0}
    out = {"ok": False, "errors": errs, "warnings": warn, "item": None, "files": files, "stats": stats}
    name = os.path.basename(os.path.normpath(path))
    typ = FOLDERS.get(folder)
    if not typ:
        errs.append("unknown library folder %s" % folder)
        return out
    try:
        entries = sorted(os.listdir(path))
    except OSError as e:
        errs.append("can't read the folder: %s" % e)
        return out
    blobs = {}
    for n in entries:
        f = os.path.join(path, n)
        if os.path.islink(f):
            errs.append("%s: links aren't allowed" % n)
            continue
        if os.path.isdir(f):
            errs.append("%s: sub-folders aren't allowed (keep every file next to item.json)" % n)
            continue
        ext = os.path.splitext(n)[1].lower()
        if n.startswith("."):
            continue
        if ext not in ALLOWED_EXT:
            errs.append("%s: only .json, .glb, .jpg and .png files are allowed" % n)
            continue
        if ext == ".json" and n != "item.json":
            errs.append("%s: the only JSON file is item.json" % n)
            continue
        size = os.path.getsize(f)
        stats["bytes"] += size
        with open(f, "rb") as fh:
            b = fh.read()
        blobs[n] = b
        files.append({"name": n, "size": size, "sha256": sha256(b)})
    if stats["bytes"] > LIMIT_FOLDER:
        errs.append("the item is %.1f MB in all (limit %d MB)" % (stats["bytes"] / 1048576.0, LIMIT_FOLDER // 1048576))
    if "item.json" not in blobs:
        errs.append("item.json is missing")
        return out
    if len(blobs["item.json"]) > LIMIT_JSON:
        errs.append("item.json is over %d KB" % (LIMIT_JSON // 1024))
    try:
        it = json.loads(blobs["item.json"].decode("utf-8"))
    except ValueError as e:
        errs.append("item.json doesn't parse: %s" % e)
        return out
    out["item"] = it
    if not isinstance(it, dict):
        errs.append("item.json must hold an object")
        return out
    if it.get("type") != typ:
        errs.append("type is %r, but items in %s/ must be %r" % (it.get("type"), folder, typ))
    sch = schemas.get(SCHEMA_OF.get(typ, ""))
    if sch is None:
        errs.append("no schema for type %s" % typ)
    else:
        errs += validate(it, sch, schemas)
    if folder == "props" and it.get("role") not in (None, "prop"):
        errs.append("props/ holds venue props (role 'prop')")
    if folder == "gear" and it.get("role") != "stage":
        errs.append("gear/ holds stage gear (role 'stage')")
    if folder == "venues" and it.get("role") != "layout":
        errs.append("venues/ holds venue layouts (role 'layout')")
    if folder == "rooms" and it.get("role") != "room":
        errs.append("rooms/ holds room presets (role 'room')")

    # models and pictures
    for n, b in blobs.items():
        ext = os.path.splitext(n)[1].lower()
        if ext == ".glb":
            stats["glbs"] += 1
            if len(b) > LIMIT_GLB:
                errs.append("%s is %.1f MB (limit 3 MB)" % (n, len(b) / 1048576.0))
            try:
                g = glb_stats(b)
            except (ValueError, KeyError, IndexError, TypeError, struct.error, UnicodeDecodeError) as e:
                errs.append("%s: %s" % (n, e))
                continue
            stats["tris"] += g["tris"]
            if g["tris"] > LIMIT_TRIS:
                errs.append("%s has %d triangles (limit %d)" % (n, g["tris"], LIMIT_TRIS))
            for w, h in g["textures"]:
                stats["maxTex"] = max(stats["maxTex"], w, h)
                if max(w, h) > LIMIT_TEX:
                    errs.append("%s has a %d x %d texture (limit %d px)" % (n, w, h, LIMIT_TEX))
            bad = [x for x in g["extensions"] if x in ("KHR_texture_basisu", "EXT_texture_webp")]
            if bad:
                errs.append("%s uses %s (use JPEG / PNG textures)" % (n, ", ".join(bad)))
        elif ext in (".jpg", ".jpeg", ".png"):
            sz = image_size(b)
            if not sz:
                errs.append("%s isn't a readable JPEG / PNG" % n)
                continue
            if len(b) > LIMIT_IMAGE_FILE:
                errs.append("%s is over 1 MB" % n)
            lim = 512 if n == "thumb.jpg" else 1280 if n == "preview.jpg" else LIMIT_TEX
            if max(sz) > lim:
                errs.append("%s is %d x %d (limit %d px)" % (n, sz[0], sz[1], lim))
    if typ == "venue" and stats["glbs"]:
        errs.append("venue items carry no models of their own: put props in their own items and list them in requires")
    if typ == "gear" and not stats["glbs"] and not (isinstance(it.get("def"), dict) and not it["def"].get("file")):
        errs.append("a prop / gear item needs its model (.glb)")

    # credits: every model / picture an item uses (not thumb / preview, which Hazebox makes)
    assets = it.get("assets") if isinstance(it.get("assets"), list) else []
    listed = {a.get("file") for a in assets if isinstance(a, dict)}
    for n in blobs:
        if n in ("item.json", "thumb.jpg", "preview.jpg"):
            continue
        if n not in listed:
            (errs if share else warn).append("%s isn't listed in assets (creator, source link, licence)" % n)
    nc = False
    for a in assets:
        if not isinstance(a, dict):
            continue
        f = a.get("file")
        if f and f not in blobs:
            warn.append("assets lists %s, which isn't in the folder" % f)
        lc = licence_class(a.get("licence"))
        if lc == "CC BY-NC":
            nc = True
        if share:
            if not lc:
                errs.append("%s: licence %r isn't allowed in the library (CC0, CC BY, CC BY-NC with the non-commercial "
                            "flag, MIT or your own work; no ND)" % (f, a.get("licence") or "(none)"))
            if not str(a.get("creator") or "").strip():
                errs.append("%s: creator is missing" % f)
            if lc not in (None, "own") and not re.match(r"^https?://", str(a.get("sourceUrl") or "")):
                errs.append("%s: sourceUrl (the page you got it from) is missing" % f)
            if re.search(r"(^|[^a-z])no-?ai([^a-z]|$)", json.dumps(a).lower()):
                errs.append("%s: NoAI-tagged sources aren't used" % f)
    if nc and not it.get("nonCommercial"):
        errs.append("a CC BY-NC asset needs \"nonCommercial\": true in item.json")

    # sharing rules
    iid = it.get("id")
    if share:
        if not isinstance(iid, str) or not ID_RE.match(iid):
            errs.append("id must be author.slug in lower case")
        elif iid != name:
            errs.append("the folder name must be the id (%s)" % iid)
        elif iid.startswith(("hazebox.", "my.")):
            errs.append("ids starting hazebox. or my. are reserved")
        elif owner and iid.split(".")[0] != owner.lower():
            errs.append("%s is published under %s. but this account is %s" % (iid, iid.split(".")[0], owner))
        if not it.get("name"):
            errs.append("name is missing")
        if not isinstance(it.get("version"), int) or it.get("version", 0) < 1:
            errs.append("version (1, 2, ...) is missing")
        if "preview.jpg" not in blobs:
            errs.append("preview.jpg (the picture Hazebox makes when you share) is missing")
        if "thumb.jpg" not in blobs:
            warn.append("thumb.jpg is missing (the Library tab shows a blank tile)")
        txt = json.dumps(it)
        if "my." in txt and re.search(r'"my\.[a-z0-9-]+"', txt):
            errs.append("the item refers to one of your own items (my.something): share that one too")
    req = it.get("requires")
    if req is not None and not (isinstance(req, list) and all(isinstance(x, str) for x in req)):
        errs.append("requires must be a list of item ids")
    out["ok"] = not errs
    return out


def summary_line(r):
    s = r["stats"]
    return "%s, %.2f MB%s%s" % ("OK" if r["ok"] else "%d problem%s" % (len(r["errors"]), "" if len(r["errors"]) == 1 else "s"),
                                s["bytes"] / 1048576.0, ", %d triangles" % s["tris"] if s["glbs"] else "",
                                ", textures up to %d px" % s["maxTex"] if s["maxTex"] else "")


def index_entry(path, folder, r):
    """the index.json entry for a checked item"""
    it = r["item"] or {}
    assets = [a for a in it.get("assets") or [] if isinstance(a, dict)]
    return {"id": it.get("id"), "folder": folder, "type": it.get("type"), "role": it.get("role"),
            "name": it.get("name"), "version": it.get("version", 1), "author": it.get("author"),
            "description": it.get("description"), "tags": it.get("tags") or [], "size": it.get("size"),
            "nonCommercial": bool(it.get("nonCommercial")), "requires": it.get("requires") or [],
            "credits": [{k: a.get(k) for k in ("file", "creator", "sourceUrl", "licence") if a.get(k)} for a in assets],
            "tris": r["stats"]["tris"], "bytes": r["stats"]["bytes"], "files": r["files"],
            "thumb": "thumb.jpg" if any(f["name"] == "thumb.jpg" for f in r["files"]) else None}
