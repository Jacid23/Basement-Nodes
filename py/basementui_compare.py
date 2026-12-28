# BasementUI Compare Sheet: collects the images of a prompt-compare flow into
# one labelled contact sheet (lanes as rows, seeds as columns).
#
# Each queued run brings one image per lane for the current seed. The node
# saves them as "<label>__s<seed>.png" in its folder and rebuilds
# contact_sheet.png from every such file there, so queueing the flow six
# times with seeds 42..47 fills a 6-column grid. Its seed widget increments
# with the samplers' seeds (all start at 42, "increment").

import logging
import re

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

LANES = 6
DEFAULT_FOLDER = "Compare/compare"
SHEET_NAME = "contact_sheet.png"
CELL = re.compile(r"^(?P<label>.+)__s(?P<seed>-?\d+)\.png$")


def _safe(label):
    return re.sub(r'[<>:"/\\|?*\s]+', "_", label.strip()) or "lane"


def _font(size):
    for name in ("arialbd.ttf", "arial.ttf", "segoeui.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _to_pil(image):
    pixels = np.clip(255.0 * image.cpu().numpy(), 0, 255).astype(np.uint8)
    return Image.fromarray(pixels)


def build_sheet(folder, order, tile):
    """Contact sheet from every <label>__s<seed>.png in folder. `order` puts
    this run's lanes first, in lane order; other labels follow alphabetically."""
    from .safe_paths import child_path

    cells = {}
    for path in folder.glob("*.png"):
        match = CELL.fullmatch(path.name)
        if match:
            cell = child_path(folder, path.name)
            if cell.is_file():
                cells[(match["label"], int(match["seed"]))] = cell
    if not cells:
        return None
    labels = [label for label in order if any(key[0] == label for key in cells)]
    labels += sorted({key[0] for key in cells} - set(labels))
    seeds = sorted({key[1] for key in cells})
    head, side, pad = 44, 260, 8
    width = side + len(seeds) * (tile + pad) + pad
    height = head + len(labels) * (tile + pad) + pad
    sheet = Image.new("RGB", (width, height), (24, 24, 27))
    draw = ImageDraw.Draw(sheet)
    title_font, label_font = _font(22), _font(20)
    for column, seed in enumerate(seeds):
        x = side + pad + column * (tile + pad)
        draw.text((x + tile // 2, head // 2), f"seed {seed}", fill=(230, 230, 230), font=title_font, anchor="mm")
    for row, label in enumerate(labels):
        y = head + pad + row * (tile + pad)
        draw.multiline_text((12, y + tile // 2), label.replace("_", " "), fill=(245, 245, 245), font=label_font, anchor="lm")
        for column, seed in enumerate(seeds):
            path = cells.get((label, seed))
            x = side + pad + column * (tile + pad)
            if path is None:
                draw.rectangle((x, y, x + tile, y + tile), outline=(70, 70, 76))
                continue
            with Image.open(path, formats=("PNG",)) as picture:
                picture = picture.convert("RGB")
                picture.thumbnail((tile, tile), Image.LANCZOS)
                sheet.paste(picture, (x + (tile - picture.width) // 2, y + (tile - picture.height) // 2))
    return sheet


class BasementUICompareSheet:
    NAME = "BasementUI Compare Sheet"
    CATEGORY = "Basement/Save"
    DESCRIPTION = ("Collects a prompt-compare flow into one labelled contact sheet: lanes as rows, seeds as columns. "
                   "Keep its seed in step with the samplers (all start at 42, increment) and queue once per seed.")
    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("sheet",)
    FUNCTION = "collect"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        optional = {}
        for index in range(1, LANES + 1):
            optional[f"image_{index}"] = ("IMAGE", {"tooltip": f"Lane {index}'s image for this seed."})
        for index in range(1, LANES + 1):
            optional[f"label_{index}"] = ("STRING", {"default": f"Lane {index}", "tooltip": f"Row name for lane {index}."})
        return {
            "required": {
                "folder": ("STRING", {"default": DEFAULT_FOLDER, "tooltip": "A subfolder of ComfyUI output or a location in a server-configured output folder."}),
                "seed": ("INT", {"default": 42, "min": 0, "max": 0xFFFFFFFFFFFFFFFF, "control_after_generate": True,
                                 "tooltip": "The seed this run used: start at 42 with 'increment', like the samplers."}),
                "tile_px": ("INT", {"default": 384, "min": 128, "max": 1024, "step": 32, "tooltip": "Size of one cell on the sheet."}),
            },
            "optional": optional,
        }

    def collect(self, folder, seed, tile_px, **lanes):
        from .safe_paths import child_path, output_folder

        target = output_folder(folder)
        target.mkdir(parents=True, exist_ok=True)
        sheet_path = child_path(target, SHEET_NAME)
        order = []
        for index in range(1, LANES + 1):
            images = lanes.get(f"image_{index}")
            if images is None or len(images) == 0:
                continue
            label = _safe(lanes.get(f"label_{index}") or f"Lane {index}")
            order.append(label)
            _to_pil(images[0]).save(child_path(target, f"{label}__s{seed}.png"), compress_level=4)
        sheet = build_sheet(target, order, tile_px)
        if sheet is None:
            return {"ui": {"text": ["no lane images yet"]}, "result": (torch.zeros((1, 64, 64, 3)),)}
        sheet.save(sheet_path, compress_level=4)
        logger.info("[BasementUI Compare] %s updated (%d lanes this run, seed %d)", sheet_path, len(order), seed)
        tensor = torch.from_numpy(np.asarray(sheet).astype(np.float32) / 255.0)[None, ...]
        return {"ui": {"text": [SHEET_NAME]}, "result": (tensor,)}


# The conditioner presets (ConditioningKrea2Rebalance); read from the
# installed node when it is there, so a new preset shows up by itself.
FALLBACK_PRESETS = ["balanced", "detail", "subtle", "uniform", "custom"]
# KSamplerAdvanced's own option lists, in its order (ComfyUI compares lists).
ADD_NOISE = ["enable", "disable"]
LEFTOVER_NOISE = ["disable", "enable"]


def _conditioner_presets():
    try:
        import nodes  # pyright: ignore[reportMissingImports]
        rebalance = nodes.NODE_CLASS_MAPPINGS.get("ConditioningKrea2Rebalance")
        options = rebalance.INPUT_TYPES()["required"]["preset"][0] if rebalance else None
        return list(options) if isinstance(options, (list, tuple)) and options else FALLBACK_PRESETS
    except Exception:
        return FALLBACK_PRESETS


class BasementUIConditioningPreset:
    NAME = "BasementUI Conditioning Preset"
    CATEGORY = "Basement/Controls"
    DESCRIPTION = ("Krea 2 preset selector. Connect it to the preset input on Krea 2 Conditioning Control "
                   "(ConditioningKrea2Rebalance). The selector alone does not change conditioning.")
    # The conditioner's own option list as the output type: the frontend
    # sees a COMBO (Anything Everywhere routes it to COMBO inputs named
    # "preset"; a "*" output is never routed), and ComfyUI's link check
    # compares the lists. Refreshed whenever the node definition is read.
    RETURN_TYPES = (FALLBACK_PRESETS,)
    RETURN_NAMES = ("preset",)
    FUNCTION = "pick"

    @classmethod
    def INPUT_TYPES(cls):
        options = _conditioner_presets()
        cls.RETURN_TYPES = (options,)
        return {"required": {"preset": (options, {"default": "detail" if "detail" in options else options[0]})}}

    def pick(self, preset):
        return (preset,)


class BasementUISamplerControl:
    """Every sampler setting in one place, for all lanes / samplers of a flow.

    Outputs are named like the sampler inputs they feed, so they can be
    wired by hand or broadcast with Anything Everywhere ("match end of input
    names": `seed` also reaches KSamplerAdvanced's `noise_seed`)."""

    NAME = "BasementUI Sampler Control"
    CATEGORY = "Basement/Controls"
    DESCRIPTION = ("Share seed, steps, CFG, sampler, scheduler and step controls across KSampler and "
                   "KSampler Advanced nodes. Only the preset output targets Krea 2 Conditioning Control.")

    @classmethod
    def INPUT_TYPES(cls):
        import comfy.samplers  # pyright: ignore[reportMissingImports]
        presets = _conditioner_presets()
        cls.RETURN_TYPES = cls._types()
        return {
            "required": {
                "add_noise": (ADD_NOISE, {"default": "enable", "tooltip": "KSamplerAdvanced only."}),
                "seed": ("INT", {"default": 42, "min": 0, "max": 0xFFFFFFFFFFFFFFFF, "control_after_generate": True,
                                 "tooltip": "Feeds seed (KSampler) and noise_seed (KSamplerAdvanced)."}),
                "steps": ("INT", {"default": 6, "min": 1, "max": 10000}),
                "cfg": ("FLOAT", {"default": 0.9, "min": 0.0, "max": 100.0, "step": 0.05, "round": 0.01}),
                "sampler_name": (comfy.samplers.KSampler.SAMPLERS, {"default": "er_sde"}),
                "scheduler": (comfy.samplers.KSampler.SCHEDULERS, {"default": "sgm_uniform"}),
                "denoise": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 1.0, "step": 0.01, "tooltip": "KSampler only."}),
                "start_at_step": ("INT", {"default": 0, "min": 0, "max": 10000, "tooltip": "KSamplerAdvanced only."}),
                "end_at_step": ("INT", {"default": 10000, "min": 0, "max": 10000, "tooltip": "KSamplerAdvanced only."}),
                "return_with_leftover_noise": (LEFTOVER_NOISE, {"default": "disable", "tooltip": "KSamplerAdvanced only."}),
                "preset": (presets, {"default": "detail" if "detail" in presets else presets[0],
                                     "tooltip": "Krea 2 Conditioning Control preset. Leave this output disconnected for other models."}),
            },
        }

    @classmethod
    def _types(cls):
        import comfy.samplers  # pyright: ignore[reportMissingImports]
        return (ADD_NOISE, "INT", "INT", "FLOAT", comfy.samplers.KSampler.SAMPLERS, comfy.samplers.KSampler.SCHEDULERS, "FLOAT",
                "INT", "INT", LEFTOVER_NOISE, _conditioner_presets())

    # Named like the sampler inputs they feed (Anything Everywhere matches names).
    RETURN_NAMES = ("add_noise", "seed", "steps", "cfg", "sampler_name", "scheduler", "denoise",
                    "start_at_step", "end_at_step", "return_with_leftover_noise", "preset")
    FUNCTION = "control"

    def control(self, add_noise, seed, steps, cfg, sampler_name, scheduler, denoise, start_at_step, end_at_step,
                return_with_leftover_noise, preset):
        return (add_noise, seed, steps, cfg, sampler_name, scheduler, denoise, start_at_step, end_at_step,
                return_with_leftover_noise, preset)


try:
    BasementUISamplerControl.RETURN_TYPES = BasementUISamplerControl._types()
except Exception:  # outside ComfyUI (tests): plain names
    BasementUISamplerControl.RETURN_TYPES = (ADD_NOISE, "INT", "INT", "FLOAT", "COMBO", "COMBO", "FLOAT", "INT", "INT", LEFTOVER_NOISE, FALLBACK_PRESETS)
