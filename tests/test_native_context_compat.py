import ast
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'director_native_context_compat', ROOT / 'vendor/aimixer/native_context.py')
compat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compat)


class NativeContextTests(unittest.TestCase):
    def test_installed_native_payload_preserves_both_modalities(self):
        path = ROOT.parents[1] / 'comfy/model_base.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        native = next(node for node in tree.body
                      if isinstance(node, ast.ClassDef) and node.name == 'MiniMaxH3')
        methods = [node for node in native.body
                   if isinstance(node, ast.FunctionDef)
                   and node.name in ('extra_conds', '_cond_latents')]
        base = type('Base', (), {'extra_conds': lambda self, **kwargs: {}})
        environment = {
            'Base': base,
            'MiniMaxH3Payload': lambda value: value,
            'comfy': SimpleNamespace(conds=SimpleNamespace(CONDConstant=lambda value: value)),
        }
        fixture = ast.ClassDef(name='Native', bases=[ast.Name(id='Base', ctx=ast.Load())],
                               keywords=[], body=methods, decorator_list=[])
        exec(compile(ast.fix_missing_locations(ast.Module(body=[fixture], type_ignores=[])),
                     str(path), 'exec'), environment)
        model = environment['Native']()
        model.audio_scale = lambda: 1.0
        keyframe, reference, audio_keyframe, audio_reference = [object() for _ in range(4)]
        result = model.extra_conds(
            minimax_keyframes=[{'latent': keyframe, 'audio_latent': audio_keyframe}],
            minimax_refs=[{'latent': reference, 'audio_latent': audio_reference}],
        )['minimax_payload']
        self.assertEqual(result['cond_video_latents'], [keyframe, reference])
        self.assertEqual(result['cond_audio_latents'], [audio_keyframe, audio_reference])
        source = ast.get_source_segment(path.read_text(encoding='utf-8'), methods[0])
        self.assertTrue(compat._supports_combined_payload(type(model), source))

    def test_legacy_merge_remains_supported(self):
        self.assertTrue(compat._supports_combined_payload(
            object, 'minimax_keyframes minimax_refs payload.get("cond_video_latents", []) +'))

    def test_missing_or_reversed_merge_is_rejected(self):
        source = 'minimax_keyframes minimax_refs self._cond_latents(keyframes, refs)'
        self.assertFalse(compat._supports_combined_payload(object, source))
        class Reversed:
            @staticmethod
            def _cond_latents(keyframes, refs):
                return {'cond_video_latents': [refs[0]['latent'], keyframes[0]['latent']],
                        'cond_audio_latents': [refs[0]['audio_latent'], keyframes[0]['audio_latent']]}
        self.assertFalse(compat._supports_combined_payload(Reversed, source))


if __name__ == '__main__':
    unittest.main()
