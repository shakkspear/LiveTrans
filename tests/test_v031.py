"""Prompt isolation and bounded correction tests; no network, keychain or windows."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import livetrans as lt


def response(text, stop='end_turn'):
    return SimpleNamespace(content=[SimpleNamespace(type='text', text=text)],
                           stop_reason=stop, usage=SimpleNamespace(input_tokens=4, output_tokens=3))


class TranslationTests(unittest.TestCase):
    def translator(self, outputs, target='fr-FR', source='en'):
        t = lt.ClaudeTranslator.__new__(lt.ClaudeTranslator)
        t.client = Mock(api_key='test-secret-credential')
        t.client.with_options.return_value = t.client
        t.client.messages.create.side_effect = outputs
        t.fallback = Mock()
        t.fallback.translate.return_value = 'Google translation'
        t.target, t.source = target, source
        t.input_tokens = t.output_tokens = 0
        return t

    def test_target_prompts_and_regional_rules(self):
        for target, language in lt.TARGET_LANGUAGE_NAMES.items():
            for source in ('en', 'ja'):
                t = self.translator([], target, source)
                prompt = t.system_prompt()
                self.assertIn('Output only in ' + language, prompt)
                self.assertIn('Translate ONLY the ' + ('Japanese' if source == 'ja' else 'English'), prompt)
                self.assertNotIn('你是课堂', prompt)
                self.assertNotIn('答辩人', prompt)
                self.assertIn(lt.TARGET_STYLES[target], prompt)
                self.assertIn('unfinished sentence', prompt)

    def test_chinese_prompts_keep_scope_and_technical_gloss_placement(self):
        for source in ("en", "ja"):
            for target in ("zh-Hans", "zh-Hant-TW", "yue-HK", "yue-CN"):
                with self.subTest(source=source, target=target):
                    prompt = self.translator([], target, source).system_prompt()
                    self.assertIn("Translate ONLY", prompt)
                    self.assertIn("<current>", prompt)
                    self.assertIn(lt.DIRECTIONS[target], prompt)
                    self.assertIn("immediately after the words that actually translate", prompt)
                    if target in lt.CANTONESE_EXAMPLES:
                        self.assertIn(lt.CANTONESE_EXAMPLES[target], prompt)
                        self.assertNotIn("答辩人", prompt)

    def test_two_fragment_examples_per_supported_direction(self):
        self.assertEqual(set(lt.FRAGMENT_EXAMPLES), set(lt.DIRECTIONS))
        for source in ("en", "ja"):
            for target in lt.DIRECTIONS:
                with self.subTest(source=source, target=target):
                    prompt = self.translator([], target, source).system_prompt()
                    examples = lt.fragment_prompt(source, target)
                    self.assertIn(examples, prompt)
                    self.assertIn("missing subject, verb, action", examples)
                    self.assertEqual(examples.count('" -> "'), 2)
                    for translation in lt.FRAGMENT_EXAMPLES[target]:
                        self.assertTrue(translation.endswith("…"))
                        self.assertFalse(lt.wrong_script(translation, target))

    def test_high_precision_fragment_hint_keeps_the_grammatical_relationship(self):
        self.assertIn("purpose", lt.english_fragment_hint("Just to get to know each other because we'll work in pairs."))
        self.assertIn("preposition", lt.english_fragment_hint("from just finding some information on a topic."))
        self.assertFalse(lt.english_fragment_hint("To understand the question, we need some context."))
        self.assertFalse(lt.english_fragment_hint("From the front desk, you can call for help."))
        self.assertFalse(lt.english_fragment_hint("Take a note."))

    @patch.object(lt, 'diag')
    def test_wrong_language_recovered_once(self, diag):
        t = self.translator([response('他们可能忘记的事情。'), response('des choses qu’ils ont peut-être oubliées.')])
        result = t.translate('of things that they might have forgotten.', [])
        self.assertTrue(result.startswith('des choses'))
        self.assertEqual(t.client.messages.create.call_count, 2)
        t.fallback.translate.assert_not_called()
        t.client.with_options.assert_called_once_with(timeout=5.0, max_retries=0)
        self.assertIn('previous output was not in French', t.client.messages.create.call_args.kwargs['system'])
        self.assertEqual((t.input_tokens, t.output_tokens), (8, 6))

    @patch.object(lt, 'diag')
    def test_two_rejections_then_google_with_reason(self, diag):
        t = self.translator([response('这是中文。'), response('仍然中文。')])
        self.assertEqual(t.translate('This is a sentence.', []), 'Google translation（G）')
        self.assertEqual(t.client.messages.create.call_count, 2)
        t.fallback.translate.assert_called_once()
        self.assertIn('不是目标语言 fr-FR', diag.call_args.args[0])

    @patch.object(lt, 'diag')
    def test_context_and_example_echo_retry(self, diag):
        for bad in ('<context>La réponse précédente.</context>',
                    'L’infirmière (nurse) mesure le pouls (pulse).', 'Une phrase. ' * 30):
            t = self.translator([response(bad), response('Bonjour.')])
            self.assertEqual(t.translate('Hello.', []), 'Bonjour.')
            self.assertEqual(t.client.messages.create.call_count, 2)
            self.assertIn('Translate ONLY <current>', t.client.messages.create.call_args.kwargs['system'])

    @patch.object(lt, 'diag')
    def test_operational_empty_truncated_failures_not_retried(self, diag):
        for bad in (RuntimeError('offline'), response(''), response('Bonjour', 'max_tokens')):
            t = self.translator([bad])
            t.fallback.translate.return_value = lt.FAILED
            self.assertEqual(t.translate('Hello.', []), lt.FAILED)
            self.assertEqual(t.client.messages.create.call_count, 1)

    @patch.object(lt, 'diag')
    def test_credential_redaction(self, diag):
        t = self.translator([RuntimeError('test-secret-credential sk-ant-fake-key')])
        t.translate('Hello.', [])
        logged = diag.call_args.args[0]
        self.assertNotIn('test-secret-credential', logged)
        self.assertNotIn('sk-ant-fake-key', logged)
        self.assertIn('RuntimeError', logged)

    @patch.object(lt, 'diag')
    def test_japanese_original_glosses_survive(self, diag):
        t = self.translator([response('The nurse (看護師) measures the pulse (脈拍).')], 'en', 'ja')
        self.assertIn('(看護師)', t.translate('看護師が脈拍を測ります。', []))
        self.assertEqual(t.client.messages.create.call_count, 1)


if __name__ == '__main__':
    unittest.main()
