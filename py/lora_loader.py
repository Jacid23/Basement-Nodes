import importlib

import nodes


def lora_manager_loader():
    loader = nodes.NODE_CLASS_MAPPINGS.get("Lora Loader (LoraManager)")
    if loader is None:
        raise RuntimeError("Basement LoRA Loader requires ComfyUI LoRA Manager to be installed and enabled.")
    return loader


class BasementLoraLoader:
    LORA_WIDGET = "BASEMENT_LORAS"
    CATEGORY = "Basement/Loaders"
    RETURN_TYPES = ("MODEL", "CLIP", "STRING", "STRING")
    RETURN_NAMES = ("MODEL", "CLIP", "trigger_words", "loaded_loras")
    FUNCTION = "load_loras"

    @classmethod
    def INPUT_TYPES(cls):
        loader = nodes.NODE_CLASS_MAPPINGS.get("Lora Loader (LoraManager)")
        if loader is not None:
            package = loader.__module__.rsplit('.', 2)[0]
            constants = importlib.import_module(f"{package}.utils.constants")
            constants.NODE_TYPES[cls.__name__] = constants.NODE_TYPES['Lora Loader (LoraManager)']
        return {
            "required": {
                "model": ("MODEL",),
                "loras": (cls.LORA_WIDGET, {}),
            },
            "optional": {
                "clip": ("CLIP",),
                "lora_stack": ("LORA_STACK",),
                "loaded_loras": ("STRING", {"forceInput": True, "tooltip": "Loaded list from the previous loader. Appended to this loader's output for metadata; these LoRAs are already applied to the incoming MODEL."}),
            },
        }

    @classmethod
    def VALIDATE_INPUTS(cls, loras=None):
        if loras == [] or loras == {"__value__": []}:
            return True
        return lora_manager_loader().VALIDATE_INPUTS(loras=loras)

    def load_loras(self, model, loras, clip=None, lora_stack=None, loaded_loras=""):
        if (not lora_stack and (loras == [] or loras == {"__value__": []})
                and "Lora Loader (LoraManager)" not in nodes.NODE_CLASS_MAPPINGS):
            return model, clip, "", loaded_loras or ""
        model, clip, trigger_words, current_loras = lora_manager_loader()().load_loras(
            model, "", loras, clip=clip, lora_stack=lora_stack
        )
        combined_loras = " ".join(text.strip() for text in (loaded_loras, current_loras) if text and text.strip())
        return model, clip, trigger_words, combined_loras


class BasementLoraDealer(BasementLoraLoader):
    LORA_WIDGET = "BASEMENT_DEALER"
