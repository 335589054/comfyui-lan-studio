"""Centralized configuration loader with environment override and auto-detection.

Priority:
1. Environment variables (COMFY_ROOT, COMFY_PYTHON, COMFY_MODELS_DIR, ...)
2. Local config.json (gitignored)
3. Auto-detected ComfyUI Desktop / portable installation paths
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"

DEFAULTS: dict[str, Any] = {
    "comfy_root": "",
    "comfy_python": "",
    "models_dir": "",
    "extra_model_paths": "",
    "comfy_port": 8188,
    "web_port": 7880,
    "hf_endpoint": "https://hf-mirror.com",
}


def load_raw_config() -> dict[str, Any]:
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_config(updates: dict[str, Any]) -> dict[str, Any]:
    data = load_raw_config()
    data.update(updates)
    CONFIG_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return data


def auto_detect_comfy() -> dict[str, str]:
    """Probe common ComfyUI Desktop / portable locations without hardcoded usernames."""
    found: dict[str, str] = {
        "comfy_root": "",
        "comfy_python": "",
        "models_dir": "",
        "extra_model_paths": "",
    }
    local_app = Path(os.environ.get("LOCALAPPDATA", "")) if os.environ.get("LOCALAPPDATA") else None
    roaming_app = Path(os.environ.get("APPDATA", "")) if os.environ.get("APPDATA") else None

    root_candidates: list[Path] = [
        BASE_DIR.parent / "ComfyUI",
        BASE_DIR / "ComfyUI",
    ]
    if local_app:
        root_candidates.extend([
            local_app / "Comfy-Desktop" / "ComfyUI-Installs" / "ComfyUI" / "ComfyUI",
            local_app / "Programs" / "ComfyUI" / "resources" / "ComfyUI",
        ])
    for cand in root_candidates:
        if cand.is_dir() and (cand / "main.py").is_file():
            found["comfy_root"] = str(cand)
            break

    # Detect python executable
    py_candidates: list[Path] = []
    if found["comfy_root"]:
        cr = Path(found["comfy_root"])
        py_candidates.extend([
            cr / ".venv" / "Scripts" / "python.exe",
            cr / ".venv" / "bin" / "python",
            cr.parent / "python_embeded" / "python.exe",
            cr.parent / "standalone-env" / "python.exe",
        ])
    py_candidates.append(Path(sys.executable))
    for py in py_candidates:
        if py.is_file():
            found["comfy_python"] = str(py)
            break

    # Detect models directory
    model_candidates: list[Path] = []
    if local_app:
        model_candidates.append(local_app / "Comfy-Desktop" / "ComfyUI-Shared" / "models")
    if found["comfy_root"]:
        model_candidates.append(Path(found["comfy_root"]) / "models")
    for mc in model_candidates:
        if mc.is_dir():
            found["models_dir"] = str(mc)
            break

    # Detect Comfy Desktop extra model paths YAML
    if roaming_app:
        yaml_dir = roaming_app / "Comfy Desktop" / "instance-model-paths"
        if yaml_dir.is_dir():
            yamls = sorted(yaml_dir.glob("*.yaml"), key=lambda p: p.stat().st_mtime, reverse=True)
            if yamls:
                found["extra_model_paths"] = str(yamls[0])

    return found


def get_config() -> dict[str, Any]:
    raw = load_raw_config()
    detected = auto_detect_comfy()
    cfg: dict[str, Any] = {}

    env_map = {
        "comfy_root": "COMFY_ROOT",
        "comfy_python": "COMFY_PYTHON",
        "models_dir": "COMFY_MODELS_DIR",
        "extra_model_paths": "COMFY_EXTRA_PATHS",
        "comfy_port": "COMFY_PORT",
        "web_port": "WEB_PORT",
        "hf_endpoint": "HF_ENDPOINT",
    }

    for key, default_val in DEFAULTS.items():
        env_val = os.environ.get(env_map[key], "").strip()
        if env_val:
            val: Any = env_val
        elif raw.get(key) not in (None, ""):
            val = raw[key]
        elif key in detected and detected[key]:
            val = detected[key]
        else:
            val = default_val
        if key in ("comfy_port", "web_port"):
            try:
                val = int(val)
            except Exception:
                val = int(default_val)
        cfg[key] = val

    # If comfy_root was set manually but comfy_python wasn't, try its .venv
    if cfg["comfy_root"] and not raw.get("comfy_python") and not os.environ.get("COMFY_PYTHON"):
        cr = Path(cfg["comfy_root"])
        for py in (
            cr / ".venv" / "Scripts" / "python.exe",
            cr / ".venv" / "bin" / "python",
            cr.parent / "python_embeded" / "python.exe",
        ):
            if py.is_file():
                cfg["comfy_python"] = str(py)
                break

    return cfg


def get_models_dir() -> Path:
    cfg = get_config()
    if cfg["models_dir"]:
        return Path(cfg["models_dir"])
    if cfg["comfy_root"]:
        return Path(cfg["comfy_root"]) / "models"
    return BASE_DIR / "models"


def get_hf_endpoint() -> str:
    return str(get_config().get("hf_endpoint") or "https://hf-mirror.com").rstrip("/")
