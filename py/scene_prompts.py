"""Reusable scene ingredients and paired action prompts. No model state is held here."""

import hashlib
import importlib
import json
import math
import os
import re
import tempfile
import sys
from pathlib import Path

import folder_paths
from comfy_api.latest import io
from .safe_paths import child_path

LIBRARY = Path(__file__).resolve().parent.parent / "presets" / "scenes"
Ingredient = io.Custom("BASEMENT_SCENE_PRESET")
Actions = io.Custom("BASEMENT_ACTIONS")
LoraStack = io.Custom("LORA_STACK")


def lora_category():
    """Use the same roots as the loader without changing ComfyUI's global library."""
    registry = sys.modules.get("nodes")
    loader = registry.NODE_CLASS_MAPPINGS.get("Lora Loader (LoraManager)") if registry else None
    if loader is None:
        return "loras"
    package = loader.__module__.rsplit(".", 2)[0]
    config = importlib.import_module(f"{package}.config").config
    roots = list(folder_paths.get_folder_paths("loras"))
    for root in list(config.loras_roots or []) + list(config.extra_loras_roots or []):
        if root not in roots:
            roots.append(root)
    category = "basement_scene_loras"
    registered = (roots, folder_paths.supported_pt_extensions)
    if folder_paths.folder_names_and_paths.get(category) != registered:
        folder_paths.folder_names_and_paths[category] = registered
        folder_paths.filename_list_cache.pop(category, None)
    return category


def lora_names():
    return folder_paths.get_filename_list(lora_category())


def resolve_lora(name):
    if name not in lora_names():
        raise ValueError("Choose a registered LoRA.")
    return folder_paths.get_full_path_or_raise(lora_category(), name)


def validate_preset(data):
    name = str(data.get("preset_name", "")).strip()
    if not name or len(name) > 120:
        raise ValueError("Give the preset a name (1–120 characters).")
    category = data.get("kind", "character")
    if category not in ("character", "location", "shot", "lighting"):
        raise ValueError("Choose character, location, shot, or lighting.")
    lora = data.get("lora_name", "None")
    if lora != "None" and lora not in lora_names():
        raise ValueError(f"LoRA not found: {lora}")
    strengths = [float(data.get(key, 1)) for key in ("strength_model", "strength_clip")]
    if not all(math.isfinite(value) for value in strengths):
        raise ValueError("LoRA strengths must be finite numbers.")
    thumbnail = str(data.get("thumbnail", ""))
    if thumbnail:
        try:
            path = child_path(folder_paths.get_input_directory(), thumbnail)
            if path.suffix.lower() not in (".png", ".jpeg", ".jpg", ".webp", ".gif"):
                raise ValueError
        except ValueError:
            raise ValueError("Use an image inside ComfyUI's input folder.") from None
    return dict(preset_name=name, kind=category, description=str(data.get("description", "")),
                lora_name=lora, strength_model=strengths[0], strength_clip=strengths[1], thumbnail=thumbnail)


def preset_id(data):
    return hashlib.sha256(f"{data['kind']}:{data['preset_name'].casefold()}".encode()).hexdigest()[:24]


def save_preset(data):
    data = validate_preset(data)
    LIBRARY.mkdir(parents=True, exist_ok=True)
    destination = child_path(LIBRARY, preset_id(data) + ".json")
    fd, temporary = tempfile.mkstemp(dir=LIBRARY, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return data


def read_library():
    items = []
    for path in sorted(LIBRARY.glob("*.json")):
        try:
            data = json.loads(child_path(LIBRARY, path.name).read_text(encoding="utf-8"))
            if isinstance(data, dict):
                items.append(data)
        except (OSError, ValueError):
            continue
    return items


def parse_actions(text, separator):
    entries = text.splitlines() if separator == "one per line" else re.split(r"(?m)^\s*---\s*$", text)
    return [part.strip() for part in entries if part.strip()] or [""]


def compose_scene(actions_a, actions_b, pairing, output_mode, index, prepend, middle, postpend,
                  shot=None, location=None, character_a=None, character_b=None, lighting=None):
    a, b = actions_a or [""], actions_b or [""]
    if pairing == "matching rows":
        if len(a) != len(b) and len(a) != 1 and len(b) != 1:
            raise ValueError(f"Action lists have {len(a)} and {len(b)} entries. Use equal lengths, one shared entry, or 'all combinations'.")
        count = max(len(a), len(b))
        pair_at = lambda i: (a[i % len(a)], b[i % len(b)])
    else:
        count = len(a) * len(b)
        pair_at = lambda i: (a[i // len(b)], b[i % len(b)])
    selected = [index % count] if output_mode == "cycle one per queued run" else range(count)
    def description(preset):
        return preset.get("description", "") if preset else ""
    prompts = []
    for row in selected:
        action_a, action_b = pair_at(row)
        pieces = [prepend, description(shot), description(location), description(lighting), description(character_a),
                  action_a, middle, description(character_b), action_b, postpend]
        prompts.append("\n".join(part.strip() for part in pieces if part and part.strip()))
    stack, seen = [], {}
    for preset in (shot, location, lighting, character_a, character_b):
        if not preset or preset["lora_name"] == "None":
            continue
        entry = (preset["lora_name"], preset["strength_model"], preset["strength_clip"])
        if entry[0] in seen:
            if seen[entry[0]] != entry:
                raise ValueError(f"{entry[0]} is selected with different strengths. Use the same strengths for a shared LoRA.")
            continue
        seen[entry[0]] = entry
        stack.append(entry)
    return prompts, stack, count


def preview_scene(data):
    """Use the execution composer, without resolving or loading model files."""
    options = {name: data[name] for name in ("pairing", "output_mode", "index", "prepend", "middle", "postpend")}
    for name in ("shot", "location", "character_a", "character_b", "lighting"):
        options[name] = data.get(name)
    actions = []
    for name in ("actions_a", "actions_b"):
        batcher = data.get(name) or {}
        actions.append(parse_actions(batcher.get("actions", ""), batcher.get("separator", "one per line")))
    prompts, _, count = compose_scene(*actions, **options)
    return {"prompts": prompts, "count": count}


class BasementScenePreset(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="BasementScenePreset", display_name="Basement Scene Preset", category="Basement/Scene",
            is_deprecated=os.environ.get("BASEMENT_LEGACY_NODES") != "1",
            description="Pick or save a character, location, camera shot, or lighting. The description, thumbnail and optional LoRA travel together.",
            inputs=[io.Combo.Input("kind", options=["character", "location", "shot", "lighting"]),
                    io.String.Input("preset_name", default="New character"),
                    io.String.Input("description", default="", multiline=True),
                    io.Combo.Input("lora_name", options=["None"] + lora_names()),
                    io.Float.Input("strength_model", default=1, min=-10, max=10, step=0.05),
                    io.Float.Input("strength_clip", default=1, min=-10, max=10, step=0.05),
                    io.String.Input("thumbnail", default="", tooltip="Path relative to ComfyUI/input. Use Upload thumbnail below.")],
            outputs=[Ingredient.Output(display_name="preset")])

    @classmethod
    def execute(cls, **kwargs):
        return io.NodeOutput(validate_preset(kwargs))


class BasementActionBatcher(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="BasementActionBatcher", display_name="Basement Action Batcher", category="Basement/Scene",
            is_deprecated=os.environ.get("BASEMENT_LEGACY_NODES") != "1",
            description="Use one for each character. Blank entries are skipped. For multi-line actions, separate entries with a line containing ---.",
            inputs=[io.Combo.Input("separator", options=["one per line", "--- between prompts"]),
                    io.String.Input("actions", default="", multiline=True)],
            outputs=[Actions.Output(display_name="actions")])

    @classmethod
    def execute(cls, actions, separator):
        return io.NodeOutput(parse_actions(actions, separator))


class BasementSceneComposer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="BasementSceneComposer", display_name="Basement Scene Composer", category="Basement/Scene",
            is_deprecated=os.environ.get("BASEMENT_LEGACY_NODES") != "1",
            is_output_node=True,
            description="Shot → location → character A → action A → middle → character B → action B. Connect lora_stack to a Basement LoRA Loader fed by the base MODEL, and prompt to your text encoder. Keep latent batch size 1.",
            inputs=[io.Combo.Input("pairing", options=["matching rows", "all combinations"]),
                    io.Combo.Input("output_mode", options=["all prompts in one run", "cycle one per queued run"]),
                    io.Int.Input("index", default=0, min=0, max=2147483647, control_after_generate=True,
                                 tooltip="Cycle mode: set control_after_generate to increment; queue N runs. Index wraps at the end."),
                    io.String.Input("prepend", default="", multiline=True),
                    io.String.Input("middle", default="", multiline=True),
                    io.String.Input("postpend", default="", multiline=True),
                    Ingredient.Input("shot", display_name="camera", optional=True), Ingredient.Input("location", optional=True),
                    Ingredient.Input("character_a", display_name="character 1", optional=True), Ingredient.Input("character_b", display_name="character 2", optional=True),
                    Actions.Input("actions_a", display_name="character 1 actions", optional=True), Actions.Input("actions_b", display_name="character 2 actions", optional=True),
                    Ingredient.Input("lighting", optional=True)],
            outputs=[io.String.Output(display_name="prompt", is_output_list=True),
                     LoraStack.Output(display_name="lora_stack"), io.Int.Output(display_name="total_prompts")])

    @classmethod
    def execute(cls, actions_a=None, actions_b=None, **kwargs):
        prompts, stack, count = compose_scene(actions_a, actions_b, **kwargs)
        # LoRA Manager otherwise resolves relative paths by basename, which can
        # select a different file when two subfolders contain the same name.
        stack = [(resolve_lora(name), model_strength, clip_strength)
                 for name, model_strength, clip_strength in stack]
        return io.NodeOutput(prompts, stack, count, ui={"scene_preview": prompts, "scene_count": [count]})


def register_routes():
    from aiohttp import web
    from server import PromptServer
    from .scene_cards import _local

    @PromptServer.instance.routes.post("/basement/scene-preview")
    async def scene_preview(request):
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Expected scene fields.")
            return web.json_response(preview_scene(data))
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            return web.json_response({"error": str(error)}, status=400)

    @PromptServer.instance.routes.get("/basement/scene-presets")
    async def get_presets(request):
        return web.json_response(read_library(), headers={"Cache-Control": "no-store"})

    @PromptServer.instance.routes.post("/basement/scene-presets")
    async def put_preset(request):
        if not _local(request):
            return web.json_response({"error": "Save presets from localhost."}, status=403)
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Expected preset fields.")
            return web.json_response(save_preset(data))
        except OSError:
            return web.json_response({"error": "Unable to save the preset."}, status=400)
        except (ValueError, TypeError) as error:
            return web.json_response({"error": str(error)}, status=400)
