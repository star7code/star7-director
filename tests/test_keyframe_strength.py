import importlib
from pathlib import Path
import sys
import types
import unittest

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1]))
package = types.ModuleType('director_strength_tests')
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
strength = importlib.import_module(package.__name__ + '.keyframe_strength')
core = importlib.import_module(package.__name__ + '.core')


class StrengthTests(unittest.TestCase):
    def test_fingerprint_validation_and_disabled_media(self):
        shot = {'id': 'a', 'prompt': '', 'duration': 3, 'input_mode': 'keyframes',
                'keyframes': {'first': {'source': 'first.png'}, 'last': {'source': 'last.png'}},
                'keyframe_points': [{'id': 'mid', 'source': 'mid.png', 'time_seconds': 1.5}]}
        plan = {'id': 'strength_test', 'schema_version': '1.0', 'assets': [], 'shots': [shot]}
        old = core.compile_shot(plan, 'a')['fingerprint']
        shot['keyframes']['first']['strength'] = 100
        shot['keyframe_points'][0]['strength'] = 100
        self.assertEqual(core.compile_shot(plan, 'a')['fingerprint'], old)
        shot['keyframe_points'][0]['strength'] = 0
        self.assertNotEqual(core.compile_shot(plan, 'a')['fingerprint'], old)
        self.assertEqual([m['source'] for m in core.compile_shot(plan, 'a')['keyframe_media']], ['first.png', 'last.png'])
        for invalid in (-1, 101, True, 90.5, '50'):
            shot['keyframe_points'][0]['strength'] = invalid
            with self.assertRaises(ValueError):
                core.validate(plan)

    def test_weighted_predictions_keep_audio_and_refs(self):
        from comfy.model_base import MiniMaxH3
        from comfy.ldm.minimax.model import PackedLayout
        from comfy.patcher_extension import WrapperExecutor

        z = torch.ones(1,24,1,4,4)
        audio = torch.ones(1,32,2,3)
        frames = [{'resolved_frame_index':i, 'latent':z*v, strength.FIELD:v}
                  for i,v in enumerate((100,50,10,10))]
        frames[2]['audio_latent'] = audio
        refs = [{'kind':'image','latent_h':4,'latent_w':4,'latent':z}]
        payload = {'keyframes':frames,'refs':refs,'layout':PackedLayout(3,2,4,4,8,frames,refs)}
        seen = []
        def predict(**kwargs):
            branch = kwargs['minimax_payload']
            seen.append([k[strength.FIELD] for k in branch['keyframes'] if 'latent' in k])
            self.assertIs(branch['cond_audio_latents'][0],audio)
            self.assertIs(branch['cond_video_latents'][-1],z)
            self.assertEqual(sum(kind=='cond' for _,_,kind in branch['layout'].segments),len(seen[-1]))
            return torch.full((1,1,5),float(sum(seen[-1])))
        executor = WrapperExecutor.new_class_executor(predict, MiniMaxH3, [strength._weighted_prediction])
        result = executor.execute(minimax_payload=payload,latent_shapes=[(1,1,1,2,2),(1,1,1,1)])
        self.assertEqual(seen,[[100],[100,50],[100,50,10,10]])
        torch.testing.assert_close(result,torch.full_like(result,127))
        self.assertEqual(len(payload['keyframes']),4)

    def test_weak_guide_preserves_base_detail_and_scales_spatial_frequencies(self):
        base = torch.arange(10.).reshape(1,1,10)
        delta = torch.zeros_like(base)
        delta[...,4] = 9
        delta[...,9] = 2
        result = base.clone()
        strength._add_guide_delta(result, delta, 0.1, [(1,1,1,3,3),(1,1,1,1)])
        expected = torch.full_like(base,0.09)
        expected[...,4] += 0.09
        expected[...,9] = 0.2
        torch.testing.assert_close(result,base+expected)

    def test_guide_metadata_survives_hd_reencode_and_tile_crop(self):
        from comfy.nested_tensor import NestedTensor
        base = {'samples':NestedTensor((torch.zeros(1,24,2,4,4),torch.zeros(1,32,2,8)))}
        hd = importlib.import_module(package.__name__ + '.vendor.h3.h3_latent_upscale_star7')

        class VAE:
            def encode(self, pixels):
                return torch.zeros(1,24,1,pixels.shape[1]//16,pixels.shape[2]//16)

        positive = [[torch.zeros(1,3,32), {}]]
        img = torch.zeros(1,64,64,3)
        self.assertIs(strength.add_guide(positive, base, 2, None, None, 0),positive)
        first = strength.add_guide(positive, base, 2, VAE(), img, 100)
        self.assertNotIn(strength.FIELD, first[0][1]['minimax_keyframes'][0])
        weighted, _ = hd._add_hd_endpoint_guides(positive, base, {
            'keyframe_points':[{'frame_idx':2, 'image':img, 'strength':65}],
            'video_vae':VAE(),
        })
        tiled = hd._tile_keyframes(weighted[0][1]['minimax_keyframes'], (0,2,0,2))
        self.assertEqual(tiled[0][strength.FIELD],65)
        self.assertEqual(tiled[0]['latent'].shape[-2:],(2,2))
