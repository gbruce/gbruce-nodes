"""Krea 2 style LoRA catalogue for the k2styles/krea-2-style-loras-archive.

Every style's trigger phrase is taken from the archive's own README frontmatter
(``instance_prompt``) and stored in ``styles.json`` next to this file, so the
nodes never have to guess or phone home.

Weights (the ``-comfy`` variants) belong in
``<comfy>/models/loras/krea2/styles/<style>.safetensors``.

Nodes
-----
Krea2StyleLoader   MODEL (+optional CLIP) -> MODEL, CLIP, trigger STRING
Krea2PromptMerge   text + trigger -> text   (single-purpose merge)
Krea2StylePrompt   text + style  -> text    (self-contained, no loader needed)
Krea2StyleLora     style -> lora_name / trigger / title   (string outputs)
Krea2StyleList     whole catalogue -> UI text
"""

import json
import os

import folder_paths

PACK_DIR = os.path.dirname(os.path.abspath(__file__))
STYLES_JSON = os.path.join(PACK_DIR, "styles.json")

# <comfy>/models/loras/krea2/styles/<stem>.safetensors
LORA_SUBDIR = ("krea2", "styles")

CATEGORY = "Krea2"


def _load_db():
    try:
        with open(STYLES_JSON, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as exc:  # never take the whole node pack down
        print(f"[Krea2Styles] could not read {STYLES_JSON}: {exc}")
        return {}


DB = _load_db()
KEYS = sorted(DB)


def _entry(style):
    return DB.get(style) or {}


def style_trigger(style, override=None):
    if override and override.strip():
        return override.strip()
    return _entry(style).get("trigger", "")


def _norm(path):
    return path.replace("\\", "/")


def resolve_lora_name(style):
    """Return the exact string ComfyUI's own lora widgets use for this style."""
    entry = _entry(style)
    if not entry:
        raise ValueError(f"[Krea2Styles] unknown style {style!r}")
    want = entry["file"]
    try:
        files = folder_paths.get_filename_list("loras")
    except Exception:
        files = []

    hits = [f for f in files if _norm(f).split("/")[-1] == want]
    if hits:
        # prefer the krea2/styles copy, then the shortest path
        hits.sort(key=lambda c: (0 if "/".join(LORA_SUBDIR) + "/" in _norm(c) else 1, len(c)))
        return hits[0]

    try:
        roots = folder_paths.get_folder_paths("loras")
    except Exception:
        roots = []
    expected = "\n  ".join(os.path.join(r, *LORA_SUBDIR, want) for r in roots) or os.path.join(
        "<models>", "loras", *LORA_SUBDIR, want
    )
    raise ValueError(
        f"[Krea2Styles] '{want}' is not in ComfyUI's lora list yet.\n"
        f"Expected at: {expected}\n"
        "If the archive download is still running, wait for it to finish, then press "
        "R (refresh) in the ComfyUI menu so the lora list is rescanned."
    )


# ---------------------------------------------------------------- lora caching
_CACHE = {}
_CACHE_MAX = 4


def load_lora_file(lora_name):
    """Read a LoRA once per (path, mtime) - these are ~230 MB each."""
    import comfy.utils

    path = folder_paths.get_full_path("loras", lora_name)
    if not path or not os.path.isfile(path):
        raise ValueError(f"[Krea2Styles] file not found for {lora_name!r}: {path}")
    stamp = (path, os.path.getmtime(path), os.path.getsize(path))
    hit = _CACHE.get(path)
    if hit and hit[0] == stamp:
        return hit[1], hit[2]
    try:
        lora, meta = comfy.utils.load_torch_file(path, safe_load=True, return_metadata=True)
    except ValueError as exc:
        mb = os.path.getsize(path) / 1e6
        raise ValueError(
            f"[Krea2Styles] {os.path.basename(path)} ({mb:.0f} MB) will not load: {exc}\n"
            "The file is truncated or incomplete - up to 45 styles in the upstream archive were "
            "uploaded without their full tensor data, so a matching sha256 does not imply a usable "
            "LoRA. Repair it from the per-style mirror recorded in styles.json:\n"
            "    python scripts/fetch_styles.py --only "
            f"{os.path.splitext(os.path.basename(path))[0]}"
        ) from None
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[path] = (stamp, lora, meta)
    print(f"[Krea2Styles] loaded {os.path.basename(path)} ({len(lora)} tensors)")
    return lora, meta


# ---------------------------------------------------------------------- nodes
class Krea2StyleLoader:
    """Apply a Krea 2 style LoRA and hand back its trigger phrase."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": ("MODEL",),
                "style": (KEYS, {"default": KEYS[0] if KEYS else ""}),
                "strength_model": ("FLOAT", {"default": 1.1, "min": -100.0, "max": 100.0,
                                             "step": 0.01}),
            },
            "optional": {
                # Passthrough only: every style in this archive is
                # diffusion_model-only (528 tensors, zero text-encoder ones), so
                # there is nothing a clip strength could scale.  The clip is
                # accepted so the node can sit inline in a chain, and handed back
                # untouched - it is deliberately NOT a strength knob.
                "clip": ("CLIP",),
            },
        }

    RETURN_TYPES = ("MODEL", "CLIP", "STRING")
    RETURN_NAMES = ("model", "clip", "trigger")
    OUTPUT_TOOLTIPS = (
        "Model with the style LoRA applied.",
        "CLIP passthrough (only when a CLIP was supplied).",
        "The style's trigger phrase - feed into a prompt.",
    )
    FUNCTION = "load"
    CATEGORY = CATEGORY
    DESCRIPTION = ("Krea 2 style LoRA from the k2styles archive. Pick a style, get MODEL + "
                   "trigger phrase. Weights: models/loras/krea2/styles/.")

    def load(self, model, style, strength_model=1.1, clip=None):
        import comfy.sd

        lora_name = resolve_lora_name(style)
        lora, meta = load_lora_file(lora_name)
        # 0.0 on the clip side always: these LoRAs carry no text-encoder tensors,
        # so a second strength only invited people to tune a knob that does nothing.
        model_lora, clip_lora = comfy.sd.load_lora_for_models(
            model, clip, lora, strength_model, 0.0, lora_metadata=meta,
        )
        return (model_lora, clip_lora, style_trigger(style))


class Krea2PromptMerge:
    """Insert a trigger phrase into a prompt - feed `trigger` from the loader."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {"multiline": True, "default": ""}),
                "trigger": ("STRING", {"forceInput": True}),
                "position": (["append", "prepend"], {"default": "append"}),
            },
            "optional": {
                "skip_if_present": ("BOOLEAN", {"default": True}),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("text",)
    FUNCTION = "merge"
    CATEGORY = CATEGORY
    DESCRIPTION = "Adds the linked trigger phrase to a prompt exactly once."

    def merge(self, text, trigger, position="append", skip_if_present=True):
        return (_merge(text, trigger, position, skip_if_present),)


class Krea2StylePrompt:
    """Self-contained prompt helper: pick a style, get the merged prompt."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {"multiline": True, "default": ""}),
                "style": (KEYS, {"default": KEYS[0] if KEYS else ""}),
                "position": (["append", "prepend"], {"default": "append"}),
            },
            "optional": {
                "trigger_override": ("STRING", {"multiline": False, "default": ""}),
                "skip_if_present": ("BOOLEAN", {"default": True}),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("text",)
    FUNCTION = "run"
    CATEGORY = CATEGORY
    DESCRIPTION = "Adds the chosen Krea 2 style trigger to a prompt (once)."

    def run(self, text, style, position="append", trigger_override="", skip_if_present=True):
        return (_merge(text, style_trigger(style, trigger_override), position, skip_if_present),)


class Krea2StyleLora:
    """String view of a style: lora filename + trigger + readable title."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "style": (KEYS, {"default": KEYS[0] if KEYS else ""}),
            },
            "optional": {
                "trigger_override": ("STRING", {"multiline": False, "default": ""}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING")
    RETURN_NAMES = ("lora_name", "trigger", "title")
    OUTPUT_TOOLTIPS = (
        "Exact lora filename, e.g. 'krea2\\\\styles\\\\acid-horror-manga.safetensors'.",
        "The phrase to add to your prompt.",
        "Human readable style name.",
    )
    FUNCTION = "run"
    CATEGORY = CATEGORY
    DESCRIPTION = ("Krea 2 style as strings. For applying the LoRA use Krea2StyleLoader - "
                   "ComfyUI does not accept a STRING link into a combo widget.")

    def run(self, style, trigger_override=""):
        return (resolve_lora_name(style), style_trigger(style, trigger_override),
                _entry(style).get("title", style))


class Krea2StyleList:
    """Dump the catalogue (style -> trigger) as UI text."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"include_triggers": ("BOOLEAN", {"default": True})}}

    RETURN_TYPES = ("STRING", "INT")
    RETURN_NAMES = ("listing", "count")
    FUNCTION = "run"
    CATEGORY = CATEGORY
    OUTPUT_NODE = True

    def run(self, include_triggers=True):
        if include_triggers:
            lines = [f"{k}  ->  {DB[k].get('trigger', '')}" for k in KEYS]
        else:
            lines = list(KEYS)
        listing = "\n".join(lines)
        print(f"[Krea2Styles] {len(KEYS)} styles in catalogue")
        return {"ui": {"text": [listing]}, "result": (listing, len(KEYS))}


def _merge(text, trigger, position="append", skip_if_present=True):
    prompt = (text or "").strip()
    trigger = (trigger or "").strip()
    if not trigger:
        return prompt
    if skip_if_present and trigger.lower() in prompt.lower():
        return prompt
    if not prompt:
        return trigger
    if position == "prepend":
        return f"{trigger}, {prompt}"
    if prompt[-1] in ".!?;:,":
        return f"{prompt} {trigger}"
    return f"{prompt}, {trigger}"


# ------------------------------------------------------------------- previews
# Each style ships six example renders on the original site (images/ex_1..6.png).
# scripts/fetch_previews.py downloads them once as 512 px WebP, and the node's
# frontend extension draws them under the widgets.  Two routes feed it.
PREVIEW_MAX = 6


def preview_root():
    """Preview directory: env override, else beside the style weights."""
    env = os.environ.get("KREA2_PREVIEW_DIR")
    if env:
        return env
    try:
        import folder_paths  # only importable inside ComfyUI
        path = folder_paths.get_full_path("loras", resolve_lora_name(KEYS[0]))
        if path:
            # .../loras/krea2/styles/<style>.safetensors -> .../loras/krea2/previews
            return os.path.join(os.path.dirname(os.path.dirname(path)), "previews")
    except Exception:
        pass
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "previews")


def preview_files(style):
    """Existing example renders for a style, index-ordered (1.webp, 2.webp, ...)."""
    folder = os.path.join(preview_root(), style)
    if not os.path.isdir(folder):
        return []
    found = []
    for n in range(1, PREVIEW_MAX + 1):
        candidate = os.path.join(folder, f"{n}.webp")
        if os.path.isfile(candidate):
            found.append(candidate)
    return found


def register_preview_routes():
    try:
        from aiohttp import web
        from server import PromptServer
    except Exception:
        return  # imported outside ComfyUI (tests / tooling) - nothing to hook

    routes = PromptServer.instance.routes

    @routes.get("/krea2/preview/info/{style}")
    async def _krea2_preview_info(request):
        style = request.match_info["style"]
        return web.json_response({"count": len(preview_files(style))})

    @routes.get("/krea2/preview/{style}/{n}")
    async def _krea2_preview_image(request):
        files = preview_files(request.match_info["style"])
        try:
            n = int(request.match_info["n"])
        except ValueError:
            raise web.HTTPNotFound()
        if not 1 <= n <= len(files):
            raise web.HTTPNotFound()
        # explicit type: Windows' mimetypes registry often does not know .webp
        return web.FileResponse(files[n - 1], headers={
            "Cache-Control": "public, max-age=86400",
            "Content-Type": "image/webp",
        })

    print(f"[Krea2Styles] preview routes live, root: {preview_root()}")


register_preview_routes()


NODE_CLASS_MAPPINGS = {
    "Krea2StyleLoader": Krea2StyleLoader,
    "Krea2PromptMerge": Krea2PromptMerge,
    "Krea2StylePrompt": Krea2StylePrompt,
    "Krea2StyleLora": Krea2StyleLora,
    "Krea2StyleList": Krea2StyleList,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "Krea2StyleLoader": "Krea2 Style LoRA (load + trigger)",
    "Krea2PromptMerge": "Krea2 Prompt + Trigger",
    "Krea2StylePrompt": "Krea2 Style Prompt",
    "Krea2StyleLora": "Krea2 Style Strings",
    "Krea2StyleList": "Krea2 Style List",
}
