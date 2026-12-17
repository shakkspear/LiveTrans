"""v0.4.9: Intel Mac support (Whisper small on CTranslate2, x86_64 native builds, Rosetta Terminal refused)."""
import importlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))


def load_model_cache(arch):
    with patch.dict(os.environ, {'LIVETRANS_ARCH': arch}):
        import model_cache
        return importlib.reload(model_cache)


def pins(name):
    return dict(line.split('==') for line in (SRC / name).read_text().splitlines() if '==' in line and not line.startswith('#'))


class ModelSelectionTests(unittest.TestCase):
    def tearDown(self):
        os.environ.pop('LIVETRANS_ARCH', None)
        import model_cache
        importlib.reload(model_cache)

    def test_apple_silicon_keeps_large_v3_on_mlx(self):
        cache = load_model_cache('arm64')
        self.assertEqual((cache.BACKEND, cache.MODEL), ('mlx', 'mlx-community/whisper-large-v3-mlx'))
        self.assertEqual(cache.MODEL_FILES, ('config.json', 'weights.npz'))

    def test_intel_uses_whisper_small_on_ctranslate2(self):
        cache = load_model_cache('x86_64')
        self.assertTrue(cache.INTEL)
        self.assertEqual((cache.BACKEND, cache.MODEL), ('ctranslate2', 'Systran/faster-whisper-small'))
        self.assertEqual(cache.MODEL_FILES, ('config.json', 'tokenizer.json', 'vocabulary.txt', 'model.bin'))
        self.assertEqual(cache.repo_dir(), 'models--Systran--faster-whisper-small')

    def test_intel_model_needs_tokenizer_and_exact_weights(self):
        cache = load_model_cache('x86_64')
        with tempfile.TemporaryDirectory() as work:
            hub = Path(work)
            revision = 'a' * 40
            folder = hub / cache.repo_dir() / 'snapshots' / revision
            folder.mkdir(parents=True)
            (hub / cache.repo_dir() / 'refs').mkdir()
            (hub / cache.repo_dir() / 'refs' / 'main').write_text(revision)
            (folder / 'config.json').write_text('{"alignment_heads": []}')
            with (folder / 'model.bin').open('wb') as weights:
                weights.truncate(cache.WEIGHTS_SIZE)
            with patch.dict(os.environ, {'HF_HUB_CACHE': str(hub)}):
                self.assertIsNone(cache.cached_model())  # tokenizer/vocabulary missing
                (folder / 'tokenizer.json').write_text('{}')
                (folder / 'vocabulary.txt').write_text('a\n')
                self.assertEqual(cache.cached_model(), folder)
                with (folder / 'model.bin').open('r+b') as weights:
                    weights.truncate(cache.WEIGHTS_SIZE - 1)
                self.assertIsNone(cache.cached_model())


class FakeSegment(SimpleNamespace):
    pass


class CT2AdapterTests(unittest.TestCase):
    """The Intel adapter returns the MLX result shape, so filter_asr and the language gate are unchanged."""

    def setUp(self):
        self.calls = []
        test = self

        class FakeWhisperModel:
            def __init__(self, path, **options):
                test.options = options

            def detect_language(self, audio):
                test.calls.append(('detect', len(audio)))
                return 'en', 0.9, [('en', 0.9), ('zh', 0.06), ('yue', 0.04)]

            def transcribe(self, audio, **options):
                test.calls.append(('transcribe', options['language']))
                test.transcribe_options = options
                segment = FakeSegment(text=' Check the vital signs.', avg_logprob=-0.2, no_speech_prob=0.01,
                                      compression_ratio=1.1, start=0.0, end=1.0)
                return iter([segment]), SimpleNamespace(language=options['language'] or 'en')

        module = ModuleType('faster_whisper')
        module.WhisperModel = FakeWhisperModel
        self.enterContext(patch.dict(sys.modules, {'faster_whisper': module}))
        import livetrans
        self.livetrans = livetrans
        self.enterContext(patch.object(livetrans, 'cached_model', return_value=Path('/model')))
        self.enterContext(patch.object(livetrans, 'diag'))
        self.asr = livetrans.CT2WhisperASR()
        self.calls.clear()

    def test_cpu_int8_and_mlx_matching_decoding(self):
        self.assertEqual((self.options['device'], self.options['compute_type']), ('cpu', 'int8'))
        self.asr.recognize(np.zeros(16000, dtype=np.float32))
        options = self.transcribe_options
        self.assertEqual((options['beam_size'], options['temperature'], options['vad_filter']), (1, 0.0, False))
        self.assertEqual((options['no_speech_threshold'], options['log_prob_threshold'],
                          options['compression_ratio_threshold']), (0.6, -1.0, 2.4))
        self.assertFalse(options['condition_on_previous_text'])

    def test_result_shape_feeds_existing_filters(self):
        audio = np.zeros(16000, dtype=np.float32)
        probabilities = self.asr.detect_language(audio)
        self.assertEqual(probabilities, {'en': 0.9, 'zh': 0.06, 'yue': 0.04})
        self.assertTrue(self.livetrans.english_allowed(probabilities))
        result = self.asr.recognize(audio, language=None, prompt='tachycardia')
        self.assertEqual(result['language'], 'en')
        self.assertEqual(self.livetrans.filter_asr(result), 'Check the vital signs.')
        self.assertEqual(self.transcribe_options['initial_prompt'], 'tachycardia')

    def test_language_none_reuses_detection_of_the_same_audio(self):
        audio = np.zeros(16000, dtype=np.float32)
        self.asr.detect_language(audio)
        self.asr.recognize(audio, language=None)
        self.assertEqual(self.calls, [('detect', 16000), ('transcribe', 'en')])
        self.calls.clear()
        self.asr.recognize(np.zeros(8000, dtype=np.float32), language=None)  # different audio: Whisper detects
        self.assertEqual(self.calls, [('transcribe', None)])


class RefineModeTests(unittest.TestCase):
    """Both CPUs let Whisper rewrite by default (gate-only measured worse, 2026-11-25); env switches it off."""

    def refine(self, arch, override=None):
        env = {'LIVETRANS_ARCH': arch}
        if override is not None:
            env['LIVETRANS_WHISPER_REFINE'] = override
        code = 'import livetrans; print(livetrans.WHISPER_REFINE)'
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=SRC, capture_output=True, text=True,
                                env={**{k: v for k, v in os.environ.items() if k != 'LIVETRANS_WHISPER_REFINE'}, **env})
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_defaults_per_cpu_and_override(self):
        self.assertEqual(self.refine('arm64'), 'True')
        self.assertEqual(self.refine('x86_64'), 'True')
        self.assertEqual(self.refine('x86_64', '0'), 'False')

    def test_gate_only_takes_the_apple_text_path(self):
        source = (SRC / 'apple_stream.py').read_text()
        self.assertIn('gate_only = not api.WHISPER_REFINE', source)
        self.assertIn('backlog = gate_only or (', source)


class IntelDependencyTests(unittest.TestCase):
    def test_intel_requirements_have_no_mlx_and_share_versions(self):
        apple, intel = pins('requirements.txt'), pins('requirements-intel.txt')
        self.assertFalse({name for name in intel if name.startswith('mlx')} | {'numba', 'llvmlite', 'torch'} & intel.keys())
        self.assertTrue({'faster-whisper', 'ctranslate2', 'av', 'tokenizers'} <= intel.keys())
        self.assertFalse({'onnxruntime', 'sympy', 'protobuf'} & intel.keys())
        shared = apple.keys() & intel.keys()
        self.assertGreater(len(shared), 25)
        self.assertEqual({name: apple[name] for name in shared}, {name: intel[name] for name in shared})

    def test_runtime_never_imports_onnxruntime(self):
        # faster-whisper imports onnxruntime only for its Silero VAD; LiveTrans keeps vad_filter off.
        source = (SRC / 'livetrans.py').read_text()
        self.assertIn('vad_filter=False', source)
        self.assertNotIn('onnxruntime', source)


class IntelInstallerTests(unittest.TestCase):
    def test_build_scripts_follow_the_cpu(self):
        for script in ('native/app/build.sh', 'native/app/build-assist.sh', 'native/apple_asr/build.sh',
                       'native/overlay/build.sh', 'native/system_audio/build.sh'):
            text = (ROOT / script).read_text()
            self.assertNotIn('-target arm64', text, script)
            self.assertIn('arch="${LT_ARCH:-$(uname -m)}"', text, script)
            self.assertIn('-target "$arch-apple-macos14.0"', text, script)

    def test_installer_selects_intel_requirements_and_python(self):
        text = (ROOT / '安装.command').read_text()
        self.assertNotIn('-target arm64', text)
        self.assertIn('requirements-intel.txt', text.split('for name in theme.py')[1].split('done')[0])
        self.assertIn('REQUIREMENTS="$INSTALL/requirements-intel.txt"', text)
        self.assertIn('cpython-3.12.13-macos-x86_64', text)
        self.assertIn('sysctl.proc_translated', text)

    def test_japanese_on_intel_uses_whisper_segments_with_intel_notice(self):
        source = (SRC / 'livetrans.py').read_text()
        self.assertIn('INTEL or int((__import__("platform").mac_ver()', source)
        self.assertIn('"japanese_asr_unavailable_intel" if INTEL else "japanese_asr_unavailable"', source)
        self.assertIn('WEB.push({"type": "notice", "key": args.japanese_fallback})', source)
        installer = (ROOT / '安装.command').read_text()
        self.assertIn('if [ "$ARCH" = x86_64 ]; then ui japanese_asr_unavailable_intel', installer)

    def test_rosetta_terminal_is_refused_with_a_localized_reason(self):
        with tempfile.TemporaryDirectory() as work:
            fake = Path(work) / 'sysctl'
            fake.write_text('#!/bin/bash\necho 1\n')
            fake.chmod(0o700)
            text = (ROOT / '安装.command').read_text().replace('/usr/sbin/sysctl', str(fake))
            script = Path(work) / '安装.command'
            script.write_text(text)
            (Path(work) / 'src').mkdir()
            (Path(work) / 'src' / 'i18n.sh').write_text((SRC / 'i18n.sh').read_text())
            result = subprocess.run(['/bin/bash', str(script), '--yes'], capture_output=True, text=True,
                                    env={**os.environ, 'LIVETRANS_UI_LANG': 'en'}, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Open using Rosetta', result.stdout)

    def test_intel_strings_exist_in_every_language(self):
        catalog = json.loads((SRC / 'i18n.json').read_text())['strings']
        for language, strings in catalog.items():
            for key in ('rosetta_terminal', 'arch_unsupported', 'intel_mode', 'model_download_intel',
                        'japanese_asr_unavailable_intel'):
                self.assertTrue(strings[key].strip(), (language, key))
            self.assertIn('Intel', strings['doc_setup_body'], language)
            self.assertIn('0.5' if language not in ('fr', 'es') else '0,5', strings['model_download_intel'])
            self.assertNotIn('arm_required', strings)


if __name__ == '__main__':
    unittest.main()
