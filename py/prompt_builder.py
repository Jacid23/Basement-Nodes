"""Join strings in socket order, then optionally append a local fragment."""

import json
import re
from secrets import choice


_EXTRA = re.compile(r"string_in_([2-9]|[1-9][0-9]+)\Z")


class _StringInputs(dict):
    """Advertise the first port, and type the numbered ports added by LiteGraph."""

    def __contains__(self, key):
        return super().__contains__(key) or isinstance(key, str) and bool(_EXTRA.fullmatch(key))

    def __missing__(self, key):
        if key in self:
            return self["string_in"]
        raise KeyError(key)


def _join(prompt, text, separator):
    if not text.strip():
        return prompt
    if not prompt.strip():
        return prompt + text
    # Decode line breaks without interpreting backslashes in the prompt itself.
    joiner = re.sub(r"\\([\\nt])", lambda m: {"n": "\n", "t": "\t", "\\": "\\"}[m[1]], separator)
    if joiner in (". ", ", "):
        # Library cards can already be complete sentences.
        if prompt[-1].isspace():
            joiner = ""
        elif prompt.endswith((".", ",", "!", "?", "…")):
            joiner = " "
        return prompt + joiner + text.lstrip()
    return prompt + joiner + text


def _candidates(wildcard):
    from .visual_selectors import PROMPT_FIELDS, load_catalog

    try:
        scope = json.loads(wildcard)
    except (TypeError, ValueError, RecursionError):
        scope = None
    if not (isinstance(scope, list) and len(scope) == 2 and scope[0] in (*PROMPT_FIELDS, "custom")
            and (scope[1] is None or isinstance(scope[1], str) and scope[1].strip())):
        raise ValueError("Choose a valid wildcard category or group in Basement Prompt Builder.")
    field, group = scope
    # A broad, saved Custom wildcard must never begin drawing from a new
    # numbered character folder. Only its exact group opts into those cards.
    pool = [i for i in load_catalog().items
            if i["field"] == field and (group is None or i["group"] == group)
            and not (group is None and field == "custom" and i.get("folder", "").startswith("Line "))]
    if not pool:
        raise ValueError(f"No presets in {group or field}. Choose another group or turn off Wildcard.")
    return pool


class BasementPromptBuilder:
    CATEGORY = "Basement/Prompt"
    FUNCTION = "compose"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("string_out",)
    DESCRIPTION = ("Connect strings from top to bottom. A new socket appears after each connection. "
                   "Strings only skips the preset and wildcard. Off passes through just the first input.")

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {"default": "", "multiline": True, "dynamicPrompts": False}),
                "separator": ("STRING", {"default": ". ", "dynamicPrompts": False,
                                         "tooltip": r"Between strings and before this preset. Use \n for a line or \n\n for a paragraph."}),
                "enabled": ("BOOLEAN", {"default": True}),
            },
            "optional": _StringInputs({
                "wildcard": ("STRING", {"default": "", "dynamicPrompts": False}),
                "strings_only": ("BOOLEAN", {"default": False}),
                # Keep sockets after stored widgets. Comfy's legacy migration can
                # drop the value at a forceInput index when a DOM widget is present.
                "string_in": ("STRING", {"forceInput": True}),
            }),
            "hidden": {"unique_id": "UNIQUE_ID"},
        }

    @classmethod
    def IS_CHANGED(cls, enabled=True, wildcard="", strings_only=False, **inputs):
        return float("nan") if enabled and wildcard and not strings_only else ""

    def compose(self, text="", separator=". ", enabled=True, string_in="", wildcard="",
                strings_only=False, unique_id=None, **extra):
        for name, value in extra.items():
            if not _EXTRA.fullmatch(name) or not isinstance(value, str):
                raise TypeError(f"Expected a numbered string input, got {name}.")
        output = string_in
        ui = {}
        if enabled:
            for name in sorted(extra, key=lambda key: int(key.rsplit("_", 1)[1])):
                output = _join(output, extra[name], separator)
            if not strings_only:
                if wildcard:
                    item = choice(_candidates(wildcard))
                    draw = {k: item[k] for k in ("field", "group", "value", "label", "text")}
                    draw["wildcard"] = wildcard
                    ui["draw"] = [draw]
                    text = draw["text"]
                output = _join(output, text, separator)
        # Runtime-only sources become previewable after a normal execution.
        if unique_id is not None:
            ui["strings"] = [{"string_in": string_in, **extra}]
        return {"ui": ui, "result": (output,)} if ui else (output,)


class BasementWildcardLever:
    CATEGORY = "Basement/Prompt"
    SEARCH_ALIASES = ["Slot machine", "Wildcard", "Roll presets"]
    DESCRIPTION = ("Pull to pick new presets for enabled Prompt Builders set to Lever on this graph. "
                   "No wires required. Does not queue a render.")
    RETURN_TYPES = ()
    FUNCTION = "idle"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    def idle(self):
        return ()


class BasementPresetImporter:
    CATEGORY = "Basement/Prompt"
    FUNCTION = "receive"
    OUTPUT_NODE = True
    RETURN_TYPES = ()
    DESCRIPTION = ("Browse a local folder in the browser. Connect optional caption text to use as a draft. "
                   "Only clicking Save on an image writes its comment.")

    @classmethod
    def INPUT_TYPES(cls):
        return {"optional": {"caption": ("STRING", {"forceInput": True})}}

    @classmethod
    def IS_CHANGED(cls, caption=""):
        # A draft may have been dismissed since the last run.
        return float("nan") if caption else ""

    def receive(self, caption=""):
        return {"ui": {"caption": [caption]}, "result": ()}
