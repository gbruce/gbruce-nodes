#!/usr/bin/env python3
"""Re-fetch the Krea 2 style LoRA weights described by styles.json.

Resumable, hash-verified, single-instance. Reads the catalogue next to this
package (styles.json) so the trigger phrases and the sha256 of every weight
travel with the repo even if the upstream archive goes away.

    python scripts/fetch_styles.py                       # default dest below
    python scripts/fetch_styles.py --dest D:/models/loras/krea2/styles
    python scripts/fetch_styles.py --from-mirror https://hf.co/<you>/<mirror>

Layout written: <dest>/<style>.safetensors  (the -comfy variants)
"""
import argparse
import hashlib
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOGUE = os.path.join(os.path.dirname(HERE), "styles.json")

DEFAULT_DEST = os.path.join("D:/stability-matrix/Data/Models/Lora/krea2/styles")
DEFAULT_REPO = "k2styles/krea-2-style-loras-archive"
CHUNK = 4 << 20
UA = {"User-Agent": "gbruce-nodes-krea2-fetch/1.0"}

lock = threading.Lock()
stats = {"ok": 0, "skip": 0, "fail": 0, "bytes": 0, "failures": []}


def log(msg):
    with lock:
        print(time.strftime("%H:%M:%S ") + msg, flush=True)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(8 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url, tmp, want_size):
    have = os.path.getsize(tmp) if os.path.exists(tmp) else 0
    if have > want_size:
        os.remove(tmp)
        have = 0
    req = urllib.request.Request(url, headers=dict(UA))
    if have:
        req.add_header("Range", f"bytes={have}-")
    with urllib.request.urlopen(req, timeout=180) as r:
        if have and r.status != 206:
            have = 0
        with open(tmp, "ab" if have else "wb") as fh:
            while True:
                chunk = r.read(CHUNK)
                if not chunk:
                    break
                fh.write(chunk)
    got = os.path.getsize(tmp)
    if got != want_size:
        raise IOError(f"size {got} != {want_size}")


def get_one(args_and_item):
    dest, repo, (stem, meta) = args_and_item
    target = os.path.join(dest, meta["file"])
    tmp = target + ".part"
    want_size, want_sha = meta["size"], meta["sha256"]
    src = meta.get("src") or f"{stem}/{stem}-comfy.safetensors"
    # A few styles ship truncated in the archive; their entries name the
    # per-style mirror that carries the complete weights.  An explicit --repo
    # still wins, so a full mirror of your own is honoured everywhere.
    entry_repo = meta.get("repo")
    if repo == DEFAULT_REPO and entry_repo:
        repo = entry_repo
    url = f"https://huggingface.co/{repo}/resolve/main/{src}"

    if os.path.exists(target) and os.path.getsize(target) == want_size:
        if sha256_of(target) == want_sha:
            return ("skip", 0, meta["file"])
        os.replace(target, tmp)

    if os.path.exists(tmp) and os.path.getsize(tmp) == want_size:
        if sha256_of(tmp) == want_sha:
            os.replace(tmp, target)
            return ("ok", want_size, meta["file"])
        os.remove(tmp)

    last = None
    for attempt in range(6):
        try:
            download(url, tmp, want_size)
            if sha256_of(tmp) != want_sha:
                raise IOError("sha256 mismatch")
            os.replace(tmp, target)
            return ("ok", want_size, meta["file"])
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 416:
                if os.path.exists(tmp):
                    if os.path.getsize(tmp) == want_size and sha256_of(tmp) == want_sha:
                        os.replace(tmp, target)
                        return ("ok", want_size, meta["file"])
                    os.remove(tmp)
                continue
            time.sleep(min(3 * (attempt + 1), 25))
        except Exception as e:
            last = e
            time.sleep(min(3 * (attempt + 1), 25))
    return ("fail", 0, f"{meta['file']}: {last}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=DEFAULT_DEST)
    ap.add_argument("--repo", default=DEFAULT_REPO, help="HF repo (or mirror) holding the weights")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--min-free-gb", type=float, default=20.0)
    ap.add_argument("--only", default=None, help="substring filter on style names")
    args = ap.parse_args()

    dest = os.path.abspath(args.dest)
    os.makedirs(dest, exist_ok=True)
    db = json.load(open(CATALOGUE, encoding="utf-8"))
    items = sorted(db.items())
    if args.only:
        items = [it for it in items if args.only.lower() in it[0].lower()]
    total = sum(m["size"] for _, m in items)
    have = sum(1 for _, m in items if os.path.exists(os.path.join(dest, m["file"])))
    log(f"{len(items)} styles, {total/1e9:.1f} GB total, {have} already present -> {dest}")
    if not all(m.get("sha256") for _, m in items):
        log("WARNING: some catalogue entries lack sha256 - they will not be verified")

    started = time.time()
    try:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = [ex.submit(get_one, (dest, args.repo, it)) for it in items]
            for n, fut in enumerate(as_completed(futs), 1):
                status, nbytes, name = fut.result()
                with lock:
                    if status == "ok":
                        stats["ok"] += 1
                        stats["bytes"] += nbytes
                    elif status == "skip":
                        stats["skip"] += 1
                    else:
                        stats["fail"] += 1
                        stats["failures"].append(name)
                if n % 10 == 0 or status == "fail":
                    rate = stats["bytes"] / 1e6 / max(time.time() - started, 1)
                    log(f"[{n}/{len(items)}] ok={stats['ok']} skip={stats['skip']} "
                        f"fail={stats['fail']} {stats['bytes']/1e9:.1f}GB {rate:.1f}MB/s")
                if n % 50 == 0:
                    import shutil
                    free = shutil.disk_usage(dest).free / 1e9
                    if free < args.min_free_gb:
                        log(f"STOP: only {free:.1f} GB free")
                        for f in futs:
                            f.cancel()
                        break
    finally:
        log(f"DONE ok={stats['ok']} skip={stats['skip']} fail={stats['fail']} "
            f"in {(time.time()-started)/60:.1f} min")
        for name in stats["failures"][:20]:
            log("  failed: " + name)
        return 1 if stats["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
