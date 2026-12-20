"""Multi-threaded resumable HTTP Range downloader for ComfyUI models & LoRAs.

Supports switching between mirrors (e.g., hf-mirror.com) and official
huggingface.co via --hf-endpoint or config.json.

Usage:
    python download_models.py                                 # download all items
    python download_models.py --small                         # only LoRAs, LLLite, and upscalers
    python download_models.py --large                         # only large Krea-2 base & text encoder
    python download_models.py --hf-endpoint https://huggingface.co
    python download_models.py --list                          # list all targets and status
"""
from __future__ import annotations

import argparse
import concurrent.futures
import os
import threading
import time
import urllib.request
from pathlib import Path

import config as cfg_mod

MODELS_ROOT = cfg_mod.get_models_dir()
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

# (group, repo_id, repo_file_path, relative_path_under_MODELS_ROOT, connections)
TARGETS: list[tuple[str, str, str, str, int]] = [
    # --- Anima Inpainting LLLite (ComfyUI-Anima-LLLite scans models/controlnet) ---
    (
        "small",
        "Comfy-Org/Anima-LLLite",
        "model_patches/anima-lllite-inpainting-v2.safetensors",
        r"controlnet\Anima-LLLite\anima-lllite-inpainting-v2.safetensors",
        4,
    ),
    # --- Anima Anime Style LoRAs ---
    (
        "small",
        "circlestone-labs/Anima-Official-LoRAs",
        "anima-highres-aesthetic-boost.safetensors",
        r"loras\anima\anima-highres-aesthetic-boost.safetensors",
        6,
    ),
    (
        "small",
        "Atonelia/Atonelia-Anima-LoRA",
        "Atonelia_Anima_v1.safetensors",
        r"loras\anima\Atonelia_Anima_v1.safetensors",
        6,
    ),
    (
        "small",
        "Articom123/Anima-Loras",
        "Suzushiro%20Mizuki%20(Prev%203)/SuzushiroMizuki-Anima3.safetensors",
        r"loras\anima\SuzushiroMizuki-Anima3.safetensors",
        6,
    ),
    (
        "small",
        "Articom123/Anima-Loras",
        "Outo%20Eguchi/OutoEguchi-Anima.safetensors",
        r"loras\anima\OutoEguchi-Anima.safetensors",
        6,
    ),
    # --- Krea-2 GPT-Image-2 & Anime Style LoRAs ---
    (
        "small",
        "RunningHubAI/rh-krea2-gpt-image-2-for-krea2-lora",
        "Ps_gpt2-style_v2-exp-krea2_epoch10.safetensors",
        r"loras\krea2\Ps_gpt2-style_v2-exp-krea2_epoch10.safetensors",
        8,
    ),
    (
        "small",
        "ilkerzgi/krea-2-amber-dusk-anime-lora",
        "amber-dusk-anime-comfy.safetensors",
        r"loras\krea2\amber-dusk-anime-comfy.safetensors",
        8,
    ),
    (
        "small",
        "Comfy-Org/Krea-2",
        "loras/krea2_retroanime.safetensors",
        r"loras\krea2\krea2_retroanime.safetensors",
        8,
    ),
    # --- MOSS-Image Anime Style LoRA ---
    (
        "small",
        "axiomofmind/Moss-image-anime-lora",
        "MOSS-Image-Anime-LoRA-ComfyUI.safetensors",
        r"loras\moss\MOSS-Image-Anime-LoRA-ComfyUI.safetensors",
        8,
    ),
    # --- Upscale models ---
    (
        "small",
        "ximso/RealESRGAN_x4plus_anime_6B",
        "RealESRGAN_x4plus_anime_6B.pth",
        r"upscale_models\RealESRGAN_x4plus_anime_6B.pth",
        4,
    ),
    (
        "small",
        "lokCX/4x-Ultrasharp",
        "4x-UltraSharp.pth",
        r"upscale_models\4x-UltraSharp.pth",
        4,
    ),
    # --- Large Krea-2 Turbo base & text encoder (NVFP4 fits 12GB VRAM) ---
    (
        "large",
        "Comfy-Org/Krea-2",
        "diffusion_models/krea2_turbo_nvfp4.safetensors",
        r"diffusion_models\krea2_turbo_nvfp4.safetensors",
        12,
    ),
    (
        "large",
        "Comfy-Org/Krea-2",
        "text_encoders/qwen3vl_4b_fp8_scaled.safetensors",
        r"text_encoders\qwen3vl_4b_fp8_scaled.safetensors",
        12,
    ),
]


def build_url(endpoint: str, repo: str, path: str) -> str:
    return f"{endpoint.rstrip('/')}/{repo}/resolve/main/{path.lstrip('/')}"


def format_bytes(n: int | float) -> str:
    if n >= 1 << 30:
        return f"{n / (1 << 30):.2f} GiB"
    if n >= 1 << 20:
        return f"{n / (1 << 20):.1f} MiB"
    return f"{n / 1024:.0f} KiB"


def probe_url(url: str) -> tuple[int, bool]:
    """Return (content_length, supports_range)."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            cr = resp.headers.get("Content-Range", "")
            if "/" in cr:
                total = int(cr.rsplit("/", 1)[1])
                return total, True
            cl = int(resp.headers.get("Content-Length", "0") or "0")
            ar = resp.headers.get("Accept-Ranges", "").lower() == "bytes"
            return cl, ar
    except Exception:
        pass
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as resp:
        cl = int(resp.headers.get("Content-Length", "0") or "0")
        ar = resp.headers.get("Accept-Ranges", "").lower() == "bytes"
        return cl, ar


def download_single_stream(url: str, dest: Path, expected_size: int) -> None:
    part = dest.with_suffix(dest.suffix + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(5):
        try:
            start = part.stat().st_size if part.exists() else 0
            headers = {"User-Agent": USER_AGENT}
            mode = "wb"
            if start > 0 and expected_size and start < expected_size:
                headers["Range"] = f"bytes={start}-"
                mode = "ab"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=90) as resp, open(part, mode) as f:
                while True:
                    buf = resp.read(1024 * 1024)
                    if not buf:
                        break
                    f.write(buf)
            if not expected_size or part.stat().st_size == expected_size:
                os.replace(part, dest)
                return
        except Exception as e:
            print(f"  [retry {attempt+1}/5] {dest.name}: {e}", flush=True)
            time.sleep(2 + attempt * 2)
    raise RuntimeError(f"Failed single-stream download: {dest.name}")


def _fetch_range(
    url: str,
    idx: int,
    start: int,
    end: int,
    part_path: Path,
    progress: list[int],
    lock: threading.Lock,
    stop: threading.Event,
    label: str,
) -> None:
    expected = end - start + 1
    for attempt in range(8):
        if stop.is_set():
            return
        try:
            with lock:
                progress[idx] = 0
            req = urllib.request.Request(
                url,
                headers={"User-Agent": USER_AGENT, "Range": f"bytes={start}-{end}"},
            )
            with urllib.request.urlopen(req, timeout=90) as resp, open(part_path, "r+b") as f:
                f.seek(start)
                got = 0
                while got < expected and not stop.is_set():
                    chunk = resp.read(min(1024 * 1024, expected - got))
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    with lock:
                        progress[idx] = got
            if got == expected:
                return
            raise IOError(f"Short read {got}/{expected}")
        except Exception as e:
            if attempt == 7:
                print(f"  [FAIL] {label} range {start}-{end}: {e}", flush=True)
                stop.set()
                return
            time.sleep(min(15, 2 + attempt * 2))


def download_file(url: str, rel_path: str, models_root: Path, conns: int = 8) -> bool:
    dest = models_root / rel_path.replace("\\", os.sep)
    dest.parent.mkdir(parents=True, exist_ok=True)
    name = dest.name

    try:
        total, supports_range = probe_url(url)
    except Exception as e:
        print(f"[ERR] Cannot probe {name}: {e}", flush=True)
        return False

    if dest.exists() and total > 0 and dest.stat().st_size == total:
        print(f"[SKIP] {rel_path} ({format_bytes(total)})", flush=True)
        return True

    if total <= 0 or not supports_range or conns <= 1:
        print(f"[GET-1] {rel_path} ({format_bytes(total) if total else 'unknown'})", flush=True)
        t0 = time.time()
        try:
            download_single_stream(url, dest, total)
            print(f"[OK] {rel_path} in {time.time()-t0:.1f}s", flush=True)
            return True
        except Exception as e:
            print(f"[ERR] {rel_path}: {e}", flush=True)
            return False

    part = dest.with_suffix(dest.suffix + ".part")
    with open(part, "wb") as f:
        f.truncate(total)

    chunk_size = max(4 * 1024 * 1024, (total + conns - 1) // conns)
    ranges: list[tuple[int, int]] = []
    pos = 0
    while pos < total:
        end = min(total - 1, pos + chunk_size - 1)
        ranges.append((pos, end))
        pos = end + 1

    print(f"[GET-{len(ranges)}] {rel_path} ({format_bytes(total)})", flush=True)
    progress = [0] * len(ranges)
    lock = threading.Lock()
    stop = threading.Event()
    t0 = time.time()

    threads = [
        threading.Thread(
            target=_fetch_range,
            args=(url, i, s, e, part, progress, lock, stop, name),
            daemon=True,
        )
        for i, (s, e) in enumerate(ranges)
    ]
    for t in threads:
        t.start()

    last_print = 0.0
    while any(t.is_alive() for t in threads):
        time.sleep(0.5)
        now = time.time()
        interval = 5.0 if total > 1000 * 1024 * 1024 else 3.0
        if now - last_print >= interval:
            with lock:
                done = sum(progress)
            spd = done / max(0.1, now - t0) / (1 << 20)
            pct = min(100.0, done * 100.0 / total)
            print(
                f"  {name}: {pct:5.1f}%  {format_bytes(done)} / {format_bytes(total)}  ({spd:5.2f} MiB/s)",
                flush=True,
            )
            last_print = now

    for t in threads:
        t.join()

    if stop.is_set():
        print(f"[FAIL] {rel_path}", flush=True)
        return False

    actual = part.stat().st_size
    if actual != total:
        print(f"[FAIL] {rel_path}: size mismatch {actual} != {total}", flush=True)
        return False

    os.replace(part, dest)
    elapsed = time.time() - t0
    avg = total / max(0.1, elapsed) / (1 << 20)
    print(f"[OK] {rel_path} ({format_bytes(total)} in {elapsed:.1f}s, avg {avg:.2f} MiB/s)", flush=True)
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--small", action="store_true", help="Only LoRAs, LLLite, upscalers")
    parser.add_argument("--large", action="store_true", help="Only large base models")
    parser.add_argument("--list", action="store_true", help="List targets")
    parser.add_argument("--workers", type=int, default=3, help="Concurrent files for small group")
    parser.add_argument("--models-dir", default=str(MODELS_ROOT), help="Override ComfyUI models directory")
    parser.add_argument(
        "--hf-endpoint",
        default=cfg_mod.get_hf_endpoint(),
        help="Hugging Face endpoint (e.g. https://hf-mirror.com or https://huggingface.co)",
    )
    args = parser.parse_args()

    models_root = Path(args.models_dir)
    endpoint = args.hf_endpoint.rstrip("/")

    if args.list:
        print(f"Models dir : {models_root}")
        print(f"HF endpoint: {endpoint}\n")
        for grp, _repo, _path, rel, _conns in TARGETS:
            dest = models_root / rel.replace("\\", os.sep)
            status = f"OK ({format_bytes(dest.stat().st_size)})" if dest.exists() else "MISSING"
            print(f"[{grp:5s}] {status:16s} {rel}")
        return 0

    selected = TARGETS
    if args.small and not args.large:
        selected = [t for t in TARGETS if t[0] == "small"]
    elif args.large and not args.small:
        selected = [t for t in TARGETS if t[0] == "large"]

    small_items = [t for t in selected if t[0] == "small"]
    large_items = [t for t in selected if t[0] == "large"]
    failed: list[str] = []

    print(f"Models dir : {models_root}", flush=True)
    print(f"HF endpoint: {endpoint}", flush=True)

    if small_items:
        print(f"=== Downloading {len(small_items)} small files (workers={args.workers}) ===", flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {
                pool.submit(download_file, build_url(endpoint, repo, path), rel, models_root, c): rel
                for _, repo, path, rel, c in small_items
            }
            for fut in concurrent.futures.as_completed(futs):
                rel = futs[fut]
                if not fut.result():
                    failed.append(rel)

    if large_items:
        print(f"=== Downloading {len(large_items)} large files ===", flush=True)
        for _, repo, path, rel, c in large_items:
            if not download_file(build_url(endpoint, repo, path), rel, models_root, c):
                failed.append(rel)

    if failed:
        print("\n=== FAILED ===", flush=True)
        for r in failed:
            print("  -", r, flush=True)
        return 1

    print("\n=== ALL DOWNLOADS COMPLETE ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
