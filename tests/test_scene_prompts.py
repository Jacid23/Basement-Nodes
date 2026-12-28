import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1]))
package = types.ModuleType("scene_prompts_test")
package.__path__ = [str(ROOT / "py")]
with patch.dict(sys.modules, scene_prompts_test=package):
    scene = importlib.import_module("scene_prompts_test.scene_prompts")


def preset(name, lora="None", strength=1):
    return dict(preset_name=name, kind="character", description=name, lora_name=lora,
                strength_model=strength, strength_clip=strength, thumbnail="")


class SceneTests(unittest.TestCase):
    def test_lora_manager_extra_roots_populate_picker_validate_and_resolve(self):
        with tempfile.TemporaryDirectory() as directory:
            default = Path(directory) / "empty-default"
            primary = Path(directory) / "manager-primary"
            extra = Path(directory) / "training-extra"
            for root in (default, primary, extra):
                root.mkdir()
            (primary / "Character").mkdir()
            (primary / "Character" / "alice.safetensors").write_bytes(b"test")
            (extra / "bob.safetensors").write_bytes(b"test")
            class Loader:
                pass
            Loader.__module__ = "test_manager.py.nodes.lora_loader"
            config = types.SimpleNamespace(loras_roots=[str(primary)], extra_loras_roots=[str(extra)])
            loaders = {"Lora Loader (LoraManager)": Loader}
            registry = types.SimpleNamespace(NODE_CLASS_MAPPINGS=loaders)
            original_paths = scene.folder_paths.folder_names_and_paths.copy()
            try:
                with patch.dict(sys.modules, {"nodes": registry}), patch.object(scene.importlib, "import_module", return_value=types.SimpleNamespace(config=config)), patch.object(scene.folder_paths, "get_folder_paths", return_value=[str(default)]):
                    names = scene.lora_names()
                    alice = next(name for name in names if name.endswith("alice.safetensors"))
                    self.assertIn("bob.safetensors", names)
                    schema = scene.BasementScenePreset.define_schema()
                    combo = next(item for item in schema.inputs if item.id == "lora_name")
                    self.assertIn(alice, combo.options)
                    scene.validate_preset(preset("Alice", alice))
                    self.assertEqual(Path(scene.resolve_lora(alice)), primary / "Character" / "alice.safetensors")
                    result = scene.BasementSceneComposer.execute(character_a=preset("Bob", "bob.safetensors"),
                        pairing="matching rows", output_mode="all prompts in one run", index=0, prepend="", middle="", postpend="")
                    self.assertEqual(Path(result.result[1][0][0]), extra / "bob.safetensors")
                    self.assertEqual(scene.folder_paths.get_folder_paths("loras"), [str(default)])
            finally:
                scene.folder_paths.folder_names_and_paths.clear()
                scene.folder_paths.folder_names_and_paths.update(original_paths)
                scene.folder_paths.filename_list_cache.pop("basement_scene_loras", None)

    def compose(self, a=None, b=None, **kwargs):
        options = dict(pairing="matching rows", output_mode="all prompts in one run", index=0,
                       prepend="", middle="", postpend="")
        options.update(kwargs)
        return scene.compose_scene(a, b, **options)

    def test_order_and_matching_character_actions(self):
        prompts, stack, count = self.compose(["waves.", "sits."], ["smiles.", "walks."],
            shot=preset("Wide shot."), location=preset("At home."),
            character_a=preset("Alice", "alice.safetensors", .8), character_b=preset("Bob"),
            prepend="Start.", middle="Meanwhile,", postpend="End.")
        self.assertEqual(prompts[0].splitlines(), ["Start.", "Wide shot.", "At home.", "Alice", "waves.", "Meanwhile,", "Bob", "smiles.", "End."])
        self.assertIn("Alice\nsits.\nMeanwhile,\nBob\nwalks.", prompts[1])
        self.assertEqual(stack, [("alice.safetensors", .8, .8)])
        self.assertEqual(count, 2)

    def test_all_combinations_and_cycle_wrap(self):
        all_prompts, _, count = self.compose(["A1", "A2"], ["B1", "B2"], pairing="all combinations")
        self.assertEqual(all_prompts, ["A1\nB1", "A1\nB2", "A2\nB1", "A2\nB2"])
        one, _, _ = self.compose(["A1", "A2"], ["B1", "B2"], pairing="all combinations",
                                output_mode="cycle one per queued run", index=count + 2)
        self.assertEqual(one, ["A2\nB1"])

    def test_shared_action_and_empty_second_character(self):
        self.assertEqual(self.compose(["A1", "A2"], ["shared"])[0], ["A1\nshared", "A2\nshared"])
        self.assertEqual(self.compose(["A1", "A2"])[0], ["A1", "A2"])

    def test_mismatched_lists_do_not_silently_drop_prompts(self):
        with self.assertRaisesRegex(ValueError, "2 and 3"):
            self.compose(["a", "b"], ["c", "d", "e"])

    def test_multiline_actions(self):
        self.assertEqual(scene.parse_actions("first\nline\n---\nsecond\nline", "--- between prompts"),
                         ["first\nline", "second\nline"])
        self.assertEqual(scene.parse_actions("\n  first \n\nsecond\n", "one per line"), ["first", "second"])

    def test_live_preview_matches_execution_without_loading_loras(self):
        data = dict(pairing="matching rows", output_mode="all prompts in one run", index=0,
                    prepend="Start.", middle="Then", postpend="End.",
                    character_a=preset("Alice", "not-loaded.safetensors"),
                    actions_a={"actions": "waves\nsits", "separator": "one per line"},
                    actions_b={"actions": "smiles", "separator": "one per line"})
        with patch.object(scene, "resolve_lora", side_effect=AssertionError("Preview must not load or resolve model files")):
            preview = scene.preview_scene(data)
        expected = self.compose(["waves", "sits"], ["smiles"], prepend="Start.", middle="Then", postpend="End.",
                                character_a=data["character_a"])
        self.assertEqual(preview, {"prompts": expected[0], "count": expected[2]})
        data.update(output_mode="cycle one per queued run", index=3)
        self.assertEqual(scene.preview_scene(data)["prompts"], [expected[0][1]])

    def test_lighting_preset_composes_after_location_and_preserves_existing_socket_order(self):
        light = preset("Golden hour glow") | {"kind": "lighting"}
        self.assertEqual(scene.validate_preset(light)["kind"], "lighting")
        prompts, _, _ = self.compose(["waves"], ["smiles"], shot=preset("Eye level"), location=preset("Rooftop"),
                                     lighting=light, character_a=preset("Alice"), character_b=preset("Bob"))
        self.assertEqual(prompts[0].splitlines(), ["Eye level", "Rooftop", "Golden hour glow", "Alice", "waves", "Bob", "smiles"])
        sockets = [item.id for item in scene.BasementSceneComposer.define_schema().inputs if item.optional]
        self.assertEqual(sockets, ["shot", "location", "character_a", "character_b", "actions_a", "actions_b", "lighting"])

    def test_duplicate_lora_applied_once_and_strength_conflict_visible(self):
        _, stack, _ = self.compose(character_a=preset("A", "same"), character_b=preset("B", "same"))
        self.assertEqual(stack, [("same", 1, 1)])
        with self.assertRaisesRegex(ValueError, "different strengths"):
            self.compose(character_a=preset("A", "same"), character_b=preset("B", "same", .5))

    def test_switching_to_text_only_drops_previous_lora(self):
        self.assertEqual(len(self.compose(character_a=preset("A", "lora"))[1]), 1)
        self.assertEqual(self.compose(character_a=preset("B"))[1], [])

    def test_preset_save_roundtrip_and_case_insensitive_replacement(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(scene, "LIBRARY", Path(directory)):
            scene.save_preset(preset("Alice"))
            updated = preset("ALICE")
            updated["description"] = "Updated appearance"
            scene.save_preset(updated)
            self.assertEqual(len(scene.read_library()), 1)
            self.assertEqual(scene.read_library()[0]["description"], "Updated appearance")
            self.assertEqual(json.loads(json.dumps(updated)), updated)

    def test_thumbnail_and_lora_boundaries(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(scene.folder_paths, "get_input_directory", return_value=directory):
            bad = preset("A") | {"thumbnail": "../outside.png"}
            with self.assertRaisesRegex(ValueError, "inside"):
                scene.validate_preset(bad)
            good = preset("A") | {"thumbnail": "basement-scenes/a.png"}
            self.assertEqual(scene.validate_preset(good)["thumbnail"], good["thumbnail"])
        with patch.object(scene.folder_paths, "get_filename_list", return_value=[]):
            with self.assertRaisesRegex(ValueError, "LoRA not found"):
                scene.validate_preset(preset("A", "../../bad.safetensors"))

    def test_v3_schemas_and_output_list_contract(self):
        for node in [scene.BasementScenePreset, scene.BasementActionBatcher, scene.BasementSceneComposer]:
            node.INPUT_TYPES()
        schema = scene.BasementSceneComposer.define_schema()
        self.assertEqual([output.is_output_list for output in schema.outputs], [True, False, False])
        result = scene.BasementSceneComposer.execute(actions_a=["a", "b"], pairing="matching rows",
            output_mode="all prompts in one run", index=0, prepend="", middle="", postpend="")
        self.assertEqual(result.result, (["a", "b"], [], 2))
        self.assertEqual(result.ui["scene_preview"], ["a", "b"])

    def test_stack_resolves_exact_subfolder_before_lora_manager(self):
        with patch.object(scene, "lora_names", return_value=["subfolder/alice.safetensors"]), \
                patch.object(scene.folder_paths, "get_full_path_or_raise", return_value="S:/loras/subfolder/alice.safetensors") as resolve:
            result = scene.BasementSceneComposer.execute(character_a=preset("Alice", "subfolder/alice.safetensors"),
                pairing="matching rows", output_mode="all prompts in one run", index=0, prepend="", middle="", postpend="")
            resolve.assert_called_once_with("loras", "subfolder/alice.safetensors")
            self.assertEqual(result.result[1], [("S:/loras/subfolder/alice.safetensors", 1, 1)])

    def test_stack_rejects_unlisted_lora_before_lookup(self):
        with patch.object(scene, "lora_names", return_value=[]), \
                patch.object(scene.folder_paths, "get_full_path_or_raise") as resolve:
            with self.assertRaisesRegex(ValueError, "registered LoRA"):
                scene.resolve_lora("unlisted.safetensors")
            resolve.assert_not_called()

    def test_example_links_and_preview(self):
        workflow = json.loads((ROOT / "examples" / "scene-prompts.json").read_text(encoding="utf-8"))
        outputs = {}
        classes = {node.__name__: node for node in [scene.BasementScenePreset, scene.BasementActionBatcher, scene.BasementSceneComposer]}
        for node in workflow["nodes"]:
            cls = classes[node["type"]]
            # control_after_generate is a frontend widget, not an execution input.
            widget_values = iter(value for i, value in enumerate(node["widgets_values"]) if not (node["type"] == "BasementSceneComposer" and i == 3))
            inputs = {}
            linked = {item["name"]: item for item in node["inputs"]}
            for item in cls.define_schema().inputs:
                if item.id in linked:
                    link = next(link for link in workflow["links"] if link[0] == linked[item.id]["link"])
                    self.assertEqual(link[3], node["id"])
                    inputs[item.id] = outputs[link[1]][link[2]]
                elif not item.optional:
                    inputs[item.id] = next(widget_values)
            outputs[node["id"]] = cls.execute(**inputs).result
        self.assertEqual(len(outputs[7][0]), 3)
        self.assertIn("\nRobin,", outputs[7][0][0])
        self.assertEqual(outputs[7][1], [])


if __name__ == "__main__":
    unittest.main()
