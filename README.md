# gbruce-nodes

ComfyUI custom node pack.

## Krea 2 style catalogue (`krea2_styles.py`)

Nodes for the [k2styles/krea-2-style-loras-archive](https://huggingface.co/k2styles/krea-2-style-loras-archive)
— **988 style LoRAs** for `krea/Krea-2-Turbo`. Each style's trigger phrase is
copied from the archive's own README frontmatter (`instance_prompt`) into
`styles.json`, so no node ever invents one and nothing is fetched at run time.

Weights go in:

```
<comfy>/models/loras/krea2/styles/<style>.safetensors
```

Only the `*-comfy.safetensors` variants are used (the archive remaps
`base_model.model.` to `diffusion_model.` for ComfyUI); they are re-named to
`<style>.safetensors`.

### Nodes (category `Krea2`)

| node | inputs | outputs |
|---|---|---|
| **Krea2 Style LoRA (load + trigger)** | `model`, `style`, `strength_model` (1.1 default), optional `clip` (passthrough) | `model`, `clip`, `trigger` |
| **Krea2 Prompt + Trigger** | `text`, `trigger` (link from the loader), `position`, `skip_if_present` | `text` |
| **Krea2 Style Prompt** | `text`, `style`, `position`, optional `trigger_override` | `text` |
| **Krea2 Style Strings** | `style`, optional `trigger_override` | `lora_name`, `trigger`, `title` |
| **Krea2 Style List** | `include_triggers` | UI text of the whole catalogue |

Typical wiring:

```
UNETLoader ──model──> Krea2 Style LoRA (load + trigger) ──model──> KSampler
                              └──trigger──> Krea2 Prompt + Trigger ──text──> CLIPTextEncode
```

### Why a loader node and not "just the name"
ComfyUI validates a linked combo input against its option list, so a `STRING`
output **cannot** be wired into `LoraLoader.lora_name` — the queue fails with
`return_type_mismatch ... received_type(STRING) mismatch input_type([...])`.
`Krea2StyleLoader` applies the LoRA itself (resolving the filename through
`folder_paths.get_filename_list("loras")`, exactly like the built-in loader) and
exports the trigger phrase for the prompt side.

LoRA files are cached per path+mtime (4 entries) because each one is ~230 MB.

### strengths: which knob does anything

- `strength_model` — how hard the style is applied to the diffusion model. This is
  the only strength knob: 0 = style off, 1.0 = as trained (node default 1.1),
  negative inverts, much above ~1.5 starts to burn.
- **There is no `strength_clip`.** All 988 files hold 528 `diffusion_model.*`
  tensors and *zero* text-encoder tensors, so a clip strength could not change a
  single pixel (measured: `0` and `8` render byte-identical, while
  `strength_model` 1.1 vs 0 moves 96.6 % of pixels). The optional `clip` input
  exists only as a passthrough so the node can sit inline between `CLIPLoader` and
  `CLIPTextEncode`, and it is returned untouched. A style's prompt side is the
  trigger phrase, not a patched text encoder.

A/B note: the first render after a model load can differ slightly from later ones
while the model warms up — run each side twice before trusting a diff.

### previews: see the style before you render

Each style directory in the archive ships up to six example renders
(`images/ex_1..6.png`) — the pictures the original site shows for that style.
There are 4,948 of them in total (a few styles have gaps, e.g. `misty-ink-wash`
starts at `ex_2`), and they fetch as 512 px WebP — 0.14 GB for all 988 styles:

```
python scripts/fetch_previews.py            # all 988, resumable, 12 workers
python scripts/fetch_previews.py --only azure-sunlit
```

`Krea2StyleLoader` then draws the first example under its widgets, with a `1/6`
counter; **click the picture to cycle** through the rest. Resize the node to make
it bigger — it fits to width and keeps one node-width of the frame.

- Files land in `<models>/loras/krea2/previews/<style>/<n>.webp`. Point the node
  somewhere else with `KREA2_PREVIEW_DIR=/path/to/previews`.
- Served by the pack's own routes: `GET /krea2/preview/info/<style>` (count) and
  `GET /krea2/preview/<style>/<n>` (the webp) — served straight off disk, so the
  node only requests what it draws.
- Nothing enters the graph: no outputs, `serialize: false`, no effect on a render.
  With no previews installed the node says
  `no preview - run scripts/fetch_previews.py`.
- It is a **DOM widget**, not a canvas drawing: under Nodes 2.0 the node body is
  real DOM and canvas paint lands behind it. The same widget therefore also shows
  up in **app mode** (`web/krea2_preview.js` mirrors the picture into the app's
  own row if the hand-off misses), and stays click-to-cycle there.

### app mode: drop and paste files onto app inputs (`web/app_mode_drop_paste.js`)

ComfyUI's file handling is graph-level — a drop reaches a node through the canvas
(`node.onDragDrop`) and a paste through `usePaste`, which needs a canvas
selection. In app mode the app panel covers the graph, so both die and an image
input can only be changed with the *choose file to upload* button.

This extension routes window-level `drop` and `paste` in app mode to the node
owning the app row, through `node.pasteFiles(files)` — the same path the picker
and the in-graph drop use, so validation, upload, widget value and preview all
behave identically. Drop targets the row under the pointer; paste targets the
hovered row, else the only media node in the app.

- No node type in particular: any node with an upload widget works (image, video,
  audio).
- Outside app mode it does nothing — the graph's own handling is untouched.

## Weights: fetching / restoring

`scripts/fetch_styles.py` re-downloads the weights from the archive (or a mirror)
using `styles.json`, which carries each style's `src` path, byte size and
**sha256**, so a restored copy is verified before it lands:

```
python scripts/fetch_styles.py                        # -> D:\stability-matrix\Data\Models\Lora\krea2\styles
python scripts/fetch_styles.py --dest D:/some/where   # any ComfyUI loras dir
python scripts/fetch_styles.py --only neon --workers 8
```

Resumable (`.part` + HTTP Range), single-instance, verifies sha256, stops if free
space drops below `--min-free-gb`.

### Truncated uploads in the archive (45 of 988)

The archive uploaded **45 `-comfy` files without their full tensor data**: their
safetensors header declares more bytes than the file contains, e.g.
`azure-sunlit-storybook` is 323 MB while its header needs 469 MB. A sha256 check
against the archive **passes** for these — the bytes really are what upstream
published — and they only fail when loaded:

```
ValueError: Tensor 'diffusion_model.blocks.3.attn.gate.lora_B.weight'
extends past the end of the file.
```

The per-style repos under [`ilkerzgi`](https://huggingface.co/ilkerzgi) carry the
complete weights. Those 45 entries in `styles.json` therefore carry a `repo`
field naming their per-style mirror, plus the mirror's `size` and `sha256`;
`fetch_styles.py` honours it automatically (an explicit `--repo` still overrides).
`Krea2StyleLoader` catches the load error and prints the repair command for the
style you picked:

```
python scripts/fetch_styles.py --only azure-sunlit-storybook
```

Structural check for the whole catalogue (`need == file data` per header):

```python
import json, os, struct
for f in sorted(os.listdir(dest)):
    if f.endswith(".safetensors"):
        with open(os.path.join(dest, f), "rb") as fh:
            n = struct.unpack("<Q", fh.read(8))[0]
            h = json.loads(fh.read(n))
        need = max(v["data_offsets"][1] for k, v in h.items() if k != "__metadata__")
        size = os.path.getsize(os.path.join(dest, f))
        assert need == size - (8 + n), f
```

## Licence

This repo's *code* is yours to use freely. The **LoRA weights are not** part of
this repo: they come from `k2styles/krea-2-style-loras-archive` and are released
under the **Krea 2 Community License**
([license text](https://huggingface.co/krea/Krea-2-LoRA-impressionist/blob/main/LICENSE.pdf)).
`styles.json` only stores metadata (names, trigger phrases, sizes, hashes) - it
contains no model weights. Respect that licence if you re-host anything.

## Echo / Version
Original minimal nodes (`EchoNode`, `VersionNode`).
