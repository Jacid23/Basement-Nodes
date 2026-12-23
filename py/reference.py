"""An upload slot that can stay empty on a lazy, disabled path."""

from nodes import LoadImage


class BasementReference(LoadImage):
    CATEGORY = "Basement/Prompt"
    DESCRIPTION = "Choose or drop one image here before enabling this reference path."
    SEARCH_ALIASES = ["optional reference", "upload image"]
    EMPTY = ""

    @classmethod
    def INPUT_TYPES(cls):
        options = super().INPUT_TYPES()["required"]["image"][0]
        return {"required": {"image": ([cls.EMPTY, *options], {"image_upload": True, "default": cls.EMPTY})}}

    @classmethod
    def IS_CHANGED(cls, image):
        if not image:
            return cls.EMPTY
        return super().IS_CHANGED(image)

    @classmethod
    def VALIDATE_INPUTS(cls, image):
        # Comfy validates all branches, even when a lazy switch won't execute one.
        return True if image == cls.EMPTY else super().VALIDATE_INPUTS(image)

    def load_image(self, image):
        if not image:
            raise ValueError("Drop a reference image on this node or turn its switch off.")
        return super().load_image(image)
