import importlib.util
import pathlib
import tempfile
import unittest


def load_module():
    spec = importlib.util.spec_from_file_location('story_loader_test', pathlib.Path(__file__).parents[1] / 'py' / 'story_loader.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STORY = """# Test Story

### 1. First Shot
**Aspect ratio:** 16:9 (2048 × 1152)
> Opening paragraph,
> continued on a second line.
>
> Expression: big grin.
>
> Style: test style.

### 2. Second Shot
**Aspect ratio:** 21:9 (2048 × 880)
> Only paragraph.
"""


class StoryLoaderTests(unittest.TestCase):
    def setUp(self):
        self.module = load_module()
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.module.STORY_DIR = self.folder
        pathlib.Path(self.folder, '01 - Test Story.md').write_text(STORY, encoding='utf-8')
        pathlib.Path(self.folder, '_TEMPLATE - Story.md').write_text(STORY, encoding='utf-8')
        pathlib.Path(self.folder, 'prompting.md').write_text('notes', encoding='utf-8')

    def run_story(self, run, batch_size=4, shots=''):
        return self.module.BasementStoryLoader().load('01 - Test Story.md', batch_size, shots, run)

    def test_lists_only_numbered_story_files(self):
        self.assertEqual(self.module.story_files(self.folder), ['01 - Test Story.md'])

    def test_joins_paragraphs_with_blank_lines(self):
        prompt, ratio, batch, name, number, _ = self.run_story(0)
        self.assertEqual(prompt, 'Opening paragraph, continued on a second line.\n\nExpression: big grin.\n\nStyle: test style.')
        self.assertEqual((ratio, batch, name, number), ('16:9', 4, 'Test Story 01 First Shot', 1))

    def test_one_run_per_shot_then_wrap(self):
        numbers = [self.run_story(run)[4] for run in range(3)]
        self.assertEqual(numbers, [1, 2, 1])

    def test_load_shots_counts_what_one_queue_press_needs(self):
        self.assertEqual(len(self.module.load_shots('01 - Test Story.md', '', self.folder)), 2)
        self.assertEqual([s['number'] for s in self.module.load_shots('01 - Test Story.md', '2', self.folder)], [2])
        with self.assertRaises(FileNotFoundError):
            self.module.load_shots('99 - Missing.md', '', self.folder)

    def test_run_widget_has_no_auto_control(self):
        run = self.module.BasementStoryLoader.INPUT_TYPES()['required']['run'][1]
        self.assertNotIn('control_after_generate', run)

    def test_shot_filter(self):
        self.assertEqual(self.run_story(0, shots='2')[1], '21:9')
        with self.assertRaises(ValueError):
            self.run_story(0, shots='7')

    def test_rejects_unsupported_aspect_ratio(self):
        with self.assertRaises(ValueError):
            self.module.parse_story('### 1. Bad\n**Aspect ratio:** 4:5 (1632 × 2048)\n> text\n')


if __name__ == '__main__':
    unittest.main()
