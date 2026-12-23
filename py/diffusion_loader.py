import torch
import folder_paths
import comfy.sd

from .device_utils import device_list, cuda_device_guard


class DiffusionThumbnailLoaderMultiGPU:
    NAME = "Basement Diffusion Loader (Thumbnails + GPU)"
    SEARCH_ALIASES = ["Diffusion Model Loader (Thumbnails + GPU)"]
    CATEGORY = "Basement/Loaders"

    @classmethod
    def INPUT_TYPES(cls):
        devices = device_list()
        default_device = devices[1] if len(devices) > 1 else devices[0]
        return {
            "required": {
                "diffusion_model_name": (folder_paths.get_filename_list("diffusion_models"),),
                "weight_dtype": (
                    ["default", "fp8_e4m3fn", "fp8_e4m3fn_fast", "fp8_e5m2"],
                    {"advanced": True},
                ),
                "device": (devices, {"default": default_device}),
            }
        }

    RETURN_TYPES = ("MODEL",)
    FUNCTION = "load_diffusion_model"

    def load_diffusion_model(self, diffusion_model_name, weight_dtype, device="default"):
        model_options = {}
        if weight_dtype == "fp8_e4m3fn":
            model_options["dtype"] = torch.float8_e4m3fn
        elif weight_dtype == "fp8_e4m3fn_fast":
            model_options["dtype"] = torch.float8_e4m3fn
            model_options["fp8_optimizations"] = True
        elif weight_dtype == "fp8_e5m2":
            model_options["dtype"] = torch.float8_e5m2

        model_path = folder_paths.get_full_path_or_raise("diffusion_models", diffusion_model_name)

        with cuda_device_guard(device):
            model = comfy.sd.load_diffusion_model(model_path, model_options=model_options)

        return (model,)
