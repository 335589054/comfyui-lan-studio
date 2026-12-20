"""ComfyUI LAN Web Frontend Server.

Serves the responsive frontend UI, exposes REST APIs for txt2img / inpaint /
upscale / folder management / history, and relays live WebSocket progress
from the local ComfyUI instance (127.0.0.1:8188).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import os
import re
import socket
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

import aiohttp
from aiohttp import web
from PIL import Image, ImageFilter, ImageOps

import config as cfg_mod
import workflows as wf_mod

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
OUTPUT_DIR = BASE_DIR / "output"
META_FILE = OUTPUT_DIR / ".meta.json"
DEFAULT_SHARED_MODELS = cfg_mod.get_models_dir()

ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
RESERVED_WIN_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
INVALID_FOLDER_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_folder(name: str | None) -> str:
    """Validate and normalize a single-level folder name under OUTPUT_DIR."""
    s = (name or "default").strip().strip(".")
    s = INVALID_FOLDER_CHARS.sub("", s).strip()
    if not s or s in (".", ".."):
        return "default"
    if s.upper() in RESERVED_WIN_NAMES:
        s = f"_{s}"
    return s[:64]


def is_safe_filename(name: str) -> bool:
    if not name or "/" in name or "\\" in name or ".." in name:
        return False
    return Path(name).suffix.lower() in ALLOWED_EXTS


def get_lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        primary = s.getsockname()[0]
        s.close()
        if primary and not primary.startswith("127."):
            ips.append(primary)
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips or ["127.0.0.1"]


class AppState:
    def __init__(self, comfy_url: str, shared_models: Path) -> None:
        self.comfy_url = comfy_url.rstrip("/")
        self.comfy_ws_url = self.comfy_url.replace("https://", "wss://").replace("http://", "ws://")
        self.shared_models = shared_models
        self.session: aiohttp.ClientSession | None = None
        self.object_info_cache: dict[str, Any] = {}
        self.object_info_ts: float = 0.0
        self.pending_meta: dict[str, dict[str, Any]] = {}
        self.meta_lock = asyncio.Lock()

    async def start(self) -> None:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "default").mkdir(parents=True, exist_ok=True)
        timeout = aiohttp.ClientTimeout(total=120)
        self.session = aiohttp.ClientSession(timeout=timeout)

    async def close(self) -> None:
        if self.session:
            await self.session.close()
            self.session = None

    def load_meta(self) -> dict[str, dict[str, Any]]:
        if META_FILE.exists():
            try:
                return json.loads(META_FILE.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    async def save_meta_entry(self, key: str, data: dict[str, Any]) -> None:
        async with self.meta_lock:
            meta = self.load_meta()
            meta[key] = {**data, "saved_at": time.time()}
            # Keep meta file tidy (last 2000 entries)
            if len(meta) > 2000:
                keys = sorted(meta.keys(), key=lambda k: meta[k].get("saved_at", 0))
                for k in keys[:-2000]:
                    meta.pop(k, None)
            tmp = META_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, META_FILE)

    async def delete_meta_entry(self, key: str) -> None:
        async with self.meta_lock:
            meta = self.load_meta()
            if key in meta:
                meta.pop(key, None)
                tmp = META_FILE.with_suffix(".tmp")
                tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp, META_FILE)

    async def get_comfy_info(self, force: bool = False) -> dict[str, Any]:
        now = time.time()
        if not force and self.object_info_cache and (now - self.object_info_ts) < 20.0:
            return self.object_info_cache
        assert self.session is not None
        try:
            async def _fetch(node: str) -> tuple[str, dict[str, Any] | None]:
                try:
                    async with self.session.get(
                        f"{self.comfy_url}/object_info/{node}",
                        timeout=aiohttp.ClientTimeout(total=8),
                    ) as r:
                        if r.status == 200:
                            d = await r.json()
                            if node in d:
                                return node, d[node]
                except Exception:
                    pass
                return node, None

            results = await asyncio.gather(
                _fetch("UNETLoader"),
                _fetch("CheckpointLoaderSimple"),
                _fetch("LoraLoaderModelOnly"),
                _fetch("UpscaleModelLoader"),
                _fetch("AnimaLLLiteApply_sdscripts"),
            )
            info: dict[str, Any] = {}
            for node, val in results:
                if val:
                    info[node] = val
            if info:
                self.object_info_cache = info
                self.object_info_ts = now
            return info
        except Exception:
            return self.object_info_cache

    def _extract_combo(self, info: dict[str, Any], node: str, field: str) -> list[str]:
        try:
            raw = info[node]["input"]["required"][field][0]
            if isinstance(raw, list):
                return [str(x) for x in raw]
        except Exception:
            pass
        return []

    def _scan_dir_files(self, subdir: str, exts: tuple[str, ...]) -> list[str]:
        root = self.shared_models / subdir
        if not root.exists():
            return []
        out: list[str] = []
        for p in sorted(root.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts:
                out.append(str(p.relative_to(root)))
        return out

    async def get_available_models(self) -> dict[str, Any]:
        info = await self.get_comfy_info()
        unets = self._extract_combo(info, "UNETLoader", "unet_name") or self._scan_dir_files(
            "diffusion_models", (".safetensors", ".ckpt", ".pt")
        )
        ckpts = self._extract_combo(info, "CheckpointLoaderSimple", "ckpt_name") or self._scan_dir_files(
            "checkpoints", (".safetensors", ".ckpt")
        )
        loras_raw = self._extract_combo(info, "LoraLoaderModelOnly", "lora_name") or self._scan_dir_files(
            "loras", (".safetensors", ".pt")
        )
        upscalers = self._extract_combo(info, "UpscaleModelLoader", "model_name") or self._scan_dir_files(
            "upscale_models", (".pth", ".pt", ".safetensors")
        )
        lllite_node = "AnimaLLLiteApply_sdscripts" in info
        lllite_list = self._extract_combo(info, "AnimaLLLiteApply_sdscripts", "lllite_name") if lllite_node else []
        lllite_inpaint = ""
        for item in lllite_list:
            if "inpaint" in item.lower():
                lllite_inpaint = item
                break
        if not lllite_inpaint and lllite_list:
            lllite_inpaint = lllite_list[0]

        models: list[dict[str, Any]] = []
        for name in unets:
            # Hide video-only wan2.2 diffusion model from image dropdown
            if name.lower().startswith("wan2.") or name.lower().startswith("wan_"):
                continue
            prof = wf_mod.infer_model_profile(name, is_checkpoint=False)
            models.append({"name": name, "is_checkpoint": False, **prof})
        for name in ckpts:
            prof = wf_mod.infer_model_profile(name, is_checkpoint=True)
            models.append({"name": name, "is_checkpoint": True, **prof})

        # Sort so default anima-turbo appears first, then anima, krea2, moss, sdxl
        order = {"anima": 0, "krea2": 1, "moss": 2, "sdxl": 3}
        models.sort(
            key=lambda m: (
                0 if m["name"] == wf_mod.DEFAULT_MODEL else 1,
                order.get(m["family"], 9),
                m["name"].lower(),
            )
        )

        loras = [{"name": n, **wf_mod.infer_lora_meta(n)} for n in loras_raw]
        loras.sort(key=lambda l: (order.get(l["family"], 9), l["display_name"]))

        return {
            "default_model": wf_mod.DEFAULT_MODEL,
            "models": models,
            "loras": loras,
            "loras_raw": loras_raw,
            "upscale_models": upscalers,
            "default_upscale_model": (
                wf_mod.DEFAULT_UPSCALE_MODEL
                if wf_mod.DEFAULT_UPSCALE_MODEL in upscalers
                else (upscalers[0] if upscalers else "")
            ),
            "lllite_available": bool(lllite_node and lllite_inpaint),
            "lllite_inpaint": lllite_inpaint,
            "style_recipes": wf_mod.STYLE_RECIPES,
            "inpaint_presets": list(wf_mod.INPAINT_PRESETS.values()),
        }

    async def upload_bytes_to_comfy(self, data: bytes, filename: str) -> str:
        assert self.session is not None
        form = aiohttp.FormData()
        form.add_field("image", data, filename=filename, content_type="image/png")
        form.add_field("overwrite", "true")
        async with self.session.post(f"{self.comfy_url}/upload/image", data=form) as r:
            if r.status != 200:
                txt = await r.text()
                raise web.HTTPBadGateway(text=f"ComfyUI upload failed: {txt}")
            res = await r.json()
            sub = res.get("subfolder", "")
            name = res.get("name", filename)
            return f"{sub}/{name}" if sub else name

    async def submit_prompt(
        self, workflow: dict[str, Any], meta: dict[str, Any], client_id: str | None = None
    ) -> dict[str, Any]:
        assert self.session is not None
        payload: dict[str, Any] = {"prompt": workflow}
        if client_id:
            payload["client_id"] = client_id
        async with self.session.post(f"{self.comfy_url}/prompt", json=payload) as r:
            body = await r.text()
            if r.status != 200:
                raise web.HTTPBadGateway(text=f"ComfyUI rejected workflow: {body}")
            data = json.loads(body)
        prompt_id = data.get("prompt_id")
        if prompt_id:
            self.pending_meta[prompt_id] = meta
        return {"prompt_id": prompt_id, "meta": meta, "number": data.get("number")}


def decode_data_url(data_url: str) -> bytes:
    if "," in data_url and data_url.startswith("data:"):
        data_url = data_url.split(",", 1)[1]
    return base64.b64decode(data_url)


def prepare_inpaint_images(
    src_bytes: bytes,
    mask_bytes: bytes,
    grow_px: int = 12,
    feather_px: int = 16,
    max_side: int = 1536,
) -> tuple[bytes, bytes, int, int]:
    """Normalize source image & mask to identical dims (multiple of 16, <= max_side)."""
    src = ImageOps.exif_transpose(Image.open(io.BytesIO(src_bytes))).convert("RGB")
    orig_w, orig_h = src.size
    longest = max(orig_w, orig_h)
    scale = min(1.0, max_side / float(longest)) if longest > max_side else 1.0
    # Ensure minimum sensible size too
    if longest * scale < 512:
        scale = 512 / float(longest)
    new_w = max(256, int(round((orig_w * scale) / 16) * 16))
    new_h = max(256, int(round((orig_h * scale) / 16) * 16))
    if (new_w, new_h) != (orig_w, orig_h):
        src = src.resize((new_w, new_h), Image.Resampling.LANCZOS)

    mask_img = Image.open(io.BytesIO(mask_bytes))
    # Handle either alpha-drawn mask or white-on-black grayscale/RGB mask
    if mask_img.mode in ("RGBA", "LA"):
        alpha = mask_img.split()[-1]
        rgb_gray = mask_img.convert("L")
        # If alpha has transparent regions, check whether user painted RGB white on black or alpha
        ext_r = rgb_gray.getextrema()
        ext_a = alpha.getextrema()
        if ext_a[0] < 250 and ext_r[1] > 10:
            # Prefer luminance * alpha
            m = rgb_gray
        else:
            m = rgb_gray
    else:
        m = mask_img.convert("L")

    if m.size != (new_w, new_h):
        m = m.resize((new_w, new_h), Image.Resampling.NEAREST)

    # Binarize slightly to avoid stray faint pixels, then grow & Gaussian feather
    m = m.point(lambda p: 255 if p >= 64 else 0)
    if grow_px > 0:
        # MaxFilter takes odd kernel size; cap iterations for speed
        radius = min(int(grow_px), 40)
        steps = max(1, (radius + 3) // 4)
        for _ in range(steps):
            k = min(9, max(3, int(round(radius / steps) * 2 + 1)))
            if k % 2 == 0:
                k += 1
            m = m.filter(ImageFilter.MaxFilter(size=k))
    if feather_px > 0:
        m = m.filter(ImageFilter.GaussianBlur(radius=min(float(feather_px) * 0.5, 24.0)))

    mask_rgb = Image.merge("RGB", (m, m, m))

    src_buf = io.BytesIO()
    src.save(src_buf, format="PNG")
    mask_buf = io.BytesIO()
    mask_rgb.save(mask_buf, format="PNG")
    return src_buf.getvalue(), mask_buf.getvalue(), new_w, new_h


def build_image_url(folder: str, filename: str, download: bool = False) -> str:
    url = f"/api/image/{quote(folder, safe='')}/{quote(filename, safe='')}"
    return f"{url}?download=1" if download else url


def make_app(comfy_url: str, shared_models: Path) -> web.Application:
    state = AppState(comfy_url, shared_models)
    app = web.Application(client_max_size=64 * 1024 * 1024)
    app["state"] = state

    async def on_startup(_: web.Application) -> None:
        await state.start()

    async def on_cleanup(_: web.Application) -> None:
        await state.close()

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)

    # --- Static & Index ---
    async def handle_index(_: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC_DIR / "index.html")

    # --- Status ---
    async def handle_status(_: web.Request) -> web.Response:
        assert state.session is not None
        lan_ips = get_lan_ips()
        comfy_ok = False
        gpu_name = ""
        vram_free_mb = 0
        vram_total_mb = 0
        queue_running = 0
        queue_pending = 0
        try:
            async with state.session.get(
                f"{state.comfy_url}/system_stats", timeout=aiohttp.ClientTimeout(total=4)
            ) as r:
                if r.status == 200:
                    comfy_ok = True
                    stats = await r.json()
                    devs = stats.get("devices") or []
                    if devs:
                        d = devs[0]
                        gpu_name = str(d.get("name", ""))
                        vram_total_mb = round(d.get("vram_total", 0) / (1024 * 1024))
                        vram_free_mb = round(d.get("vram_free", 0) / (1024 * 1024))
        except Exception:
            pass
        if comfy_ok:
            try:
                async with state.session.get(
                    f"{state.comfy_url}/queue", timeout=aiohttp.ClientTimeout(total=3)
                ) as r:
                    if r.status == 200:
                        q = await r.json()
                        queue_running = len(q.get("queue_running") or [])
                        queue_pending = len(q.get("queue_pending") or [])
            except Exception:
                pass
        info = await state.get_comfy_info() if comfy_ok else {}
        return web.json_response(
            {
                "ok": True,
                "comfy_ok": comfy_ok,
                "comfy_url": state.comfy_url,
                "lan_ips": lan_ips,
                "gpu_name": gpu_name,
                "vram_free_mb": vram_free_mb,
                "vram_total_mb": vram_total_mb,
                "queue_running": queue_running,
                "queue_pending": queue_pending,
                "lllite_node_ok": "AnimaLLLiteApply_sdscripts" in info,
                "output_dir": str(OUTPUT_DIR),
            }
        )

    # --- Models ---
    async def handle_models(_: web.Request) -> web.Response:
        data = await state.get_available_models()
        return web.json_response(data)

    # --- Folders ---
    def list_folders() -> list[dict[str, Any]]:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "default").mkdir(parents=True, exist_ok=True)
        folders: list[dict[str, Any]] = []
        for p in sorted(OUTPUT_DIR.iterdir(), key=lambda x: (0 if x.name == "default" else 1, x.name.lower())):
            if not p.is_dir() or p.name.startswith("."):
                continue
            count = sum(1 for f in p.iterdir() if f.is_file() and f.suffix.lower() in ALLOWED_EXTS)
            folders.append({"name": p.name, "count": count})
        return folders

    async def handle_folders_get(_: web.Request) -> web.Response:
        return web.json_response({"folders": list_folders()})

    async def handle_folders_post(req: web.Request) -> web.Response:
        body = await req.json()
        raw_name = str(body.get("name", ""))
        folder = sanitize_folder(raw_name)
        target = (OUTPUT_DIR / folder).resolve()
        if not str(target).startswith(str(OUTPUT_DIR.resolve())):
            raise web.HTTPBadRequest(text="Invalid folder name")
        target.mkdir(parents=True, exist_ok=True)
        return web.json_response({"name": folder, "folders": list_folders()})

    # --- Text-to-Image ---
    async def handle_generate(req: web.Request) -> web.Response:
        body = await req.json()
        catalog = await state.get_available_models()
        model_name = str(body.get("model") or wf_mod.DEFAULT_MODEL)
        is_ckpt = any(m["name"] == model_name and m["is_checkpoint"] for m in catalog["models"])
        folder = sanitize_folder(body.get("folder"))
        (OUTPUT_DIR / folder).mkdir(parents=True, exist_ok=True)

        workflow, meta = wf_mod.build_txt2img_workflow(
            model_name=model_name,
            positive=str(body.get("prompt") or ""),
            negative=str(body.get("negative") or ""),
            use_quality_tags=bool(body.get("use_quality_tags", True)),
            loras=body.get("loras") or [],
            width=int(body.get("width", 832)),
            height=int(body.get("height", 1216)),
            steps=int(body["steps"]) if body.get("steps") not in (None, "") else None,
            cfg=float(body["cfg"]) if body.get("cfg") not in (None, "") else None,
            sampler=body.get("sampler") or None,
            scheduler=body.get("scheduler") or None,
            seed=int(body["seed"]) if body.get("seed") not in (None, "") else -1,
            batch_size=int(body.get("batch_size", 1)),
            folder=folder,
            available_loras=catalog["loras_raw"],
            is_checkpoint=is_ckpt,
        )
        res = await state.submit_prompt(workflow, meta, client_id=body.get("client_id"))
        return web.json_response(res)

    # --- Inpaint ---
    async def handle_inpaint(req: web.Request) -> web.Response:
        body = await req.json()
        catalog = await state.get_available_models()
        model_name = str(body.get("model") or wf_mod.DEFAULT_MODEL)
        is_ckpt = any(m["name"] == model_name and m["is_checkpoint"] for m in catalog["models"])
        preset_id = str(body.get("preset") or "clothing")
        preset = wf_mod.INPAINT_PRESETS.get(preset_id, wf_mod.INPAINT_PRESETS["custom"])
        folder = sanitize_folder(body.get("folder"))
        (OUTPUT_DIR / folder).mkdir(parents=True, exist_ok=True)

        # Load source image bytes
        if body.get("source_folder") and body.get("source_filename"):
            sf = sanitize_folder(body["source_folder"])
            sn = str(body["source_filename"])
            if not is_safe_filename(sn):
                raise web.HTTPBadRequest(text="Invalid source filename")
            src_path = (OUTPUT_DIR / sf / sn).resolve()
            if not src_path.is_file() or not str(src_path).startswith(str(OUTPUT_DIR.resolve())):
                raise web.HTTPNotFound(text="Source image not found")
            src_bytes = src_path.read_bytes()
        elif body.get("image_data"):
            src_bytes = decode_data_url(str(body["image_data"]))
        else:
            raise web.HTTPBadRequest(text="Missing source image")

        if not body.get("mask_data"):
            raise web.HTTPBadRequest(text="Missing mask image")
        mask_bytes = decode_data_url(str(body["mask_data"]))

        grow_px = int(body["grow_mask_by"]) if body.get("grow_mask_by") not in (None, "") else int(preset["grow_mask_by"])
        feather_px = int(body["feather"]) if body.get("feather") not in (None, "") else int(preset["feather"])
        src_png, mask_png, w, h = await asyncio.to_thread(
            prepare_inpaint_images, src_bytes, mask_bytes, grow_px, feather_px
        )

        tag = uuid.uuid4().hex[:8]
        comfy_img_name = await state.upload_bytes_to_comfy(src_png, f"a1111_src_{tag}.png")
        comfy_mask_name = await state.upload_bytes_to_comfy(mask_png, f"a1111_mask_{tag}.png")

        workflow, meta = wf_mod.build_inpaint_workflow(
            image_filename=comfy_img_name,
            mask_filename=comfy_mask_name,
            model_name=model_name,
            preset_id=preset_id,
            positive=str(body.get("prompt") or ""),
            negative=str(body.get("negative") or ""),
            use_quality_tags=bool(body.get("use_quality_tags", True)),
            loras=body.get("loras") or [],
            denoise=float(body["denoise"]) if body.get("denoise") not in (None, "") else None,
            lllite_strength=float(body["lllite_strength"]) if body.get("lllite_strength") not in (None, "") else None,
            lllite_end=float(body["lllite_end"]) if body.get("lllite_end") not in (None, "") else None,
            steps=int(body["steps"]) if body.get("steps") not in (None, "") else None,
            cfg=float(body["cfg"]) if body.get("cfg") not in (None, "") else None,
            sampler=body.get("sampler") or None,
            scheduler=body.get("scheduler") or None,
            seed=int(body["seed"]) if body.get("seed") not in (None, "") else -1,
            folder=folder,
            available_loras=catalog["loras_raw"],
            lllite_available=catalog["lllite_available"],
            lllite_name=catalog["lllite_inpaint"],
            is_checkpoint=is_ckpt,
        )
        meta["width"] = w
        meta["height"] = h
        meta["grow_mask_by"] = grow_px
        meta["feather"] = feather_px
        res = await state.submit_prompt(workflow, meta, client_id=body.get("client_id"))
        return web.json_response(res)

    # --- Upscale ---
    async def handle_upscale(req: web.Request) -> web.Response:
        body = await req.json()
        catalog = await state.get_available_models()
        upscale_model = str(body.get("upscale_model") or catalog["default_upscale_model"])
        if not upscale_model:
            raise web.HTTPBadRequest(text="No upscale model available")
        scale = int(body.get("scale", 2))
        folder = sanitize_folder(body.get("folder"))
        (OUTPUT_DIR / folder).mkdir(parents=True, exist_ok=True)

        if body.get("source_folder") and body.get("source_filename"):
            sf = sanitize_folder(body["source_folder"])
            sn = str(body["source_filename"])
            if not is_safe_filename(sn):
                raise web.HTTPBadRequest(text="Invalid source filename")
            src_path = (OUTPUT_DIR / sf / sn).resolve()
            if not src_path.is_file() or not str(src_path).startswith(str(OUTPUT_DIR.resolve())):
                raise web.HTTPNotFound(text="Source image not found")
            src_bytes = src_path.read_bytes()
        elif body.get("image_data"):
            src_bytes = decode_data_url(str(body["image_data"]))
        else:
            raise web.HTTPBadRequest(text="Missing source image")

        tag = uuid.uuid4().hex[:8]
        comfy_img_name = await state.upload_bytes_to_comfy(src_bytes, f"a1111_up_{tag}.png")
        workflow, meta = wf_mod.build_upscale_workflow(
            image_filename=comfy_img_name,
            upscale_model=upscale_model,
            target_scale=scale,
            folder=folder,
        )
        res = await state.submit_prompt(workflow, meta, client_id=body.get("client_id"))
        return web.json_response(res)

    # --- History ---
    async def handle_history(req: web.Request) -> web.Response:
        filter_folder = req.query.get("folder", "").strip()
        if filter_folder:
            filter_folder = sanitize_folder(filter_folder)
        limit = max(1, min(500, int(req.query.get("limit", "200"))))
        meta_map = state.load_meta()
        items: list[dict[str, Any]] = []
        if OUTPUT_DIR.exists():
            dirs = (
                [OUTPUT_DIR / filter_folder]
                if filter_folder and (OUTPUT_DIR / filter_folder).is_dir()
                else [d for d in OUTPUT_DIR.iterdir() if d.is_dir() and not d.name.startswith(".")]
            )
            for d in dirs:
                for p in d.iterdir():
                    if not p.is_file() or p.suffix.lower() not in ALLOWED_EXTS:
                        continue
                    st = p.stat()
                    key = f"{d.name}/{p.name}"
                    items.append(
                        {
                            "folder": d.name,
                            "filename": p.name,
                            "url": build_image_url(d.name, p.name, download=False),
                            "download_url": build_image_url(d.name, p.name, download=True),
                            "mtime": st.st_mtime,
                            "size": st.st_size,
                            "meta": meta_map.get(key),
                        }
                    )
        items.sort(key=lambda x: x["mtime"], reverse=True)
        # Attach dimensions only for returned page
        page = items[:limit]
        for item in page:
            if item.get("meta") and item["meta"].get("width") and item["meta"].get("height"):
                item["width"] = item["meta"]["width"]
                item["height"] = item["meta"]["height"]
            else:
                try:
                    with Image.open(OUTPUT_DIR / item["folder"] / item["filename"]) as im:
                        item["width"], item["height"] = im.size
                except Exception:
                    item["width"], item["height"] = 0, 0
        return web.json_response({"items": page, "total": len(items), "folders": list_folders()})

    # --- Serve / Delete image ---
    async def handle_image_get(req: web.Request) -> web.StreamResponse:
        folder = sanitize_folder(unquote(req.match_info["folder"]))
        filename = unquote(req.match_info["filename"])
        if not is_safe_filename(filename):
            raise web.HTTPBadRequest(text="Invalid filename")
        target = (OUTPUT_DIR / folder / filename).resolve()
        if not target.is_file() or not str(target).startswith(str(OUTPUT_DIR.resolve())):
            raise web.HTTPNotFound(text="Image not found")
        if req.query.get("download") == "1":
            return web.FileResponse(
                target,
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        return web.FileResponse(target)

    async def handle_image_delete(req: web.Request) -> web.Response:
        folder = sanitize_folder(unquote(req.match_info["folder"]))
        filename = unquote(req.match_info["filename"])
        if not is_safe_filename(filename):
            raise web.HTTPBadRequest(text="Invalid filename")
        target = (OUTPUT_DIR / folder / filename).resolve()
        if not target.is_file() or not str(target).startswith(str(OUTPUT_DIR.resolve())):
            raise web.HTTPNotFound(text="Image not found")
        target.unlink()
        await state.delete_meta_entry(f"{folder}/{filename}")
        return web.json_response({"ok": True})

    # --- Interrupt ---
    async def handle_interrupt(_: web.Request) -> web.Response:
        assert state.session is not None
        try:
            async with state.session.post(f"{state.comfy_url}/interrupt") as r:
                return web.json_response({"ok": r.status == 200})
        except Exception as e:
            return web.json_response({"ok": False, "error": str(e)}, status=502)

    # --- WebSocket Relay ---
    async def handle_ws(req: web.Request) -> web.WebSocketResponse:
        client_id = req.query.get("clientId") or uuid.uuid4().hex
        ws_client = web.WebSocketResponse(heartbeat=25)
        await ws_client.prepare(req)
        assert state.session is not None

        upstream_url = f"{state.comfy_ws_url}/ws?clientId={client_id}"
        try:
            async with state.session.ws_connect(upstream_url, heartbeat=25) as ws_up:
                async def relay_up_to_client() -> None:
                    async for msg in ws_up:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            try:
                                payload = json.loads(msg.data)
                            except Exception:
                                continue
                            mtype = payload.get("type")
                            mdata = payload.get("data") or {}
                            if mtype == "executed":
                                pid = mdata.get("prompt_id")
                                imgs = (mdata.get("output") or {}).get("images") or []
                                out_list = []
                                meta = state.pending_meta.get(pid, {}) if pid else {}
                                for im in imgs:
                                    if im.get("type") != "output":
                                        continue
                                    sub = (im.get("subfolder") or "default").replace("\\", "/").split("/")[-1]
                                    sub = sanitize_folder(sub)
                                    fn = im.get("filename", "")
                                    if not fn:
                                        continue
                                    key = f"{sub}/{fn}"
                                    # Actual size of saved image (important for upscale!)
                                    img_meta = dict(meta)
                                    img_path = OUTPUT_DIR / sub / fn
                                    if img_path.is_file():
                                        try:
                                            with Image.open(img_path) as pim:
                                                img_meta["width"], img_meta["height"] = pim.size
                                        except Exception:
                                            pass
                                    await state.save_meta_entry(key, img_meta)
                                    out_list.append(
                                        {
                                            "folder": sub,
                                            "filename": fn,
                                            "url": build_image_url(sub, fn, False),
                                            "download_url": build_image_url(sub, fn, True),
                                            "meta": img_meta,
                                        }
                                    )
                                if out_list:
                                    await ws_client.send_json(
                                        {
                                            "type": "result",
                                            "data": {"prompt_id": pid, "images": out_list},
                                        }
                                    )
                                    continue
                            elif mtype == "execution_error":
                                await ws_client.send_json({"type": "execution_error", "data": mdata})
                                continue
                            elif mtype in ("progress", "executing", "status", "execution_start"):
                                await ws_client.send_json({"type": mtype, "data": mdata})
                        elif msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                            break

                async def relay_client_to_up() -> None:
                    async for msg in ws_client:
                        if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                            break

                done, pending = await asyncio.wait(
                    [asyncio.create_task(relay_up_to_client()), asyncio.create_task(relay_client_to_up())],
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
        except Exception as e:
            if not ws_client.closed:
                await ws_client.send_json({"type": "comfy_offline", "data": {"error": str(e)}})
        return ws_client

    # Routes
    app.router.add_get("/", handle_index)
    app.router.add_static("/static/", STATIC_DIR)
    app.router.add_get("/api/status", handle_status)
    app.router.add_get("/api/models", handle_models)
    app.router.add_get("/api/folders", handle_folders_get)
    app.router.add_post("/api/folders", handle_folders_post)
    app.router.add_post("/api/generate", handle_generate)
    app.router.add_post("/api/inpaint", handle_inpaint)
    app.router.add_post("/api/upscale", handle_upscale)
    app.router.add_get("/api/history", handle_history)
    app.router.add_get("/api/image/{folder}/{filename}", handle_image_get)
    app.router.add_delete("/api/image/{folder}/{filename}", handle_image_delete)
    app.router.add_post("/api/interrupt", handle_interrupt)
    app.router.add_get("/ws", handle_ws)
    return app


def main() -> None:
    cfg = cfg_mod.get_config()
    parser = argparse.ArgumentParser(description="ComfyUI LAN Web Frontend")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=int(cfg["web_port"]))
    parser.add_argument("--comfy-url", default=f"http://127.0.0.1:{cfg['comfy_port']}")
    parser.add_argument("--models-dir", default=str(DEFAULT_SHARED_MODELS))
    args = parser.parse_args()

    ips = get_lan_ips()
    print(f"[A1111 LAN Frontend] Local: http://127.0.0.1:{args.port}", flush=True)
    for ip in ips:
        print(f"[A1111 LAN Frontend] LAN  : http://{ip}:{args.port}", flush=True)
    print(f"[A1111 LAN Frontend] Comfy: {args.comfy_url}", flush=True)
    print(f"[A1111 LAN Frontend] Output: {OUTPUT_DIR}", flush=True)

    app = make_app(args.comfy_url, Path(args.models_dir))
    web.run_app(app, host=args.host, port=args.port, print=None)


if __name__ == "__main__":
    main()
