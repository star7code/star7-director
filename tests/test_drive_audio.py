import copy
import importlib
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import wave

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1]))
package = types.ModuleType('director_drive_test')
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
core = importlib.import_module(package.__name__ + '.core')
drive = importlib.import_module(package.__name__ + '.drive_audio')
runtime = importlib.import_module(package.__name__ + '.runtime')
handoff = importlib.import_module(package.__name__ + '.handoff')


class DriveAudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / 'tests')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / 'track.wav'
        with wave.open(str(self.source), 'wb') as out:
            out.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
            # Each source second has a recognizable amplitude.
            out.writeframes(np.repeat(np.arange(1, 9, dtype='<i2') * 2000, 48000).tobytes())
        self.clip = {'enabled': True, 'source': self.source.name,
                     'start_seconds': 0, 'end_seconds': 8, 'speed_percent': 100}
        self.shot = {'id': 'a', 'prompt': '', 'duration': 7, 'input_mode': 'keyframes',
                     'keyframes': {'last': {'source': 'tail.png'}}}
        self.plan = {'id': 'audio_test', 'schema_version': '1.0', 'assets': [], 'shots': [self.shot]}
        source_patch = patch.object(runtime, 'resolve_media', side_effect=lambda src: self.root / src)
        source_patch.start()
        self.addCleanup(source_patch.stop)

    def test_shot_length_caps_source_and_uses_selected_start(self):
        audio = drive.load(drive.active({'drive_audio': self.clip}), 168)['waveform']
        self.assertEqual(tuple(audio.shape), (1, 2, 336000))
        self.assertGreater(audio[0, 0, -1], audio[0, 0, 0] * 6)
        trimmed = drive.load({**self.clip, 'start_seconds': 2}, 48)['waveform']
        self.assertEqual(float(trimmed[0, 0, 0]), float(audio[0, 0, 96000]))

    def test_tempo_preserves_shot_length_and_pads_short_selection(self):
        clip = {**self.clip, 'start_seconds': 2, 'end_seconds': 6, 'speed_percent': 200}
        self.assertEqual(drive.duration(clip), 2)
        audio = drive.load(clip, 72)['waveform']
        self.assertEqual(audio.shape[-1], 144000)
        self.assertGreater(audio[..., :90000].abs().sum().item(), 0)
        self.assertEqual(audio[..., 96000:].abs().sum().item(), 0)

    def test_disabled_preserves_old_generation_fingerprint(self):
        old = core.compile_shot(self.plan, 'a')['fingerprint']
        self.shot['drive_audio'] = {**self.clip, 'enabled': False}
        self.assertEqual(core.compile_shot(self.plan, 'a')['fingerprint'], old)
        self.shot['drive_audio']['enabled'] = True
        enabled = core.compile_shot(self.plan, 'a')['fingerprint']
        self.assertNotEqual(enabled, old)
        self.shot['drive_audio']['speed_percent'] = 125
        self.assertNotEqual(core.compile_shot(self.plan, 'a')['fingerprint'], enabled)

    def test_export_keeps_clock_after_motion_prefix_and_uses_source_wave(self):
        self.shot['drive_audio'] = copy.copy(self.clip)
        shot = core.compile_shot(self.plan, 'a')
        self.assertEqual(handoff.export_native_end(self.plan, shot, 22, 168, 192), 190)
        images = torch.arange(192).reshape(-1, 1, 1, 1)
        selected, audio, count = runtime.Star7DirectorTrim().trim(
            images, None, self.plan, 'a', {handoff.EXPORT: {'trim_frames': 22}})
        self.assertEqual(count, 168)
        self.assertEqual((selected[0].item(), selected[-1].item()), (22, 189))
        self.assertTrue(torch.equal(audio['waveform'], drive.load(self.clip, 168)['waveform']))

    def test_audio_lock_preserves_prefix_and_video_mask(self):
        from comfy.nested_tensor import NestedTensor
        fake_nodes = types.SimpleNamespace(
            AUDIO_LATENT_FPS=40,
            _encode_ref_audio=lambda vae, audio: (torch.full((1, 32, 2, 280), 2.0), 280))
        video = torch.zeros((1, 24, 3, 4, 4))
        sound = torch.ones((1, 32, 2, 321))
        video_mask = torch.ones_like(video) * .7
        audio_mask = torch.ones((1, 1, 1, 321)) * .5
        prior = {'samples': NestedTensor((video, sound)), 'noise_mask': NestedTensor((video_mask, audio_mask))}
        with patch.dict(sys.modules, {'comfy_extras.nodes_minimax_h3': fake_nodes}):
            result = drive.lock_latent(prior, None, {}, 22)
        new_video, new_sound = result['samples'].unbind()
        new_video_mask, new_audio_mask = result['noise_mask'].unbind()
        self.assertIs(video, new_video)
        self.assertIs(video_mask, new_video_mask)
        self.assertTrue(torch.all(new_sound[..., :37] == 1))
        self.assertTrue(torch.all(new_sound[..., 37:317] == 2))
        self.assertTrue(torch.all(new_audio_mask[..., :37] == .5))
        self.assertTrue(torch.all(new_audio_mask[..., 37:] == 0))
        self.assertTrue(torch.all(sound == 1))

    def test_conditioning_places_visual_anchors_on_delivered_clock(self):
        backend = importlib.import_module(package.__name__ + '.vendor.h3.h3_face_refine_star7')

        class Clip:
            def tokenize(self, prompt, **kwargs):
                return prompt

            def encode_from_tokens_scheduled(self, tokens):
                return [[torch.zeros(1, 2, 8), {}]]

        class Vae:
            audio_sample_rate = 48000

            def encode(self, samples):
                if samples.ndim == 3:
                    return torch.ones(1, 32, 2, 280)
                return torch.zeros(1, 24, 1, samples.shape[1] // 16, samples.shape[2] // 16)

        self.shot['drive_audio'] = self.clip
        self.shot['keyframes']['first'] = {'source': 'first.png'}
        self.shot['keyframe_points'] = [{'id': 'mid', 'source': 'mid.png', 'time_seconds': 3.5}]
        self.plan['settings'] = {'width': 96, 'height': 64, 'fps': 24}
        pixels = torch.zeros(1, 64, 96, 3)
        with (patch.object(runtime, 'preflight', return_value=[]),
              patch.object(runtime, 'load_image', return_value=pixels),
              patch.object(runtime, 'data_root', return_value=self.root),
              patch.object(runtime, 'registry', return_value=backend.MiniMaxH3MaterialPromptStar7)):
            _, positive, latent, context, *_ = runtime.Star7DirectorConditioning().prepare(
                self.plan, 'a', object(), Clip(), Vae(), Vae())
        self.assertEqual(sorted(g['resolved_frame_index'] for g in positive[0][1]['minimax_keyframes']), [0, 84, 167])
        self.assertEqual(sorted(g['frame_idx'] for g in context['keyframe_points']), [0, 84, 167])
        self.assertTrue(torch.all(latent['noise_mask'].unbind()[1] == 0))
        self.assertTrue(torch.all(latent['samples'].unbind()[1][..., :280] == 1))
