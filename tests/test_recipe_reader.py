import importlib
import json
import pathlib
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin


class RecipeReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        package = types.ModuleType('basement_image_test')
        package.__path__ = [str(pathlib.Path(__file__).parents[1] / 'py')]
        server = types.SimpleNamespace(PromptServer=types.SimpleNamespace(instance=types.SimpleNamespace(routes=types.SimpleNamespace(get=lambda _: lambda handler: handler))))
        with patch.dict(sys.modules, basement_image_test=package, server=server):
            cls.module = importlib.import_module('basement_image_test.recipe_reader')
            cls.save = importlib.import_module('basement_image_test.basementui_save')

    def normalize(self, record):
        return self.module.normalize_metadata(record, 64, 96)[0]

    def test_a1111_multiline_negative_and_zero_values(self):
        fields = self.normalize({'PNG:Parameters': 'cat <lora:folder/style:0.7>\nNegative prompt: bad\nvery bad\nSteps: 20, Sampler: Euler Karras, CFG scale: 0, Seed: 0, Model: folder/model.safetensors'})
        self.assertEqual(fields['prompt'], 'cat')
        self.assertEqual(fields['negative'], 'bad\nvery bad')
        self.assertEqual(fields['loras'], 'style x0.7')
        self.assertEqual(fields['model'], 'model.safetensors')
        self.assertEqual(fields['scheduler'], 'Karras')
        self.assertEqual(fields['seed'], '0')
        self.assertEqual(fields['cfg'], '0')

    def graph(self):
        return {
            '1': {'class_type': 'BasementLoader', 'inputs': {'diffusion_model_name': 'folder/model.safetensors', 'clip_name': 'qwen.safetensors', 'clip_type': 'krea2', 'vae_name': 'vae.safetensors'}},
            '2': {'class_type': 'Prompt (LoraManager)', 'inputs': {'text': 'a cat'}},
            '3': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['1', 1], 'text': ['2', 0]}},
            '4': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['1', 1], 'text': 'bad'}},
            '5': {'class_type': 'BasementLoraDealer', 'inputs': {'model': ['1', 0], 'loras': json.dumps([
                {'name': 'good.safetensors', 'strength': 0.7, 'active': True},
                {'name': 'off.safetensors', 'strength': 1, 'active': False},
            ])}},
            '6': {'class_type': 'KSamplerAdvanced', 'inputs': {'model': ['5', 0], 'positive': ['3', 0], 'negative': ['4', 0], 'noise_seed': 42, 'steps': ['9', 0], 'cfg': 1, 'sampler_name': 'euler', 'scheduler': 'simple'}},
            '7': {'class_type': 'VAEDecode', 'inputs': {'samples': ['6', 0], 'vae': ['1', 2]}},
            '8': {'class_type': 'PreviewImage', 'inputs': {'images': ['7', 0]}},
            '9': {'class_type': 'PrimitiveNode', 'inputs': {'value': 12}},
            '99': {'class_type': 'LoraLoader', 'inputs': {'lora_name': 'unrelated.safetensors', 'strength_model': 1}},
        }

    def test_comfy_follows_wires_and_only_reports_connected_active_loras(self):
        fields = self.normalize({'PNG:Prompt': json.dumps(self.graph())})
        self.assertEqual(fields['prompt'], 'a cat')
        self.assertEqual(fields['negative'], 'bad')
        self.assertEqual(fields['steps'], 12)
        self.assertEqual(fields['seed'], 42)
        self.assertEqual(fields['model'], 'model.safetensors')
        self.assertEqual(fields['loras'], 'good.safetensors x0.7')
        self.assertEqual(fields['base_model'], 'Krea2')

    def test_control_settings_preserve_paths_encoder_type_and_separate_lora_strengths(self):
        graph = self.graph()
        graph['5']['inputs']['loras'] = json.dumps([
            {'name': 'styles/art.safetensors', 'strength': 0.7, 'clipStrength': 0.2},
            {'name': 'disabled.safetensors', 'strength': 1, 'active': False},
        ])
        graph['6']['inputs'].update(add_noise='enable', start_at_step=2, end_at_step=12, return_with_leftover_noise='disable')
        fields = self.module._comfy_fields(graph, settings=True)
        self.assertEqual(fields['model'], 'folder/model.safetensors')
        self.assertEqual(fields['clip'], 'qwen.safetensors')
        self.assertEqual(fields['clip_type'], 'krea2')
        self.assertEqual(fields['start_at_step'], 2)
        self.assertEqual(fields['end_at_step'], 12)
        self.assertEqual(fields['lora_entries'], [{'name': 'styles/art.safetensors', 'strength': 0.7, 'clipStrength': 0.2, 'active': True}])

    def test_separate_decode_vae_is_read_from_the_saved_image_branch(self):
        graph = self.graph()
        del graph['1']['inputs']['vae_name']
        graph['10'] = {'class_type': 'VAELoader', 'inputs': {'vae_name': 'other/decoder.safetensors'}}
        graph['7']['inputs']['vae'] = ['10', 0]
        self.assertEqual(self.module._comfy_fields(graph, settings=True)['vae'], 'other/decoder.safetensors')

    def test_direct_viewer_image_reads_and_outputs_metadata_without_meta_info(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / 'recipe.png'
            info = PngImagePlugin.PngInfo()
            info.add_text('prompt', json.dumps(self.graph()))
            Image.new('RGB', (64, 96)).save(path, pnginfo=info)
            with patch.object(self.save.folder_paths, 'get_annotated_filepath', return_value=str(path)), \
                    patch.object(self.save.folder_paths, 'exists_annotated_filepath', return_value=True), \
                    patch.object(self.module.shutil, 'which', return_value=None), \
                    patch.object(self.module.Path, 'is_file', return_value=False):
                result = self.save.BasementUIMetaViewer().show(image='recipe.png')
            meta = json.loads(result['ui']['basementui_meta'][0])
            self.assertEqual(meta['fields']['model'], 'model.safetensors')
            self.assertEqual(meta['settings']['model'], 'folder/model.safetensors')

    def test_invoke_compact_metadata_and_schedule_translation(self):
        fields = self.normalize({'PNG:Invokeai_metadata': json.dumps({'positive_prompt': 'a dog', 'model': {'name': 'folder/flux', 'base': 'flux'}, 'loras': [{'model': {'name': 'folder/style'}, 'weight': 0.8}], 'scheduler': 'euler', 'sigma_schedule': 'simple', 'seed': 0})})
        self.assertEqual(fields['model'], 'flux')
        self.assertEqual(fields['base_model'], 'flux')
        self.assertEqual(fields['loras'], 'style x0.8')
        self.assertEqual(fields['sampler'], 'euler')
        self.assertEqual(fields['scheduler'], 'simple')
        self.assertEqual(fields['seed'], 0)

    def test_invoke_graph_and_legacy_explorer_slots(self):
        fields = self.normalize({'PNG:Invokeai_graph': json.dumps({'nodes': {'positive_prompt:1': {'value': 'old image'}, 'model:1': {'type': 'flux_model_loader', 'model': {'name': 'old_flux', 'base': 'flux'}}, 'lora_selector:1': {'lora': {'name': 'style'}, 'weight': 0.6}}}), 'XMP-dc:Rights': 'seed_50', 'XMP-dc:Creator': ['cfg_3.5'], 'XMP-xmp:CreatorTool': 'steps_25', 'XMP-dc:Subject': ['art', 'photo']})
        self.assertEqual(fields['prompt'], 'old image')
        self.assertEqual(fields['loras'], 'style x0.6')
        self.assertEqual(fields['seed'], '50')
        self.assertEqual(fields['cfg'], '3.5')
        self.assertEqual(fields['tags'], 'art; photo')

    def test_sdwebui_nested_json(self):
        fields = self.normalize({'PNG:Description': json.dumps({'meta': {'source': 'SD WebUI', 'positivePrompt': 'a bird', 'negativePrompt': 'blur', 'cfgscale': 2, 'ss_steps': 10, 'sampler': 'Euler Karras'}})})
        self.assertEqual(fields['prompt'], 'a bird')
        self.assertEqual(fields['negative'], 'blur')
        self.assertEqual(fields['steps'], 10)
        self.assertEqual(fields['scheduler'], 'Karras')

    def test_disabled_loras_do_not_return_from_stale_explorer_slots(self):
        graph = self.graph()
        graph['5']['inputs']['loras'] = json.dumps([{'name': 'off', 'active': False, 'strength': 1}])
        fields = self.normalize({'PNG:Prompt': json.dumps(graph), 'XMP-tiff:Make': 'old x1'})
        self.assertEqual(fields['loras'], '')

    def test_saved_recipe_wins_over_unexecuted_workflow_widgets(self):
        fields = self.normalize({'PNG:Parameters': 'saved prompt\nSteps: 4, Seed: 987, Model: saved_model, Lora: saved x0.5', 'PNG:Prompt': json.dumps(self.graph())})
        self.assertEqual(fields['prompt'], 'saved prompt')
        self.assertEqual(fields['model'], 'saved_model')
        self.assertEqual(fields['seed'], '987')
        self.assertEqual(fields['loras'], 'saved x0.5')

    def test_png_text_without_exiftool_and_unknown_metadata_in_raw_output(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / 'custom.png'
            info = PngImagePlugin.PngInfo()
            info.add_text('parameters', 'a cat\nSteps: 4, Seed: 0')
            info.add_text('custom_generation_variable', 'preserved')
            Image.new('RGB', (64, 96)).save(path, pnginfo=info)
            with patch.object(self.module.shutil, 'which', return_value=None), patch.dict(self.module.os.environ, LOCALAPPDATA=root):
                meta, raw = self.module.read_recipe(str(path))
            self.assertEqual(meta['fields']['prompt'], 'a cat')
            self.assertEqual(json.loads(raw)['custom_generation_variable'], 'preserved')

    def test_plain_image_stays_unknown_and_reader_does_not_modify_it(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / 'plain.png'
            Image.new('RGB', (64, 96)).save(path)
            before = path.read_bytes()
            meta, raw = self.module.read_recipe(str(path))
            self.assertEqual(meta['fields']['base_model'], 'N/A')
            self.assertEqual(meta['fields']['prompt'], 'N/A')
            self.assertEqual(meta['fields']['width'], '64')
            self.assertIsInstance(json.loads(raw), dict)
            self.assertEqual(path.read_bytes(), before)

    def test_missing_file_does_not_invoke_reader(self):
        with patch.object(self.module.folder_paths, 'exists_annotated_filepath', return_value=False), \
                patch.object(self.module, 'read_recipe') as read:
            with self.assertRaises(ValueError):
                self.module.viewer_image('missing.png')
            read.assert_not_called()

    def test_multiline_positive_prompt_is_preserved(self):
        fields = self.normalize({'parameters': 'one\ntwo\nSteps: 5, Seed: 0'})
        self.assertEqual(fields['prompt'], 'one\ntwo')
        self.assertEqual(fields['steps'], '5')

    def test_actual_png_webp_jpeg_and_viewer_connection(self):
        with tempfile.TemporaryDirectory() as root:
            info = PngImagePlugin.PngInfo()
            info.add_text('parameters', 'a fox\nSteps: 4, Seed: 0, Model: old_model, Base model: Flux, Lora: example x0.5')
            for extension in ('png', 'webp', 'jpg'):
                path = pathlib.Path(root) / ('example.' + extension)
                image = Image.new('RGB', (64, 96))
                kwargs = {'pnginfo': info} if extension == 'png' else {'exif': self.save._exif('a fox\nSteps: 4, Seed: 0, Model: old_model, Base model: Flux, Lora: example x0.5')}
                image.save(path, **kwargs)
                with patch.object(self.module.folder_paths, 'get_annotated_filepath', return_value=str(path)), \
                        patch.object(self.module.folder_paths, 'exists_annotated_filepath', return_value=True), \
                        patch.object(self.module.folder_paths, 'annotated_filepath', return_value=(path.name, root)):
                    output = self.module.viewer_image(path.name)
                self.assertEqual(output['preview']['images'][0]['filename'], path.name)
                meta = output['items'][0]
                self.assertEqual(meta['fields']['prompt'], 'a fox')
                self.assertEqual(meta['fields']['seed'], '0')
                self.assertEqual(meta['fields']['loras'], 'example x0.5')
                self.assertEqual(meta['fields']['base_model'], 'Flux')
                viewer = self.save.BasementUIMetaViewer()
                shown = viewer.show(output['items'])
                self.assertEqual(json.loads(shown['ui']['basementui_meta'][0])['fields']['prompt'], 'a fox')


if __name__ == '__main__':
    unittest.main()
