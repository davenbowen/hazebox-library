# Hazebox library

Shared items for Hazebox, an independent visualizer and companion app for MaestroDMX: venue props, stage gear, fixture types and venues, made and shared by Hazebox users.

You don't need to visit this repository to use it. Hazebox's **Library** tab browses, previews and installs
items, and its **Share** button sends your own items here as a pull request.

## What's in an item
One folder per item, under `items/<type>/<author>.<name>/`:

| File | What it is |
|---|---|
| `item.json` | the description (schemas in `schemas/`) |
| `*.glb` | the model (props and stage gear; fixture types use a built-in body) |
| `thumb.jpg` | the Library tab tile (512 px or less) |
| `preview.jpg` | the picture Hazebox makes when you share it (shown on the pull request) |

Types: `props` (venue props), `gear` (stage gear), `fixtures` (fixture types), `venues` (saved venues; a venue carries
its whole room, so rooms aren't shared on their own).

**Data only.** No scripts, shaders or anything that runs. Only `item.json`, `.glb`, `.jpg` and `.png` files.

**Limits.** A model is 3 MB or less, 30,000 triangles or less, with textures of 1024 px or less. Hazebox's
Import model shrinks bigger downloads to fit.

## Licences
- `item.json` files are **CC0** (public domain, see `LICENSE.md`), so anyone may reuse the descriptions.
- Every model and picture keeps **its own licence**, recorded in its item's `assets` with the creator and the
  page it came from. Allowed: CC0, CC BY, MIT, or your own work. CC BY-NC models are allowed when the item
  sets `"nonCommercial": true`. No ND licences, and nothing from a source tagged NoAI.
- Hazebox builds its Credits list from the items you install.

## How contributions are checked
Every pull request gets an automatic check (`tools/check_pr.py`): schema, file types, the model parses, the
size / triangle / texture limits, credits and licences, unique ids, no duplicate models, and that a contributor
only changes items under their own GitHub name (`<login>.<name>`). The check posts its summary and the preview
pictures on the pull request.

- **Returning contributors** (at least one merged contribution): merged automatically once the check passes.
- **First contribution:** waits for a review by the library owner.

An update to your own item raises its `version`; Hazebox users see an Update button.

To report a broken, mislabelled or wrongly licensed item, open an issue (Report an item).

## Building the catalogue
`index.json` is rebuilt on every change to `main` (`tools/build_index.py`) and published on the `index` branch.
Hazebox reads it from `https://raw.githubusercontent.com/davenbowen/hazebox-library/index/index.json`.

Coding agents: see `AGENTS.md`.
