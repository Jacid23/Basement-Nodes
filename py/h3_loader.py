"""Multi-device loading, resolution and timing for MiniMax H3 video."""

import math

import folder_paths
from comfy_execution.graph_utils import GraphBuilder

from .device_utils import device_list
from .diffusion_clip_vae_loader import WEIGHT_DTYPES, load_model_clip, load_vae


ASPECT_RATIOS = {
    "1:1 (Square)": (1, 1),
    "2:3 (Portrait Photo)": (2, 3),
    "3:2 (Photo)": (3, 2),
    "3:4 (Portrait Standard)": (3, 4),
    "4:3 (Standard)": (4, 3),
    "9:16 (Portrait Widescreen)": (9, 16),
    "16:9 (Widescreen)": (16, 9),
    "21:9 (Ultrawide)": (21, 9),
}
DEFAULT_RATIO = "1:1 (Square)"
DEFAULT_MP = 0.4
DEFAULT_DURATION = 5.0
FPS = 24.0


def _file_input(names, *preferences):
    """Prefer H3 weights when available, retaining renamed files in the picker."""
    for pattern in preferences:
        for name in names:
            if pattern in name.lower().replace("-", "_"):
                return names, {"default": name}
    return (names,)


def _settings(aspect_ratio, megapixels, duration):
    if aspect_ratio not in ASPECT_RATIOS:
        raise ValueError("Choose a listed H3 aspect ratio.")
    if type(megapixels) not in (int, float) or not 0.1 <= megapixels <= 16.0:
        raise ValueError("Choose between 0.1 and 16 megapixels.")
    if type(duration) not in (int, float) or not 0.1 <= duration <= 15.0:
        raise ValueError("Choose a duration between 0.1 and 15 seconds.")

    # Match Comfy's Resolution Selector with its multiple locked to 32.
    w, h = ASPECT_RATIOS[aspect_ratio]
    scale = math.sqrt(megapixels * 1024 * 1024 / (w * h))
    width, height = (round(side * scale / 32) * 32 for side in (w, h))
    frames = max(5, round(duration * FPS))
    return width, height, frames + (5 - frames) % 17, FPS


class BasementH3Loader:
    NAME = "Basement H3 Loader"
    CATEGORY = "Basement/Loaders"
    DESCRIPTION = ("Load MiniMax H3 video weights and both VAEs on independently selected GPUs. "
                   "Connect width, height and length to H3 conditioning, and fps to Create Video.")
    RETURN_NAMES = ("MODEL", "CLIP", "VIDEO_VAE", "AUDIO_VAE", "width", "height", "length", "fps")
    RETURN_TYPES = ("MODEL", "CLIP", "VAE", "VAE", "INT", "INT", "INT", "FLOAT")
    FUNCTION = "load_all"

    @classmethod
    def INPUT_TYPES(cls):
        import nodes as core_nodes

        devices = [device for device in device_list() if device != "cpu"]
        primary = "cuda:0" if "cuda:0" in devices else "default"
        secondary = "cuda:1" if "cuda:1" in devices else primary
        models = folder_paths.get_filename_list("diffusion_models")
        encoders = folder_paths.get_filename_list("text_encoders")
        vaes = core_nodes.VAELoader.vae_list(core_nodes.VAELoader)
        return {
            "required": {
                "diffusion_model_name": _file_input(models, "h3_fl2va_pruned_int8_convrot", "h3_fl2va", "h3_ref2va"),
                "weight_dtype": (WEIGHT_DTYPES, {"advanced": True}),
                "diffusion_model_device": (devices, {"default": primary}),
                "clip_name": _file_input(encoders, "qwen3vl_32b_minimax_h3_nvfp4_awq", "qwen3vl_32b_minimax_h3"),
                "clip_device": (devices, {"default": secondary}),
                "video_vae_name": _file_input(vaes, "h3_video_vae_int8_convrot", "h3_video_vae"),
                "video_vae_device": (devices, {"default": secondary}),
                "audio_vae_name": _file_input(vaes, "h3_audio_vae_fp32", "h3_audio_vae"),
                "audio_vae_device": (devices, {"default": "default"}),
            },
            "optional": {
                "aspect_ratio": (list(ASPECT_RATIOS), {"default": DEFAULT_RATIO}),
                "megapixels": ("FLOAT", {"default": DEFAULT_MP, "min": 0.1, "max": 16.0, "step": 0.1,
                                         "tooltip": "Target area. Both dimensions round to the nearest multiple of 32."}),
                "duration": ("FLOAT", {"default": DEFAULT_DURATION, "min": 0.1, "max": 15.0, "step": 0.1,
                                       "tooltip": "Seconds at 24 fps. Frame count rounds up to 5, 22, 39, … (17k + 5)."}),
            },
            "hidden": {"dynprompt": "DYNPROMPT"},
        }

    def load_all(
        self,
        diffusion_model_name, weight_dtype, diffusion_model_device,
        clip_name, clip_device, video_vae_name, video_vae_device, audio_vae_name, audio_vae_device,
        aspect_ratio=None, megapixels=None, duration=None, dynprompt=None,
    ):
        import nodes as core_nodes

        if video_vae_name == audio_vae_name:
            raise ValueError("Select separate MiniMax H3 video and audio VAEs.")
        settings = _settings(DEFAULT_RATIO if aspect_ratio is None else aspect_ratio,
                             DEFAULT_MP if megapixels is None else megapixels,
                             DEFAULT_DURATION if duration is None else duration)
        # Only the weight inputs participate in the child node's cache key.
        if dynprompt is not None and any(v is not None for v in (aspect_ratio, megapixels, duration)):
            graph = GraphBuilder()
            loader = graph.node("BasementH3Loader", diffusion_model_name=diffusion_model_name,
                                weight_dtype=weight_dtype, diffusion_model_device=diffusion_model_device,
                                clip_name=clip_name, clip_device=clip_device,
                                video_vae_name=video_vae_name, video_vae_device=video_vae_device,
                                audio_vae_name=audio_vae_name, audio_vae_device=audio_vae_device)
            return {"expand": graph.finalize(), "result": (*(loader.out(i) for i in range(4)), *settings)}

        if "minimax" not in core_nodes.CLIPLoader.INPUT_TYPES()["required"]["type"][0]:
            raise RuntimeError("Update ComfyUI to a version with MiniMax H3 support.")
        model, clip = load_model_clip(diffusion_model_name, weight_dtype, diffusion_model_device,
                                      clip_name, "minimax", clip_device)
        video = load_vae(video_vae_name, video_vae_device)
        audio = load_vae(audio_vae_name, audio_vae_device)
        return model, clip, video, audio, *settings
