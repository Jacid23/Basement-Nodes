"""Two local reference images for Krea 2 stills, applied in denoised latent space."""

from functools import lru_cache
from math import isfinite

import torch
import torch.nn.functional as F


def _regions(boxes, width, height):
    """KJ outputs one list of pixel-space rectangles per frame, in drawing order."""
    if isinstance(boxes, (tuple, list)) and len(boxes) == 1:
        boxes = boxes[0]
    if not isinstance(boxes, (tuple, list)) or len(boxes) != 2:
        raise ValueError("Draw exactly two boxes on the layout canvas, first A and then B.")
    if not width or not height or width < 1 or height < 1:
        raise ValueError("Connect the layout canvas width and height.")
    result = []
    for label, box in zip("AB", boxes):
        try:
            x, y, w, h = (float(box[key]) for key in ("x", "y", "width", "height"))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Redraw box {label} using the layout canvas.") from exc
        if not all(map(isfinite, (x, y, w, h))) or w <= 0 or h <= 0:
            raise ValueError(f"Box {label} must have a positive width and height.")
        # Width and origin are rounded independently by the editor.
        if x < 0 or y < 0 or x + w > width + 1 or y + h > height + 1 or x >= width or y >= height:
            raise ValueError(f"Move box {label} inside the layout canvas.")
        result.append((x / width, y / height, min(1, (x + w) / width), min(1, (y + h) / height)))
    return result


def _frame(tensor, label):
    if tensor.ndim == 5 and tensor.shape[2] == 1:
        return tensor.squeeze(2)
    if tensor.ndim == 4:
        return tensor
    raise ValueError(f"{label} needs a single-frame Krea 2 latent, received {tuple(tensor.shape)}.")


def _encode(model, vae, image, label):
    if image is None or image.ndim != 4 or image.shape[0] != 1 or image.shape[-1] < 3:
        raise ValueError(f"Choose one still image for box {label} or switch off box references.")
    height, width = image.shape[1:3]
    if min(height, width) < 16:
        raise ValueError(f"Use a larger reference for box {label}, at least 16 pixels per side.")
    # Do all VAE work before the sampler starts, and bound memory for large uploads.
    scale = min(1, 1024 / max(width, height))
    size = tuple(max(16, round(n * scale / 16) * 16) for n in (height, width))
    pixels = image[..., :3]
    if size != (height, width):
        pixels = F.interpolate(pixels.movedim(-1, 1).float(), size=size, mode="bilinear",
                               align_corners=False, antialias=True).movedim(1, -1)
    encoded = vae.encode(pixels.contiguous())
    # Wan21 normalization has [1,16,1,1,1] parameters even for still images.
    if encoded.ndim == 4 and model.get_model_object("latent_format").latent_dimensions == 3:
        encoded = encoded.unsqueeze(2)
    if encoded.shape[1] != 16:
        raise ValueError(f"Box {label} needs the 16-channel Krea 2 VAE.")
    ref = _frame(model.model.process_latent_in(encoded), f"Box {label}")
    return ref.detach().to(device="cpu", dtype=torch.float32)


def _feather(length, fraction):
    distance = torch.arange(length, dtype=torch.float32) + 0.5
    edge = torch.minimum(distance, length - distance)
    t = (edge / max(0.5, length * fraction)).clamp(max=1)
    return t.square() * (3 - 2 * t)


def _guidance(regions, references, strength, end_sigma, feather):
    @lru_cache(maxsize=1)
    def layout(height, width):
        # Cache only CPU tensors. A cached Comfy model must not pin the sampling GPU.
        target = torch.zeros((1, 16, height, width), dtype=torch.float32)
        weight = torch.zeros((1, 1, height, width), dtype=torch.float32)
        for (x0, y0, x1, y1), ref in zip(regions, references):
            left, right = round(x0 * width), round(x1 * width)
            top, bottom = round(y0 * height), round(y1 * height)
            bw, bh = right - left, bottom - top
            if min(bw, bh) < 1:
                raise ValueError("Enlarge both boxes so each covers at least one latent pixel.")
            # Fit within the box without squashing the reference or cropping the subject.
            rh, rw = ref.shape[-2:]
            scale = min(bw / rw, bh / rh)
            h, w = max(1, round(rh * scale)), max(1, round(rw * scale))
            x, y = left + (bw - w) // 2, top + (bh - h) // 2
            patch = F.interpolate(ref, size=(h, w), mode="bilinear", align_corners=False)
            mask = _feather(h, feather)[:, None] * _feather(w, feather)[None, :]
            target[..., y:y+h, x:x+w] += patch * mask
            weight[..., y:y+h, x:x+w] += mask
        # Overlapping boxes share influence equally, independent of draw order.
        target /= weight.clamp(min=1e-8)
        return target, weight.clamp(max=1) * strength

    def post_cfg(args):
        denoised = args["denoised"]
        frame = _frame(denoised, "Box guidance")
        if frame.shape[1] != 16:
            raise ValueError("Box references require a Krea 2 model with 16 latent channels.")
        target, weight = layout(*frame.shape[-2:])
        sigma = torch.as_tensor(args["sigma"], device=frame.device).reshape(-1, 1, 1, 1)
        active = sigma >= end_sigma
        mixed = torch.lerp(frame, target.to(frame, non_blocking=True),
                           weight.to(frame, non_blocking=True) * active)
        return mixed.unsqueeze(2) if denoised.ndim == 5 else mixed

    return post_cfg


class BasementKrea2BoxReferences:
    CATEGORY = "Basement/Prompt"
    FUNCTION = "apply"
    RETURN_TYPES = ("MODEL",)
    DESCRIPTION = (
        "Guide two regions of a Krea 2 still with VAE-encoded references during early sampling. "
        "The first drawn box uses A and the second uses B. Reference proportions are preserved. "
        "This influences pose, layout and appearance, without guaranteeing a face match."
    )
    LAZY = ("reference_a", "reference_b", "vae", "bboxes", "canvas_width", "canvas_height")

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "model": ("MODEL",),
            "enabled": ("BOOLEAN", {"default": False}),
            "reference_a": ("IMAGE", {"lazy": True}),
            "reference_b": ("IMAGE", {"lazy": True}),
            "vae": ("VAE", {"lazy": True}),
            "bboxes": ("BOUNDING_BOX", {"lazy": True, "forceInput": True}),
            "canvas_width": ("INT", {"lazy": True, "forceInput": True}),
            "canvas_height": ("INT", {"lazy": True, "forceInput": True}),
            "strength": ("FLOAT", {"default": 0.32, "min": 0.0, "max": 1.0, "step": 0.01,
                                   "tooltip": "Amount of reference guidance per active step."}),
            "end_percent": ("FLOAT", {"default": 0.5, "min": 0.0, "max": 1.0, "step": 0.01,
                                      "tooltip": "Release the references partway through denoising."}),
            "feather": ("FLOAT", {"default": 0.1, "min": 0.0, "max": 0.5, "step": 0.01,
                                  "tooltip": "Fade the edge of each fitted reference by this fraction."}),
        }}

    def check_lazy_status(self, enabled, strength, end_percent, **inputs):
        if not enabled or strength <= 0 or end_percent <= 0:
            return []
        return [name for name in self.LAZY if inputs.get(name) is None]

    def apply(self, model, enabled=False, reference_a=None, reference_b=None, vae=None, bboxes=None,
              canvas_width=None, canvas_height=None, strength=0.32, end_percent=0.5, feather=0.1):
        if not enabled or strength <= 0 or end_percent <= 0:
            return (model,)
        regions = _regions(bboxes, canvas_width, canvas_height)
        references = [_encode(model, vae, image, label)
                      for image, label in zip((reference_a, reference_b), "AB")]
        cutoff = float(model.get_model_object("model_sampling").percent_to_sigma(end_percent))
        patched = model.clone()
        patched.set_model_sampler_post_cfg_function(_guidance(regions, references, strength, cutoff, feather))
        return (patched,)
