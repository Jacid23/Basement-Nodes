import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import Mock, patch


class BasementLoraLoaderTests(unittest.TestCase):
    def setUp(self):
        self.delegate = Mock()
        self.delegate.VALIDATE_INPUTS.return_value = True
        self.delegate.return_value.load_loras.return_value = ('model-out', 'clip-out', 'words', 'loaded')
        loaders = {'Lora Loader (LoraManager)': self.delegate}
        self.nodes = types.SimpleNamespace(NODE_CLASS_MAPPINGS=loaders)
        spec = importlib.util.spec_from_file_location('basement_test_lora', pathlib.Path(__file__).parents[1] / 'py' / 'lora_loader.py')
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, nodes=self.nodes):
            spec.loader.exec_module(self.module)

    def test_schema_is_separate_and_model_interfaces_are_preserved(self):
        node = self.module.BasementLoraLoader
        constants = types.SimpleNamespace(NODE_TYPES={'Lora Loader (LoraManager)': 1})
        with patch.object(self.module.importlib, 'import_module', return_value=constants):
            self.assertEqual(node.INPUT_TYPES()['required']['loras'][0], 'BASEMENT_LORAS')
            loaded_input = node.INPUT_TYPES()['optional']['loaded_loras']
            self.assertEqual(loaded_input[0], 'STRING')
            self.assertTrue(loaded_input[1]['forceInput'])
        self.assertEqual(constants.NODE_TYPES['BasementLoraLoader'], 1)
        self.assertEqual(node.RETURN_TYPES, ('MODEL', 'CLIP', 'STRING', 'STRING'))

    def test_delegates_full_stack_without_mutating_disabled_or_zero_entries(self):
        entries = [{'name': 'off', 'active': False, 'strength': 0, 'clipStrength': 0}]
        result = self.module.BasementLoraLoader().load_loras('model', entries, 'clip', [('path', 1, 0)])
        self.assertEqual(result, ('model-out', 'clip-out', 'words', 'loaded'))
        self.delegate.return_value.load_loras.assert_called_once_with('model', '', entries, clip='clip', lora_stack=[('path', 1, 0)])
        self.assertIs(self.module.BasementLoraLoader.VALIDATE_INPUTS(entries), True)

    def test_missing_manager_reports_actionable_error(self):
        self.nodes.NODE_CLASS_MAPPINGS.clear()
        node = self.module.BasementLoraLoader()
        for empty in ([], {"__value__": []}):
            self.assertIs(node.VALIDATE_INPUTS(empty), True)
            self.assertEqual(node.load_loras('model', empty, 'clip', loaded_loras='earlier'), ('model', 'clip', '', 'earlier'))
        with self.assertRaisesRegex(RuntimeError, 'installed and enabled'):
            node.load_loras('model', [{'name': 'needed'}])
        with self.assertRaisesRegex(RuntimeError, 'installed and enabled'):
            node.load_loras('model', [], lora_stack=[('path', 1, 0)])

    def test_dealer_schema_and_loading_preserve_group_order_and_duplicate_applications(self):
        dealer = self.module.BasementLoraDealer
        constants = types.SimpleNamespace(NODE_TYPES={'Lora Loader (LoraManager)': 1})
        with patch.object(self.module.importlib, 'import_module', return_value=constants):
            self.assertEqual(dealer.INPUT_TYPES()['required']['loras'][0], 'BASEMENT_DEALER')
        self.assertEqual(constants.NODE_TYPES['BasementLoraDealer'], 1)
        entries = [{'name': 'same', 'group': 'helpers', 'active': True, 'strength': 0.7, 'clipStrength': 0},
                   {'name': 'same', 'group': 'body', 'active': True, 'strength': -0.2, 'clipStrength': 0},
                   {'name': 'off', 'group': 'body', 'active': False, 'strength': 1, 'clipStrength': 1}]
        result = dealer().load_loras('model', entries, 'clip', loaded_loras='<lora:earlier:1>')
        self.delegate.return_value.load_loras.assert_called_once_with('model', '', entries, clip='clip', lora_stack=None)
        self.assertEqual(result, ('model-out', 'clip-out', 'words', '<lora:earlier:1> loaded'))
        self.assertEqual(len(entries), 3)

    def test_chained_lists_accumulate_without_reapplying_upstream_loras(self):
        loader = self.module.BasementLoraLoader()
        self.delegate.return_value.load_loras.return_value = ('model-out', 'clip-out', '', '<lora:first:0.7:0>')
        first = loader.load_loras('model', [])
        self.delegate.return_value.load_loras.return_value = ('next-model', 'next-clip', '', '<lora:second:1>')
        second = loader.load_loras(first[0], [], first[1], loaded_loras=first[3])
        self.assertEqual(second[3], '<lora:first:0.7:0> <lora:second:1>')
        self.delegate.return_value.load_loras.assert_called_with('model-out', '', [], clip='clip-out', lora_stack=None)
        self.delegate.return_value.load_loras.return_value = ('next-model', 'next-clip', '', '')
        self.assertEqual(loader.load_loras(second[0], [], loaded_loras=second[3])[3], second[3])


if __name__ == '__main__':
    unittest.main()
