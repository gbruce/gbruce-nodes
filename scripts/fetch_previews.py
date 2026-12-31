#!/usr/bin/env python3
"""Download the archive's per-style example renders as node previews.

Every style directory in k2styles/krea-2-style-loras-archive carries
images/ex_1.png ... ex_6.png - the example generations shown on the original
site.  Krea2StyleLoader draws them under its widgets, so this script fetches
them once and downscales each to a 512 px WebP (about 30 KB instead of 450 KB):

    <previews>/<style>/<n>.webp

Previews are resumable and idempotent: existing files are skipped, so re-running
only fills the gaps.  Point the node elsewhere with KREA2_PREVIEW_DIR.
"""
import argparse
import io
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)
ARCHIVE = "k2styles/krea-2-style-loras-archive"
BASE = f"https://huggingface.co/{ARCHIVE}/resolve/main"
UA = {"User-Agent": "gbruce-nodes/fetch-previews"}
MAX_IMG = 512
QUALITY = 80
lock = threading.Lock()
stats = {"ok": 0, "skip": 0, "fail": 0}


def log(msg):
    with lock:
        print(time.strftime("%H:%M:%S ") + msg, flush=True)


def default_root():
    env = os.environ.get("KREA2_PREVIEW_DIR")
    if env:
        return env
    candidates = [
        r"D:\stability-matrix\Data\Models\Lora\krea2\previews",
        os.path.join(PACK, "assets", "previews"),
    ]
    for c in candidates:
        if os.path.isdir(os.path.dirname(c)):
            return c
    return candidates[-1]


def load_styles():
    with open(os.path.join(PACK, "styles.json"), encoding="utf-8") as fh:
        return sorted(json.load(fh))


def convert(raw):
    from PIL import Image

    im = Image.open(io.BytesIO(raw))
    im = im.convert("RGB")
    im.thumbnail((MAX_IMG, MAX_IMG), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=QUALITY, method=4)
    return buf.getvalue(), im.size


def one_style(style, root):
    out_dir = os.path.join(root, style)
    os.makedirs(out_dir, exist_ok=True)
    got = 0
    misses = 0
    for n in range(1, 7):
        target = os.path.join(out_dir, f"{n}.webp")
        if os.path.exists(target) and os.path.getsize(target) > 1024:
            with lock:
                stats["skip"] += 1
            got += 1
            continue
        url = f"{BASE}/krea-2-{style}-lora/images/ex_{n}.png"
        raw = None
        for attempt, pause in enumerate((0, 4, 12, 30, 60)):
            if pause:
                time.sleep(pause)      # HF 429s anonymous bursts; back off and retry
            try:
                with urllib.request.urlopen(
                    urllib.request.Request(url, headers=UA), timeout=90
                ) as r:
                    raw = r.read()
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:      # some styles ship fewer examples
                    raw = b""
                    break
                if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                    continue
                with lock:
                    stats["fail"] += 1
                return style, got, f"HTTP {e.code} on ex_{n}"
            except Exception as e:      # network hiccup - leave a gap, resume later
                if attempt < 4:
                    continue
                with lock:
                    stats["fail"] += 1
                return style, got, f"{type(e).__name__} on ex_{n}"
        if raw is None:
            with lock:
                stats["fail"] += 1
            return style, got, f"gave up on ex_{n}"
        if not raw:
            # 404: some styles have gaps or start at ex_2 (misty-ink-wash has no
            # ex_1), so skip this index instead of abandoning the style.
            misses += 1
            if misses >= 3:
                break
            continue
        misses = 0
        try:
            webp, size = convert(raw)
        except Exception as e:
            with lock:
                stats["fail"] += 1
            return style, got, f"decode failed: {e}"
        # unique temp name: two overlapping runs must not fight over one .part
        tmp = f"{target}.{os.getpid()}.{threading.get_ident()}.part"
        with open(tmp, "wb") as fh:
            fh.write(webp)
        os.replace(tmp, target)
        with lock:
            stats["ok"] += 1
        got += 1
    return style, got, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="preview root (default: auto)")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--only", default=None, help="substring filter on style name")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--budget", type=float, default=0,
                    help="stop starting new work after this many minutes (resumable)")
    args = ap.parse_args()

    root = args.out or default_root()
    os.makedirs(root, exist_ok=True)
    styles = load_styles()
    if args.only:
        styles = [s for s in styles if args.only in s]

    def have(style):
        folder = os.path.join(root, style)
        return len([f for f in os.listdir(folder) if f.endswith(".webp")]) if os.path.isdir(folder) else 0

    # biggest gaps first: an interrupted run still makes visible progress
    styles.sort(key=lambda s: (-have(s), s))
    if args.limit:
        styles = styles[: args.limit]
    log(f"{len(styles)} styles -> {root}")

    t0 = time.time()
    problems = []
    ex = ThreadPoolExecutor(max_workers=args.workers)
    with ex:
        futs = {ex.submit(one_style, s, root): s for s in styles}
        for i, fut in enumerate(as_completed(futs), 1):
            style, got, err = fut.result()
            if err:
                problems.append((style, err))
            if i % 25 == 0 or i == len(styles):
                el = time.time() - t0
                log(f"[{i}/{len(styles)}] new={stats['ok']} skip={stats['skip']} "
                    f"fail={stats['fail']} {el/60:.1f} min")
            if args.budget and (time.time() - t0) / 60 > args.budget:
                log("budget reached - cancelling the rest (re-run to resume)")
                for f in futs:
                    f.cancel()
                break
    log(f"DONE new={stats['ok']} skip={stats['skip']} fail={stats['fail']} "
        f"in {(time.time()-t0)/60:.1f} min")
    if problems:
        log("problems:")
        for s, e in problems[:20]:
            log(f"   {s}: {e}")
        json.dump(problems, open(os.path.join(os.path.dirname(root), "preview_problems.json"), "w"),
                  indent=1)


if __name__ == "__main__":
    main()
