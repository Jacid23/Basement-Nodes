"""Multi-device loader with optional Krea 2 conditioning and latent dimensions."""

import folder_paths
from comfy_execution.graph_utils import GraphBuilder

from .basementui_compare import FALLBACK_PRESETS, _conditioner_presets
from .device_utils import cuda_device_guard, device_list


# Preserve the Utils selector's resolution buckets, including its portrait pairs.
RESOLUTIONS = {
    "1:1": (1024, 1024), "1:2": (704, 1408), "3:5": (768, 1280),
    "5:3": (1280, 768), "2:1": (1408, 704), "3:1": (1728, 576),
    "1:3": (576, 1728), "9:16": (768, 1344), "16:9": (1344, 768),
    "3:4": (896, 1152), "4:3": (1152, 896), "2:3": (832, 1216),
    "3:2": (1216, 832), "9:21": (640, 1536), "21:9": (1536, 640),
}
SCALES = {"1k": 1, "2k": 2, "4k": 4}
DIVISORS = {"none": 1, "8": 8, "16": 16}
WEIGHT_DTYPES = ["default", "fp8_e4m3fn", "fp8_e4m3fn_fast", "fp8_e5m2"]


def load_model_clip(diffusion_model_name, weight_dtype, diffusion_model_device,
                    clip_name, clip_type, clip_device):
    import nodes as core_nodes

    with cuda_device_guard(diffusion_model_device):
        (model,) = core_nodes.UNETLoader().load_unet(diffusion_model_name, weight_dtype)
    with cuda_device_guard(clip_device):
        (clip,) = core_nodes.CLIPLoader().load_clip(clip_name, clip_type)
    return model, clip


def load_vae(vae_name, vae_device):
    import nodes as core_nodes

    with cuda_device_guard(vae_device):
        (vae,) = core_nodes.VAELoader().load_vae(vae_name)
    return vae


def _settings(preset, aspect_ratio, size, divisible_by, batch_size):
    presets = _conditioner_presets()
    if preset is None:
        preset = "detail" if "detail" in presets else presets[0]
    if preset not in presets:
        raise ValueError("Choose an available Krea 2 conditioning preset.")
    if aspect_ratio not in RESOLUTIONS or size not in SCALES or divisible_by not in DIVISORS:
        raise ValueError("Choose a listed aspect ratio, size and divisor.")
    if type(batch_size) is not int or not 1 <= batch_size <= 4096:
        raise ValueError("Batch size must be a whole number between 1 and 4096.")
    scale, divisor = SCALES[size], DIVISORS[divisible_by]
    width, height = (side * scale // divisor * divisor for side in RESOLUTIONS[aspect_ratio])
    return preset, width, height, batch_size


class BasementLoader:
    NAME = "Basement Loader"
    CATEGORY = "Basement/Loaders"
    DESCRIPTION = ("Load a diffusion model, CLIP and VAE on separate devices. Connect width, height and "
                   "batch_size to a latent node. Only the preset output is specific to Krea 2.")
    RETURN_NAMES = ("MODEL", "CLIP", "VAE", "preset", "width", "height", "batch_size")
    RETURN_TYPES = ("MODEL", "CLIP", "VAE", FALLBACK_PRESETS, "INT", "INT", "INT")
    FUNCTION = "load_all"

    @classmethod
    def INPUT_TYPES(cls):
        import nodes as core_nodes

        devices = device_list()
        default_device = devices[1] if len(devices) > 1 else devices[0]
        clip_types = core_nodes.CLIPLoader.INPUT_TYPES()["required"]["type"][0]
        vae_names = core_nodes.VAELoader.vae_list(core_nodes.VAELoader)
        presets = _conditioner_presets()
        cls.RETURN_TYPES = ("MODEL", "CLIP", "VAE", presets, "INT", "INT", "INT")

        return {
            "required": {
                "diffusion_model_name": (folder_paths.get_filename_list("diffusion_models"),),
                "weight_dtype": (WEIGHT_DTYPES, {"advanced": True}),
                "diffusion_model_device": (devices, {"default": default_device}),
                "clip_name": (folder_paths.get_filename_list("text_encoders"),),
                "clip_type": (clip_types,),
                "clip_device": (devices, {"default": default_device}),
                "vae_name": (vae_names,),
                "vae_device": (devices, {"default": default_device}),
            },
            "optional": {
                "preset": (presets, {"default": "detail" if "detail" in presets else presets[0],
                                     "tooltip": "Krea 2 only. Connect preset to ConditioningKrea2Rebalance."}),
                "aspect_ratio": (list(RESOLUTIONS), {"default": "1:1"}),
                "size": (list(SCALES), {"default": "1k"}),
                "divisible_by": (list(DIVISORS), {"default": "none", "tooltip": "Round dimensions down to a multiple of this value."}),
                "batch_size": ("INT", {"default": 1, "min": 1, "max": 4096, "step": 1}),
            },
            "hidden": {"dynprompt": "DYNPROMPT"},
        }

    def load_all(
        self,
        diffusion_model_name, weight_dtype, diffusion_model_device,
        clip_name, clip_type, clip_device,
        vae_name, vae_device,
        preset=None, aspect_ratio="1:1", size="1k", divisible_by="none", batch_size=1,
        dynprompt=None,
    ):
        settings = _settings(preset, aspect_ratio, size, divisible_by, batch_size)
        # Give Comfy its own cache entry for the weights, independent of the five controls.
        # The child has only the original eight inputs and takes the direct path below.
        if dynprompt is not None and preset is not None:
            graph = GraphBuilder()
            loader = graph.node("BasementLoader", diffusion_model_name=diffusion_model_name,
                                weight_dtype=weight_dtype, diffusion_model_device=diffusion_model_device,
                                clip_name=clip_name, clip_type=clip_type, clip_device=clip_device,
                                vae_name=vae_name, vae_device=vae_device)
            return {"expand": graph.finalize(), "result": (loader.out(0), loader.out(1), loader.out(2), *settings)}

        model, clip = load_model_clip(diffusion_model_name, weight_dtype, diffusion_model_device,
                                      clip_name, clip_type, clip_device)
        return model, clip, load_vae(vae_name, vae_device), *settings
