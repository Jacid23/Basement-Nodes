import importlib.util
import math
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


path = Path(__file__).resolve().parents[1] / "py/prompt_builder.py"
spec = importlib.util.spec_from_file_location("chain_tests.prompt_builder", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
builder = module.BasementPromptBuilder()


class PromptBuilderTests(unittest.TestCase):
    def test_character_wildcards_only_roll_the_selected_folder(self):
        items = [dict(field="custom", group=group, folder=group, text=group)
                 for group in ("Line 3 - Line 6/Characters/SFW", "Line 3 - Line 6/Characters/NSFW", "Hats")]
        source = types.SimpleNamespace(PROMPT_FIELDS=(), load_catalog=lambda: types.SimpleNamespace(items=items))
        with patch.dict(sys.modules, {"chain_tests": types.ModuleType("chain_tests"),
                                      "chain_tests.visual_selectors": source}):
            self.assertEqual(module._candidates('["custom",null]'), [items[2]])
            self.assertEqual(module._candidates('["custom","Line 3 - Line 6/Characters/SFW"]'), [items[0]])
            items.pop()
            with self.assertRaises(ValueError):
                module._candidates('["custom",null]')

    def test_incoming_caption_is_only_a_ui_draft(self):
        importer = module.BasementPresetImporter()
        self.assertEqual(importer.receive("A summer evening."),
                         {"ui": {"caption": ["A summer evening."]}, "result": ()})
        self.assertEqual(importer.receive()["ui"]["caption"], [""])

    def test_one_initial_socket_and_dynamic_strings(self):
        opts = builder.INPUT_TYPES()["optional"]
        self.assertEqual(set(opts), {"string_in", "wildcard", "strings_only"})
        # Comfy's legacy workflow migration strips forceInput indices.
        self.assertEqual(list(opts), ["wildcard", "strings_only", "string_in"])
        self.assertIn("string_in_32", opts)
        self.assertEqual(opts["string_in_2"], opts["string_in"])
        self.assertNotIn("string_in_0", opts)
        self.assertNotIn("string_in_01", opts)
        self.assertFalse(opts["strings_only"][1]["default"])
        self.assertEqual(opts["string_in"], ("STRING", {"forceInput": True}))
        self.assertEqual(opts["wildcard"][1]["default"], "")
        self.assertEqual(builder.RETURN_TYPES, ("STRING",))
        self.assertEqual(builder.RETURN_NAMES, ("string_out",))
        self.assertEqual(builder.compose("First", " - "), ("First",))

    def test_old_api_and_unknown_wire_keyword(self):
        compose = getattr(builder, builder.FUNCTION)
        self.assertEqual(compose(text="Second", string_in="First"), ("First. Second",))
        with self.assertRaises(TypeError):
            compose(text="Second", prompt="First")

    def test_socket_order_blanks_punctuation_and_optional_preset(self):
        args = dict(string_in_10="Ten", string_in_4=" ", string_in_2="Two!", string_in="One")
        self.assertEqual(builder.compose("End", **args), ("One. Two! Ten. End",))
        self.assertEqual(builder.compose("End", enabled=False, **args), ("One",))
        self.assertEqual(builder.compose("End", strings_only=True, wildcard="invalid", **args),
                         ("One. Two! Ten",))
        self.assertEqual(builder.IS_CHANGED(strings_only=True, wildcard="invalid"), "")
        result = builder.compose("End", separator=r"\n", unique_id="4", **args)
        self.assertEqual(result["result"], ("One\nTwo!\nTen\nEnd",))
        self.assertEqual(result["ui"]["strings"], [args])
        self.assertEqual(builder.compose("End", string_in_3="Three"), ("Three. End",))
        with self.assertRaises(TypeError):
            builder.compose("End", string_in_2=42)

    def test_preserves_every_incoming_character(self):
        for left in ("  ", "hello, ", "finished.\n", "word  ", "tone,", "ready!"):
            self.assertTrue(builder.compose("More", string_in=left)[0].startswith(left))

    def test_only_an_explicit_on_run_scope_randomizes(self):
        scope = '["location","Cafe"]'
        def card(group, field="location"):
            return dict(label=group, field=field, group=group, text="In the "+group, value=group)
        catalog = types.SimpleNamespace(items=[card("Cafe"),card("Park"),card("Cafe","lighting")])
        source = types.SimpleNamespace(PROMPT_FIELDS=("location","lighting"),load_catalog=lambda:catalog)
        with patch.dict(sys.modules, {"chain_tests":types.ModuleType("chain_tests"),
                                     "chain_tests.visual_selectors":source}):
            self.assertEqual(builder.IS_CHANGED(text="hello", separator=". ", string_in="a"), "")
            self.assertEqual(builder.IS_CHANGED(wildcard=scope, enabled=False),"")
            self.assertTrue(math.isnan(builder.IS_CHANGED(text="",wildcard=scope)))
            output = builder.compose("fixed", string_in="A person", wildcard=scope)
            self.assertEqual(output["result"], ("A person. In the Cafe",))
            self.assertEqual(output["ui"]["draw"][0], {**card("Cafe"),"wildcard":scope})
            self.assertEqual(builder.compose("fixed", string_in="Before ", wildcard=scope, enabled=False), ("Before ",))
            for bad in ("garbage", '["location","Closed"]', '["theme",null]', '["location",false]'):
                with self.assertRaises(ValueError):
                    builder.compose("fixed",wildcard=bad)

    def test_disabled_or_blank_does_not_change_the_input(self):
        for text, enabled in [("", True), ("   \n", True), ("unused", False)]:
            self.assertEqual(builder.compose(text, ". ", enabled, " Before\n"), (" Before\n",))
        self.assertEqual(builder.compose("unused", enabled=False), ("",))

    def test_shortcuts_and_literal_separators(self):
        for separator, expected in [
            (". ", ". "), (", ", ", "), ("", ""), (" ", " "), (" ⇢ ", " ⇢ "),
            (r"\n", "\n"), (r"\n\n", "\n\n"), ("\n", "\n"), (r"\\n", r"\n"), (r"\t", "\t"),
        ]:
            self.assertEqual(builder.compose("B", separator, True, "A"), ("A"+expected+"B",))
        self.assertEqual(builder.compose(r"C:\new", " | ", True, "水"), (r"水 | C:\new",))

    def test_existing_sentences_and_long_chain(self):
        self.assertEqual(builder.compose("Next", string_in="First."), ("First. Next",))
        self.assertEqual(builder.compose("Next", string_in="First!"), ("First! Next",))
        self.assertEqual(builder.compose("Next", ", ", string_in="First,"), ("First, Next",))
        prompt = ""
        for index in range(20):
            prompt, = builder.compose(str(index), " / ", index != 7, prompt)
        self.assertEqual(prompt, " / ".join(str(i) for i in range(20) if i != 7))
