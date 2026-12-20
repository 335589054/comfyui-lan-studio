"""ComfyUI workflow builders, model metadata, LoRA catalog, and presets."""
from __future__ import annotations

import random
from typing import Any

# Default model per user request
DEFAULT_MODEL = "anima-turbo-v1.1.safetensors"
DEFAULT_LLLITE_INPAINT = r"Anima-LLLite\anima-lllite-inpainting-v2.safetensors"
DEFAULT_UPSCALE_MODEL = "RealESRGAN_x4plus_anime_6B.pth"

# Quality prompts automatically prepended/appended when user enables quality boost
QUALITY_TAGS: dict[str, dict[str, str]] = {
    "anima": {
        "positive": "masterpiece, best quality, highres, newest, score_7, ",
        "negative": (
            "worst quality, low quality, score_1, score_2, score_3, blurry, "
            "jpeg artifacts, bad anatomy, bad hands, extra fingers, missing fingers, "
            "fused fingers, deformed, watermark, signature, text, username"
        ),
    },
    "krea2": {
        "positive": "masterpiece anime illustration, crisp clean lineart, vibrant atmospheric lighting, high detail, ",
        "negative": "worst quality, low quality, blurry, watermark, text, deformed hands, extra fingers",
    },
    "moss": {
        "positive": "masterpiece, best quality, highly detailed anime illustration, clean lighting, sharp focus, ",
        "negative": "worst quality, low quality, blurry, watermark, signature, deformed anatomy, extra fingers",
    },
    "sdxl": {
        "positive": "masterpiece, best quality, amazing quality, very aesthetic, absurdres, ",
        "negative": (
            "lowres, bad anatomy, bad hands, text, error, missing fingers, extra digit, "
            "fewer digits, cropped, worst quality, low quality, normal quality, jpeg artifacts, "
            "signature, watermark, username, blurry, artist name"
        ),
    },
}

# Known model profiles (auto-matched by filename)
MODEL_PROFILES: dict[str, dict[str, Any]] = {
    "anima-turbo-v1.1.safetensors": {
        "display_name": "Anima Turbo v1.1 (默认 · 极速)",
        "family": "anima",
        "loader": "unet",
        "text_encoder": "qwen_3_06b_base.safetensors",
        "clip_type": "stable_diffusion",
        "vae": "qwen_image_vae.safetensors",
        "shift": 3.0,
        "steps": 10,
        "cfg": 1.2,
        "sampler": "er_sde",
        "scheduler": "simple",
        "note": "极速蒸馏版二次元模型，10步出图，默认推荐",
    },
    "anima-aesthetic-v1.1.safetensors": {
        "display_name": "Anima Aesthetic v1.1 (美学精绘)",
        "family": "anima",
        "loader": "unet",
        "text_encoder": "qwen_3_06b_base.safetensors",
        "clip_type": "stable_diffusion",
        "vae": "qwen_image_vae.safetensors",
        "shift": 3.0,
        "steps": 26,
        "cfg": 4.5,
        "sampler": "er_sde",
        "scheduler": "simple",
        "note": "高质量美学微调版，26步细节与光影更佳",
    },
    "krea2_turbo_nvfp4.safetensors": {
        "display_name": "Krea-2 Turbo NVFP4 (GPT-Image2 混搭底座)",
        "family": "krea2",
        "loader": "unet",
        "text_encoder": "qwen3vl_4b_fp8_scaled.safetensors",
        "clip_type": "krea2",
        "vae": "qwen_image_vae.safetensors",
        "shift": 1.15,
        "steps": 8,
        "cfg": 1.0,
        "sampler": "euler",
        "scheduler": "simple",
        "note": "适配12GB显存，配合 gpt2 LoRA 稳定复刻 GPT-Image-2 夕阳二次元画风",
    },
    "moss_image_sft_int8_convrot.safetensors": {
        "display_name": "MOSS-Image SFT INT8 (自然语言/混搭)",
        "family": "moss",
        "loader": "unet",
        "text_encoder": "qwen3.5_9b_w4a8_gptq.safetensors",
        "clip_type": "moss_image",
        "vae": "flux2-vae_small.safetensors",
        "shift": 5.0,
        "steps": 20,
        "cfg": 3.5,
        "sampler": "euler",
        "scheduler": "simple",
        "note": "MOSS-Image 底座，语义理解强，可配合二次元 LoRA",
    },
    "Illustrious-XL-v2.0.safetensors": {
        "display_name": "Illustrious XL v2.0 (SDXL)",
        "family": "sdxl",
        "loader": "checkpoint",
        "steps": 24,
        "cfg": 5.5,
        "sampler": "euler_ancestral",
        "scheduler": "normal",
        "note": "Illustrious XL v2.0 官方版",
    },
    "Illustrious-XL-v1.0.safetensors": {
        "display_name": "Illustrious XL v1.0 (SDXL)",
        "family": "sdxl",
        "loader": "checkpoint",
        "steps": 24,
        "cfg": 5.5,
        "sampler": "euler_ancestral",
        "scheduler": "normal",
        "note": "Illustrious XL v1.0 官方版",
    },
    "animagineXL40_v40.safetensors": {
        "display_name": "Animagine XL 4.0 (SDXL)",
        "family": "sdxl",
        "loader": "checkpoint",
        "steps": 26,
        "cfg": 5.0,
        "sampler": "euler_ancestral",
        "scheduler": "normal",
        "note": "Animagine XL 4.0 二次元大模型",
    },
}

# Known LoRA metadata (matched by basename, case-insensitive)
LORA_META: dict[str, dict[str, Any]] = {
    "anima-highres-aesthetic-boost.safetensors": {
        "display_name": "Anima 官方高分辨率美学增强",
        "family": "anima",
        "default_weight": 0.70,
        "triggers": [],
        "desc": "官方推荐，显著提升清晰度与光影层次",
    },
    "atonelia_anima_v1.safetensors": {
        "display_name": "Atonelia 清新插画画风",
        "family": "anima",
        "default_weight": 0.75,
        "triggers": [],
        "desc": "明亮清透的日系二次元插画质感",
    },
    "suzushiromizuki-anima3.safetensors": {
        "display_name": "Suzushiro Mizuki 细腻二次元",
        "family": "anima",
        "default_weight": 0.75,
        "triggers": [],
        "desc": "柔和细腻的色彩过渡与精致角色绘制",
    },
    "outoeguchi-anima.safetensors": {
        "display_name": "Outo Eguchi 鲜明光影画风",
        "family": "anima",
        "default_weight": 0.75,
        "triggers": [],
        "desc": "线条利落、氛围感强的现代动画风格",
    },
    "ps_gpt2-style_v2-exp-krea2_epoch10.safetensors": {
        "display_name": "GPT-Image-2 画风 LoRA (核心复刻)",
        "family": "krea2",
        "default_weight": 0.80,
        "triggers": ["gpt2"],
        "desc": "专为 Krea-2 训练，稳定复刻 GPT-Image-2 通透光影与精致动漫质感",
    },
    "amber-dusk-anime-comfy.safetensors": {
        "display_name": "琥珀黄昏夕阳二次元 (图2氛围)",
        "family": "krea2",
        "default_weight": 0.45,
        "triggers": [],
        "desc": "强化晚霞、逆光金边与城市夜景氛围，混搭 gpt2 复刻图2",
    },
    "krea2_retroanime.safetensors": {
        "display_name": "Krea-2 复古动画画风",
        "family": "krea2",
        "default_weight": 0.70,
        "triggers": ["retro anime style"],
        "desc": "复古赛璐璐动画质感",
    },
    "moss-image-anime-lora-comfyui.safetensors": {
        "display_name": "MOSS 二次元动漫风格",
        "family": "moss",
        "default_weight": 0.85,
        "triggers": [],
        "desc": "为 MOSS-Image 增强日系动漫人物与背景表现",
    },
}

# One-click style recipes
STYLE_RECIPES: list[dict[str, Any]] = [
    {
        "id": "anima_turbo_default",
        "name": "⚡ Anima Turbo 默认",
        "desc": "极速10步二次元出图 + 官方美学增强",
        "model": "anima-turbo-v1.1.safetensors",
        "loras": [
            {"name": r"anima\anima-highres-aesthetic-boost.safetensors", "weight": 0.70}
        ],
        "steps": 10,
        "cfg": 1.2,
        "sampler": "er_sde",
        "scheduler": "simple",
        "triggers": [],
        "width": 832,
        "height": 1216,
    },
    {
        "id": "anima_aesthetic_hd",
        "name": "✨ Anima Aesthetic 精绘",
        "desc": "26步精细光影与质感",
        "model": "anima-aesthetic-v1.1.safetensors",
        "loras": [
            {"name": r"anima\anima-highres-aesthetic-boost.safetensors", "weight": 0.80}
        ],
        "steps": 26,
        "cfg": 4.5,
        "sampler": "er_sde",
        "scheduler": "simple",
        "triggers": [],
        "width": 832,
        "height": 1216,
    },
    {
        "id": "gpt_image_anime_mix",
        "name": "🌅 GPT-Image-2 夕阳二次元 (Krea2混搭)",
        "desc": "Krea-2 Turbo + gpt2 LoRA + 琥珀黄昏 LoRA，稳定复刻图2效果",
        "model": "krea2_turbo_nvfp4.safetensors",
        "loras": [
            {"name": r"krea2\Ps_gpt2-style_v2-exp-krea2_epoch10.safetensors", "weight": 0.80},
            {"name": r"krea2\amber-dusk-anime-comfy.safetensors", "weight": 0.45},
        ],
        "steps": 8,
        "cfg": 1.0,
        "sampler": "euler",
        "scheduler": "simple",
        "triggers": ["gpt2"],
        "width": 1344,
        "height": 768,
    },
    {
        "id": "moss_anime",
        "name": "🎨 MOSS 二次元",
        "desc": "MOSS-Image + 二次元风格 LoRA，强自然语言理解",
        "model": "moss_image_sft_int8_convrot.safetensors",
        "loras": [
            {"name": r"moss\MOSS-Image-Anime-LoRA-ComfyUI.safetensors", "weight": 0.85}
        ],
        "steps": 20,
        "cfg": 3.5,
        "sampler": "euler",
        "scheduler": "simple",
        "triggers": [],
        "width": 1024,
        "height": 1024,
    },
]

# Inpaint task presets — automatically configure workflow & parameters
INPAINT_PRESETS: dict[str, dict[str, Any]] = {
    "clothing": {
        "id": "clothing",
        "label": "人物服装修改",
        "icon": "👕",
        "desc": "较高重绘幅度，适合换装、改裙子/外套/配饰",
        "denoise": 0.78,
        "grow_mask_by": 12,
        "feather": 16,
        "lllite_strength": 0.80,
        "lllite_end": 0.80,
        "prompt_hint": "detailed clothing fabric, natural folds, seamless fit, matching lighting",
        "neg_hint": "malformed clothes, floating fabric, clipping, extra sleeves",
        "example": "wearing light blue knit cardigan over white sailor uniform, clean fabric folds",
    },
    "object": {
        "id": "object",
        "label": "物品修改",
        "icon": "🎁",
        "desc": "高重绘幅度，适合替换手持物品、背景道具或添加物体",
        "denoise": 0.85,
        "grow_mask_by": 10,
        "feather": 12,
        "lllite_strength": 0.78,
        "lllite_end": 0.80,
        "prompt_hint": "coherent lighting, matching perspective, natural shadows, sharp details",
        "neg_hint": "floating object, mismatched lighting, distorted shape, blurry",
        "example": "holding a glowing glass lantern with warm golden light",
    },
    "hands_feet": {
        "id": "hands_feet",
        "label": "手脚修复",
        "icon": "🖐️",
        "desc": "中等重绘 + 强结构引导 + 外扩遮罩，专治多指/畸形手脚",
        "denoise": 0.62,
        "grow_mask_by": 16,
        "feather": 20,
        "lllite_strength": 0.85,
        "lllite_end": 0.85,
        "prompt_hint": "anatomically correct hands, five fingers, natural pose, clean lineart, graceful feet",
        "neg_hint": "extra fingers, fused fingers, deformed hands, missing fingers, polydactyly, twisted wrist, bad feet, extra toes, missing toes",
        "example": "slender anime hand, five delicate fingers, clean lineart",
    },
    "face": {
        "id": "face",
        "label": "面部修复",
        "icon": "😊",
        "desc": "低至中等重绘，保留原有脸型与角度，精修五官与眼神",
        "denoise": 0.55,
        "grow_mask_by": 14,
        "feather": 20,
        "lllite_strength": 0.85,
        "lllite_end": 0.85,
        "prompt_hint": "detailed anime face, symmetrical expressive eyes, delicate linework, matching skin tone, clean eyelashes",
        "neg_hint": "asymmetric eyes, cross-eyed, deformed face, blurry eyes, uncanny, double mouth",
        "example": "gentle smile, clear sparkling eyes, soft blush, clean anime lineart",
    },
    "custom": {
        "id": "custom",
        "label": "自定义重绘",
        "icon": "⚙️",
        "desc": "手动微调重绘幅度、遮罩羽化与 LLLite 强度",
        "denoise": 0.72,
        "grow_mask_by": 10,
        "feather": 16,
        "lllite_strength": 0.80,
        "lllite_end": 0.85,
        "prompt_hint": "",
        "neg_hint": "",
        "example": "",
    },
}


def infer_model_profile(model_name: str, is_checkpoint: bool = False) -> dict[str, Any]:
    """Return full model metadata for known or dynamically discovered models."""
    if model_name in MODEL_PROFILES:
        return dict(MODEL_PROFILES[model_name])
    lower = model_name.lower()
    if "anima" in lower:
        is_turbo = "turbo" in lower
        return {
            "display_name": model_name,
            "family": "anima",
            "loader": "unet",
            "text_encoder": "qwen_3_06b_base.safetensors",
            "clip_type": "stable_diffusion",
            "vae": "qwen_image_vae.safetensors",
            "shift": 3.0,
            "steps": 10 if is_turbo else 26,
            "cfg": 1.2 if is_turbo else 4.5,
            "sampler": "er_sde",
            "scheduler": "simple",
            "note": "自动识别为 Anima 模型",
        }
    if "krea" in lower:
        is_turbo = "turbo" in lower
        return {
            "display_name": model_name,
            "family": "krea2",
            "loader": "unet",
            "text_encoder": "qwen3vl_4b_fp8_scaled.safetensors",
            "clip_type": "krea2",
            "vae": "qwen_image_vae.safetensors",
            "shift": 1.15,
            "steps": 8 if is_turbo else 24,
            "cfg": 1.0 if is_turbo else 3.5,
            "sampler": "euler",
            "scheduler": "simple",
            "note": "自动识别为 Krea-2 模型",
        }
    if "moss" in lower:
        return {
            "display_name": model_name,
            "family": "moss",
            "loader": "unet",
            "text_encoder": "qwen3.5_9b_w4a8_gptq.safetensors",
            "clip_type": "moss_image",
            "vae": "flux2-vae_small.safetensors",
            "shift": 5.0,
            "steps": 20,
            "cfg": 3.5,
            "sampler": "euler",
            "scheduler": "simple",
            "note": "自动识别为 MOSS-Image 模型",
        }
    return {
        "display_name": model_name,
        "family": "sdxl",
        "loader": "checkpoint" if is_checkpoint else "unet",
        "steps": 24,
        "cfg": 5.5,
        "sampler": "euler_ancestral",
        "scheduler": "normal",
        "note": "SDXL / 通用检查点",
    }


def infer_lora_meta(lora_rel_path: str) -> dict[str, Any]:
    """Return metadata for a LoRA given its relative path under models/loras."""
    norm = lora_rel_path.replace("/", "\\")
    base = norm.rsplit("\\", 1)[-1].lower()
    if base in LORA_META:
        return dict(LORA_META[base])
    parent = norm.split("\\", 1)[0].lower() if "\\" in norm else ""
    family = "other"
    if "anima" in parent or "anima" in base:
        family = "anima"
    elif "krea" in parent or "krea" in base or "gpt2" in base:
        family = "krea2"
    elif "moss" in parent or "moss" in base:
        family = "moss"
    elif "sdxl" in parent or "illustrious" in parent or "xl" in base:
        family = "sdxl"
    return {
        "display_name": norm.rsplit("\\", 1)[-1].removesuffix(".safetensors"),
        "family": family,
        "default_weight": 0.75,
        "triggers": [],
        "desc": "",
    }


def _resolve_seed(seed: int | None) -> int:
    if seed is None or int(seed) < 0:
        return random.randint(1, 2**50 - 1)
    return int(seed)


def _match_available_lora(requested: str, available_loras: list[str] | None) -> str:
    """Resolve LoRA name to exact path returned by ComfyUI /object_info."""
    req_norm = requested.replace("/", "\\")
    if not available_loras:
        return req_norm
    if req_norm in available_loras:
        return req_norm
    req_base = req_norm.rsplit("\\", 1)[-1].lower()
    for avail in available_loras:
        if avail.replace("/", "\\").lower() == req_norm.lower():
            return avail
    for avail in available_loras:
        if avail.replace("/", "\\").rsplit("\\", 1)[-1].lower() == req_base:
            return avail
    return req_norm


def _add_model_stack(
    wf: dict[str, Any],
    profile: dict[str, Any],
    model_name: str,
    loras: list[dict[str, Any]] | None,
    available_loras: list[str] | None,
    apply_shift: bool = True,
) -> tuple[list[Any], list[Any], list[Any], int]:
    """Add model loader, CLIP loader, VAE loader, LoRAs, and ModelSamplingAuraFlow.

    Returns (model_ref, clip_ref, vae_ref, next_id).
    """
    nid = 1
    if profile["loader"] == "checkpoint":
        wf[str(nid)] = {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": model_name},
        }
        model_ref: list[Any] = [str(nid), 0]
        clip_ref: list[Any] = [str(nid), 1]
        vae_ref: list[Any] = [str(nid), 2]
        nid += 1
    else:
        wf[str(nid)] = {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": model_name, "weight_dtype": "default"},
        }
        model_ref = [str(nid), 0]
        nid += 1

        wf[str(nid)] = {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": profile["text_encoder"],
                "type": profile.get("clip_type", "stable_diffusion"),
                "device": "default",
            },
        }
        clip_ref = [str(nid), 0]
        nid += 1

        wf[str(nid)] = {
            "class_type": "VAELoader",
            "inputs": {"vae_name": profile["vae"]},
        }
        vae_ref = [str(nid), 0]
        nid += 1

    # Stack LoRAs cleanly
    for item in loras or []:
        lname = (item.get("name") or "").strip()
        weight = float(item.get("weight", 0.75))
        if not lname or abs(weight) < 1e-4:
            continue
        resolved = _match_available_lora(lname, available_loras)
        wf[str(nid)] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": model_ref,
                "lora_name": resolved,
                "strength_model": weight,
            },
        }
        model_ref = [str(nid), 0]
        nid += 1

    # AuraFlow shift for Anima (matching reference workflow) / MOSS
    shift = profile.get("shift")
    if apply_shift and shift and profile["family"] in ("anima", "moss"):
        wf[str(nid)] = {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {"model": model_ref, "shift": float(shift)},
        }
        model_ref = [str(nid), 0]
        nid += 1

    return model_ref, clip_ref, vae_ref, nid


def compose_prompts(
    family: str,
    positive: str,
    negative: str,
    use_quality_tags: bool,
    extra_pos_hint: str = "",
    extra_neg_hint: str = "",
) -> tuple[str, str]:
    q = QUALITY_TAGS.get(family, QUALITY_TAGS["anima"])
    pos_parts: list[str] = []
    if use_quality_tags:
        pos_parts.append(q["positive"].strip().rstrip(","))
    if extra_pos_hint.strip():
        pos_parts.append(extra_pos_hint.strip().rstrip(","))
    if positive.strip():
        pos_parts.append(positive.strip())
    final_pos = ", ".join(p for p in pos_parts if p)

    neg_parts: list[str] = []
    if negative.strip():
        neg_parts.append(negative.strip())
    elif use_quality_tags:
        neg_parts.append(q["negative"])
    if extra_neg_hint.strip():
        for tok in [t.strip() for t in extra_neg_hint.split(",") if t.strip()]:
            if tok.lower() not in ", ".join(neg_parts).lower():
                neg_parts.append(tok)
    final_neg = ", ".join(p for p in neg_parts if p)
    return final_pos, final_neg


def _empty_latent_node(family: str, width: int, height: int, batch_size: int) -> dict[str, Any]:
    if family == "moss":
        return {
            "class_type": "EmptyFlux2LatentImage",
            "inputs": {"width": width, "height": height, "batch_size": batch_size},
        }
    if family == "krea2":
        return {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": width, "height": height, "batch_size": batch_size},
        }
    return {
        "class_type": "EmptyLatentImage",
        "inputs": {"width": width, "height": height, "batch_size": batch_size},
    }


def _round_dim(val: int, mult: int = 16) -> int:
    return max(256, int(round(val / mult) * mult))


def build_txt2img_workflow(
    *,
    model_name: str,
    positive: str,
    negative: str = "",
    use_quality_tags: bool = True,
    loras: list[dict[str, Any]] | None = None,
    width: int = 832,
    height: int = 1216,
    steps: int | None = None,
    cfg: float | None = None,
    sampler: str | None = None,
    scheduler: str | None = None,
    seed: int | None = None,
    batch_size: int = 1,
    folder: str = "default",
    available_loras: list[str] | None = None,
    is_checkpoint: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    profile = infer_model_profile(model_name, is_checkpoint=is_checkpoint)
    family = profile["family"]
    final_pos, final_neg = compose_prompts(family, positive, negative, use_quality_tags)
    used_seed = _resolve_seed(seed)
    used_steps = int(steps if steps is not None else profile["steps"])
    used_cfg = float(cfg if cfg is not None else profile["cfg"])
    used_sampler = sampler or profile["sampler"]
    used_scheduler = scheduler or profile["scheduler"]
    w = _round_dim(int(width), 16)
    h = _round_dim(int(height), 16)
    bs = max(1, min(4, int(batch_size)))

    wf: dict[str, Any] = {}
    model_ref, clip_ref, vae_ref, nid = _add_model_stack(
        wf, profile, model_name, loras, available_loras
    )

    pos_id = str(nid)
    wf[pos_id] = {"class_type": "CLIPTextEncode", "inputs": {"text": final_pos, "clip": clip_ref}}
    nid += 1

    neg_id = str(nid)
    wf[neg_id] = {"class_type": "CLIPTextEncode", "inputs": {"text": final_neg, "clip": clip_ref}}
    nid += 1

    lat_id = str(nid)
    wf[lat_id] = _empty_latent_node(family, w, h, bs)
    nid += 1

    ks_id = str(nid)
    wf[ks_id] = {
        "class_type": "KSampler",
        "inputs": {
            "model": model_ref,
            "positive": [pos_id, 0],
            "negative": [neg_id, 0],
            "latent_image": [lat_id, 0],
            "seed": used_seed,
            "steps": used_steps,
            "cfg": used_cfg,
            "sampler_name": used_sampler,
            "scheduler": used_scheduler,
            "denoise": 1.0,
        },
    }
    nid += 1

    dec_id = str(nid)
    wf[dec_id] = {"class_type": "VAEDecode", "inputs": {"samples": [ks_id, 0], "vae": vae_ref}}
    nid += 1

    save_id = str(nid)
    wf[save_id] = {
        "class_type": "SaveImage",
        "inputs": {"images": [dec_id, 0], "filename_prefix": f"{folder}/txt2img"},
    }

    meta = {
        "mode": "txt2img",
        "model": model_name,
        "family": family,
        "prompt": positive,
        "full_prompt": final_pos,
        "negative": final_neg,
        "loras": loras or [],
        "width": w,
        "height": h,
        "steps": used_steps,
        "cfg": used_cfg,
        "sampler": used_sampler,
        "scheduler": used_scheduler,
        "seed": used_seed,
        "batch_size": bs,
        "folder": folder,
    }
    return wf, meta


def build_inpaint_workflow(
    *,
    image_filename: str,
    mask_filename: str,
    model_name: str = DEFAULT_MODEL,
    preset_id: str = "clothing",
    positive: str,
    negative: str = "",
    use_quality_tags: bool = True,
    loras: list[dict[str, Any]] | None = None,
    denoise: float | None = None,
    lllite_strength: float | None = None,
    lllite_end: float | None = None,
    steps: int | None = None,
    cfg: float | None = None,
    sampler: str | None = None,
    scheduler: str | None = None,
    seed: int | None = None,
    folder: str = "default",
    available_loras: list[str] | None = None,
    lllite_available: bool = False,
    lllite_name: str = DEFAULT_LLLITE_INPAINT,
    is_checkpoint: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    profile = infer_model_profile(model_name, is_checkpoint=is_checkpoint)
    family = profile["family"]
    preset = INPAINT_PRESETS.get(preset_id, INPAINT_PRESETS["custom"])

    final_pos, final_neg = compose_prompts(
        family,
        positive,
        negative,
        use_quality_tags,
        extra_pos_hint=preset.get("prompt_hint", ""),
        extra_neg_hint=preset.get("neg_hint", ""),
    )

    used_seed = _resolve_seed(seed)
    used_denoise = float(denoise if denoise is not None else preset["denoise"])
    used_steps = int(steps if steps is not None else profile["steps"])
    # Turbo models at lower denoise work slightly better with a few extra steps minimum
    if used_steps < 8:
        used_steps = 8
    used_cfg = float(cfg if cfg is not None else profile["cfg"])
    used_sampler = sampler or profile["sampler"]
    used_scheduler = scheduler or profile["scheduler"]
    used_lllite_str = float(lllite_strength if lllite_strength is not None else preset["lllite_strength"])
    used_lllite_end = float(lllite_end if lllite_end is not None else preset["lllite_end"])

    wf: dict[str, Any] = {}
    model_ref, clip_ref, vae_ref, nid = _add_model_stack(
        wf, profile, model_name, loras, available_loras
    )

    # Load source image and grayscale mask (white = inpaint, black = keep)
    img_id = str(nid)
    wf[img_id] = {"class_type": "LoadImage", "inputs": {"image": image_filename}}
    nid += 1

    mask_img_id = str(nid)
    wf[mask_img_id] = {"class_type": "LoadImage", "inputs": {"image": mask_filename}}
    nid += 1

    mask_id = str(nid)
    wf[mask_id] = {
        "class_type": "ImageToMask",
        "inputs": {"image": [mask_img_id, 0], "channel": "red"},
    }
    nid += 1

    use_lllite = family == "anima" and lllite_available and bool(lllite_name)
    if use_lllite:
        # Matches reference workflow (Image 1): Apply Anima ControlNet-LLLite + VAE Encode + SetLatentNoiseMask
        ll_id = str(nid)
        wf[ll_id] = {
            "class_type": "AnimaLLLiteApply_sdscripts",
            "inputs": {
                "model": model_ref,
                "lllite_name": lllite_name,
                "image": [img_id, 0],
                "mask": [mask_id, 0],
                "strength": used_lllite_str,
                "start_percent": 0.0,
                "end_percent": used_lllite_end,
                "preserve_wrapper": True,
            },
        }
        model_ref = [ll_id, 0]
        nid += 1
    else:
        # Smooth differential diffusion blending for non-Anima models or fallback
        dd_id = str(nid)
        wf[dd_id] = {
            "class_type": "DifferentialDiffusion",
            "inputs": {"model": model_ref, "strength": 1.0},
        }
        model_ref = [dd_id, 0]
        nid += 1

    pos_id = str(nid)
    wf[pos_id] = {"class_type": "CLIPTextEncode", "inputs": {"text": final_pos, "clip": clip_ref}}
    nid += 1

    neg_id = str(nid)
    wf[neg_id] = {"class_type": "CLIPTextEncode", "inputs": {"text": final_neg, "clip": clip_ref}}
    nid += 1

    enc_id = str(nid)
    wf[enc_id] = {"class_type": "VAEEncode", "inputs": {"pixels": [img_id, 0], "vae": vae_ref}}
    nid += 1

    snm_id = str(nid)
    wf[snm_id] = {
        "class_type": "SetLatentNoiseMask",
        "inputs": {"samples": [enc_id, 0], "mask": [mask_id, 0]},
    }
    nid += 1

    ks_id = str(nid)
    wf[ks_id] = {
        "class_type": "KSampler",
        "inputs": {
            "model": model_ref,
            "positive": [pos_id, 0],
            "negative": [neg_id, 0],
            "latent_image": [snm_id, 0],
            "seed": used_seed,
            "steps": used_steps,
            "cfg": used_cfg,
            "sampler_name": used_sampler,
            "scheduler": used_scheduler,
            "denoise": used_denoise,
        },
    }
    nid += 1

    dec_id = str(nid)
    wf[dec_id] = {"class_type": "VAEDecode", "inputs": {"samples": [ks_id, 0], "vae": vae_ref}}
    nid += 1

    save_id = str(nid)
    wf[save_id] = {
        "class_type": "SaveImage",
        "inputs": {"images": [dec_id, 0], "filename_prefix": f"{folder}/inpaint_{preset_id}"},
    }

    meta = {
        "mode": "inpaint",
        "preset": preset_id,
        "preset_label": preset["label"],
        "model": model_name,
        "family": family,
        "used_lllite": use_lllite,
        "lllite_name": lllite_name if use_lllite else None,
        "lllite_strength": used_lllite_str if use_lllite else None,
        "prompt": positive,
        "full_prompt": final_pos,
        "negative": final_neg,
        "loras": loras or [],
        "denoise": used_denoise,
        "steps": used_steps,
        "cfg": used_cfg,
        "sampler": used_sampler,
        "scheduler": used_scheduler,
        "seed": used_seed,
        "folder": folder,
    }
    return wf, meta


def build_upscale_workflow(
    *,
    image_filename: str,
    upscale_model: str = DEFAULT_UPSCALE_MODEL,
    target_scale: int = 2,
    folder: str = "default",
) -> tuple[dict[str, Any], dict[str, Any]]:
    wf: dict[str, Any] = {
        "1": {"class_type": "LoadImage", "inputs": {"image": image_filename}},
        "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": upscale_model}},
        "3": {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]},
        },
    }
    out_ref: list[Any] = ["3", 0]
    scale = 2 if int(target_scale) <= 2 else 4
    if scale == 2:
        wf["4"] = {
            "class_type": "ImageScaleBy",
            "inputs": {
                "image": out_ref,
                "upscale_method": "lanczos",
                "scale_by": 0.5,
            },
        }
        out_ref = ["4", 0]
    wf["5"] = {
        "class_type": "SaveImage",
        "inputs": {"images": out_ref, "filename_prefix": f"{folder}/upscale_{scale}x"},
    }
    meta = {
        "mode": "upscale",
        "upscale_model": upscale_model,
        "scale": scale,
        "folder": folder,
    }
    return wf, meta
