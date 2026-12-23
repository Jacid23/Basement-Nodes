class BasementLivePreview:
    CATEGORY = "Basement/Preview"
    SEARCH_ALIASES = ["Basement Node ID Editor", "Node IDs", "Denoise"]
    DESCRIPTION = ("Denoise follows a sampler's live preview and progress. Node IDs lets you review and "
                   "renumber nodes in a workflow copy or API export. No wires required.")
    RETURN_TYPES = ()
    FUNCTION = "watch"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    def watch(self):
        return ()
