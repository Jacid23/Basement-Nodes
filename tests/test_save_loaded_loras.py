import importlib
import pathlib
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image
from safetensors.numpy import save_file


class Pixels(np.ndarray):
    def cpu(self):
        return self

    def numpy(self):
        return np.asarray(self)


class SaveLoadedLorasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        package = types.ModuleType('basement_save_test')
        package.__path__ = [str(pathlib.Path(__file__).parents[1] / 'py')]
        folder_paths = types.SimpleNamespace(base_path=cls.enterClassContext(tempfile.TemporaryDirectory()),
                                             get_output_directory=tempfile.gettempdir,
                                             supported_pt_extensions={'.safetensors'})
        cls.enterClassContext(patch.dict(sys.modules, basement_save_test=package, folder_paths=folder_paths))
        cls.module = importlib.import_module('basement_save_test.basementui_save')

    def test_loaded_list_schema_and_connection_validation(self):
        node = self.module.BasementUISave
        schema = node.INPUT_TYPES()['optional']['loaded_loras']
        self.assertEqual(schema[0], 'STRING')
        self.assertTrue(schema[1]['forceInput'])
        self.assertIs(node.VALIDATE_INPUTS('Uncategorized', '.', {'images': 'IMAGE', 'loaded_loras': 'STRING'}), True)
        self.assertIn('expects STRING', node.VALIDATE_INPUTS('Uncategorized', '.', {'images': 'IMAGE', 'loaded_loras': 'MODEL'}))

    def test_switch_image_validation(self):
        node = self.module.BasementUISave
        self.assertIs(node.VALIDATE_INPUTS('Uncategorized', '.', {'images': 'COMFY_MATCHTYPE_V3'}), True)
        with self.assertRaisesRegex(ValueError, "IMAGE batch"):
            node().save(images={"samples": "invalid"})

    def test_saver_accepts_either_source_and_rejects_bad_connections(self):
        node = self.module.BasementUISave
        schema = node.INPUT_TYPES()
        for key, kind in [('latent', 'LATENT'), ('vae', 'VAE'), ('images', 'IMAGE')]:
            self.assertNotIn(key, schema['required'])
            self.assertEqual(schema['optional'][key][0], kind)
        for links in ({'images': 'IMAGE'}, {'latent': 'LATENT', 'vae': 'VAE'}):
            self.assertIs(node.VALIDATE_INPUTS('Uncategorized', '.', links), True)
        for links in ({}, {'latent': 'LATENT'}, {'vae': 'VAE'}):
            self.assertEqual(node.VALIDATE_INPUTS('Uncategorized', '.', links), node.SOURCE_REQUIRED)
            with self.assertRaisesRegex(ValueError, 'Connect images'):
                node().save(**links)
        self.assertIn('expects IMAGE', node.VALIDATE_INPUTS('Uncategorized', '.', {'images': 'LATENT'}))

    def test_direct_batch_saves_rgba_and_chains_without_a_vae_or_manager(self):
        node = self.module.BasementUISave()
        images = np.zeros((2, 3, 5, 4), dtype=np.float32).view(Pixels)
        images[0, :, :, 0] = 1
        images[1, :, :, 1] = 1
        images[..., 3] = 0.5
        with tempfile.TemporaryDirectory() as folder, patch.object(self.module, '_lora_manager', return_value=None), \
                patch.object(self.module, 'FINGERPRINT_DB', pathlib.Path(folder) / 'fingerprints.db'):
            result = node.save(images=images, save_folder=folder, category='Art', tags='demo')
            self.assertIsInstance(result[0], self.module.ExecutionBlocker)
            self.assertIsInstance(result[1], self.module.ExecutionBlocker)
            self.assertIs(result[2], images)
            self.assertEqual(len(result[3]), 2)
            self.assertEqual(len(set(result[4].splitlines())), 2)
            for index, item in enumerate(result[3]):
                self.assertTrue(item['name'].startswith('G2_'))
                self.assertEqual(item['fields']['width'], '5')
                self.assertEqual(item['fields']['height'], '3')
                with Image.open(item['files']['png']) as saved:
                    np.testing.assert_array_equal(np.asarray(saved), (images[index] * 255).astype(np.uint8))
            child = node.save(images=result[2], save_folder=folder, meta_info=result[3], filename_suffix='.copy')
            self.assertEqual(child[4].splitlines(), [name + '.copy' for name in result[4].splitlines()])
            self.assertEqual(child[5:], ('Art', 'png', 'Art\ndemo'))

    def test_direct_images_skip_decode_and_keep_pass_through_outputs(self):
        node = self.module.BasementUISave()
        latent, vae = {'samples': 'test'}, Mock()
        images = np.ones((1, 8, 512, 3), dtype=np.float32).view(Pixels)
        collector = Mock()
        collector.get_metadata.return_value = {}
        processor = Mock()
        processor.MetadataProcessor.extract_generation_params.return_value = {'prompt': 'test pattern'}
        manager = (collector, processor, types.SimpleNamespace(METADATA_CATEGORIES=[]))
        with tempfile.TemporaryDirectory() as folder, patch.object(self.module, '_lora_manager', return_value=manager):
            result = node.save(latent, vae, folder, 'Art', images=images, resize_longest='256', file_name='sample')
            vae.decode.assert_not_called()
            self.assertIs(result[0], latent)
            self.assertIs(result[1], vae)
            self.assertIs(result[2], images)
            with Image.open(result[3][0]['files']['png 256']) as saved:
                self.assertEqual(saved.size, (256, 4))
                self.assertIn('test pattern', saved.info['parameters'])

    def test_viewer_outputs_typed_fields_without_losing_large_seed(self):
        viewer = self.module.BasementUIMetaViewer()
        item = {'name': 'example', 'category': 'art', 'fields': {'prompt': 'a cat', 'negative': 'Not used', 'seed': '18446744073709551615', 'steps': '20', 'cfg': '1.5', 'width': '1024', 'loras': 'style x0.7'}, 'files': {'png': 'example.png'}}
        result = viewer.show([item])
        values = dict(zip(viewer.RETURN_NAMES, result['result']))
        self.assertEqual(values['prompt'], 'a cat')
        self.assertEqual(values['negative'], '')
        self.assertEqual(values['seed'], 18446744073709551615)
        self.assertEqual(values['steps'], 20)
        self.assertEqual(values['cfg'], 1.5)
        self.assertEqual(values['files'], 'png: example.png')
        self.assertEqual(values['loras'], 'style x0.7')
        self.assertIn('basementui_meta', result['ui'])

    def test_viewer_blocks_missing_or_invalid_numeric_outputs_only(self):
        viewer = self.module.BasementUIMetaViewer()
        result = viewer.show({'fields': {'prompt': 'valid prompt', 'steps': '20.5', 'seed': 'N/A', 'cfg': '1e9999'}})
        values = dict(zip(viewer.RETURN_NAMES, result['result']))
        for key in ('steps', 'seed', 'cfg', 'height'):
            self.assertIsInstance(values[key], self.module.ExecutionBlocker)
        self.assertEqual(values['prompt'], 'valid prompt')

    def test_viewer_batch_outputs_match_last_image(self):
        viewer = self.module.BasementUIMetaViewer()
        result = viewer.show([{'fields': {'prompt': 'first'}}, {'fields': {'prompt': 'last'}}])
        self.assertEqual(result['result'][0], 'last')
        self.assertEqual(len(result['ui']['basementui_meta']), 2)

    def test_png_metadata_uses_explicit_list_and_preserves_saver_chaining(self):
        collector = Mock()
        collector.get_metadata.return_value = {}
        processor = Mock()
        processor.MetadataProcessor.extract_generation_params.side_effect = lambda *_: {'loras': '<lora:auto:0.5>'}
        constants = types.SimpleNamespace(METADATA_CATEGORIES=[])
        latent = {'samples': 'test'}
        vae = Mock()
        vae.decode.return_value = np.zeros((1, 4, 4, 3), dtype=np.float32).view(Pixels)
        node = self.module.BasementUISave()
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(self.module, '_lora_manager', return_value=(collector, processor, constants)), \
                patch.object(self.module, 'FINGERPRINT_DB', pathlib.Path(folder) / 'fingerprints.db'):
            for supplied, expected in [(None, 'auto x0.5'), ('<lora:first:0.7> <lora:second:1>', 'first x0.7; second x1'), ('', 'N/A')]:
                with self.subTest(supplied=supplied):
                    result = node.save(latent, vae, folder, 'Uncategorized', loaded_loras=supplied)
                    parent = result[3][0]
                    self.assertTrue(parent['name'].startswith('G2_'))
                    self.assertEqual(parent['fields']['loras'], expected)
                    saved = pathlib.Path(next(iter(parent['files'].values())))
                    with Image.open(saved) as image:
                        if expected == 'N/A':
                            self.assertNotIn('Lora:', image.info['parameters'])
                        else:
                            self.assertIn(f'Lora: {expected}', image.info['parameters'])
                    child = node.save(latent, vae, folder, 'Uncategorized', meta_info=result[3], filename_suffix='.copy')
                    self.assertEqual(child[3][0]['fields']['loras'], expected)
                    self.assertEqual(child[3][0]['base'], parent['base'])

    def test_cached_unknown_is_ignored_but_known_variant_is_kept(self):
        manager = types.ModuleType('test_lora_manager')
        manager.__file__ = 'C:/nodes/comfyui-lora-manager/__init__.py'
        entry = {'file_name': 'renamed', 'base_model': 'Unknown'}
        scanner = types.SimpleNamespace(_cache=types.SimpleNamespace(raw_data=[entry]))
        registry = types.SimpleNamespace(get_service_sync=lambda _: scanner)
        with patch.dict(sys.modules, test_lora_manager=manager), \
                patch.object(self.module.importlib, 'import_module', return_value=types.SimpleNamespace(ServiceRegistry=registry)):
            self.assertIsNone(self.module._cached_base_model('folder/renamed.safetensors'))
            entry['base_model'] = 'Krea 2 Turbo'
            self.assertEqual(self.module._cached_base_model('folder/renamed.safetensors'), 'Krea 2 Turbo')

    def test_renamed_krea_header_is_written_to_saved_png_and_meta_info(self):
        collector = Mock()
        collector.get_metadata.return_value = {}
        processor = Mock()
        processor.MetadataProcessor.extract_generation_params.return_value = {'checkpoint': 'plain'}
        constants = types.SimpleNamespace(METADATA_CATEGORIES=[])
        graph = {'1': {'inputs': {'diffusion_model_name': 'plain.safetensors'}}, '2': {'inputs': {'model': ['1', 0]}}}
        vae = Mock()
        vae.decode.return_value = np.zeros((1, 4, 4, 3), dtype=np.float32).view(Pixels)
        with tempfile.TemporaryDirectory() as folder:
            model = pathlib.Path(folder) / 'plain.safetensors'
            save_file({'model.diffusion_model.txtfusion.projector.weight': np.zeros((1, 1), dtype=np.float32)}, str(model))
            with patch.object(self.module, '_lora_manager', return_value=(collector, processor, constants)), \
                    patch.object(self.module, '_cached_base_model', return_value=None), \
                    patch.object(self.module.folder_paths, 'get_folder_paths', return_value=[folder], create=True), \
                    patch.object(self.module.folder_paths, 'get_full_path', return_value=str(model), create=True):
                result = self.module.BasementUISave().save({'samples': 'test'}, vae, folder, 'Uncategorized', file_name='test', prompt=graph, id='2')
            item = result[3][0]
            self.assertEqual(item['fields']['base_model'], 'Krea 2')
            saved = pathlib.Path(next(iter(item['files'].values())))
            with Image.open(saved) as image:
                self.assertIn('Base model: Krea 2', image.info['parameters'])
        self.assertEqual(self.module._base_model('Krea2 plain'), 'Krea 2')
        self.assertEqual(self.module._base_model('flux1-krea-dev'), 'Flux')


if __name__ == '__main__':
    unittest.main()
