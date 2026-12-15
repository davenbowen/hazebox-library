# Authoring Hazebox library items (for coding agents)

You can add items to this repository directly, or (better) build them in Hazebox and use its Share button or the
`library_submit` MCP tool, which renders the preview picture and runs the same checks.

## Rules
1. One folder per item: `items/<props|gear|fixtures|venues|rooms>/<github-login>.<slug>/`. The slug is lower case,
   letters, digits and hyphens. The folder name is the item's `id`.
2. Files: `item.json` (required), `*.glb`, `*.jpg`, `*.png`. No sub-folders, no other file types, nothing that runs.
3. `item.json` validates against `schemas/<type>.schema.json` (which includes `schemas/common.schema.json`):
   `schema: 1`, `type` (`gear` for props and stage gear, `fixture`, `venue`), `id`, `name`, `version` (1, then
   raise it on every change), `author`, `tags`, `size` [w, h, d] in metres, `assets`, and the type's own fields.
4. Models: GLB 2.0 with embedded JPEG / PNG textures, 3 MB or less, 30,000 triangles or less, textures 1024 px or
   less. Metres; the front faces +Z; centred, with the base at y = 0.
5. Credits: every model or image (other than `thumb.jpg` / `preview.jpg`) is listed in `assets` with `file`,
   `creator`, `sourceUrl` and `licence` (CC0, CC BY 4.0, CC BY-NC 4.0 + `"nonCommercial": true`, MIT, or `own`).
   Never ND, never a source tagged NoAI.
6. `preview.jpg` (1280 px or less) is required: a render of the item. `thumb.jpg` (512 px or less) is the tile.
7. Venues carry no models: they list the props they use in `requires` (library ids); those must be in the
   library or in the same pull request.
8. Only change items under your own login. Never edit `tools/`, `schemas/` or `.github/` in a contribution.

## Item shapes
- **Venue prop** (`items/props`): `type: gear`, `role: prop`, either the short form
  `prop: {type, mount: floor|wall|ceiling|table-top, sets, style}` with `model.glb`, or a full `def` like
  Hazebox's built-in props (`def.file` names the GLB).
- **Stage gear** (`items/gear`): `type: gear`, `role: stage`, `table: items`, `def: {label, cat, size, file, ...}`.
- **Fixture type** (`items/fixtures`): `type: fixture`, `family`, `key` (= id), `def` (the rig type: `label`,
  `kind`, beam / field angles, pan / tilt range, body sizes, colour wheel ...). Uses a built-in renderer kind.
- **Venue** (`items/venues`): `type: venue`, `role: layout`, `def: {label, base, room, snapshot}`, `requires`.
- **Room preset** (`items/rooms`): `type: venue`, `role: room`, `def` like Hazebox's room presets.

## Check locally
```
python3 -I tools/check_pr.py --base origin/main --author <your-login> --owner davenbowen --out result
```
