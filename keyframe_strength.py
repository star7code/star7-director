"""Shot-local weighting of H3 denoising predictions for visual timeline guides."""

FIELD = 'star7_keyframe_strength'
_WRAPPER = 'star7.director.keyframe_strength'


def strength(frame):
    return frame.get('strength', 100)


def validate_strength(frame):
    value = strength(frame)
    if type(value) is not int or not 0 <= value <= 100:
        raise ValueError('关键帧强度须为 0–100 的整数')


def add_guide(positive, latent, index, vae, image, percent):
    if percent == 0:
        return positive
    from comfy_extras.nodes_minimax_h3 import MiniMaxH3AddGuide
    from .runtime import unpack
    positive = unpack(MiniMaxH3AddGuide.execute(positive, latent, index, vae=vae, image=image))[0]
    if percent == 100:
        return positive
    return [
        [tensor, {**meta, 'minimax_keyframes': [
            *meta['minimax_keyframes'][:-1], {**meta['minimax_keyframes'][-1], FIELD: percent},
        ]}]
        for tensor, meta in positive
    ]


def _add_guide_delta(result, delta, weight, latent_shapes):
    import torch.nn.functional as F
    from comfy.utils import unpack_latents

    result.add_(delta, alpha=weight)
    # Attenuate small spatial changes in the guide's contribution only.
    # Each time slice is independent; the base prediction retains its detail.
    video_delta = unpack_latents(delta, latent_shapes)[0]
    video_result = unpack_latents(result, latent_shapes)[0]
    height, width = video_delta.shape[-2:]
    planes = video_delta.reshape(-1, 1, height, width)
    coarse = F.avg_pool2d(F.pad(planes, (1,1,1,1), mode='replicate'), 3, stride=1)
    video_result.add_(coarse.reshape_as(video_delta) - video_delta, alpha=weight*(1-weight))


def _weighted_prediction(executor, *args, **kwargs):
    payload = kwargs.get('minimax_payload') or {}
    frames = payload.get('keyframes') or []
    levels = [frame.get(FIELD, 100) if frame.get('latent') is not None else 100 for frame in frames]
    if all(level == 100 for level in levels):
        return executor(*args, **kwargs)

    from comfy.ldm.minimax.model import PackedLayout

    # Start with native guides, then introduce lower-strength groups. Equal
    # strengths share a prediction. Audio stays present in every branch.
    previous = None
    for cutoff in sorted({100, *levels} - {0}, reverse=True):
        selected = []
        for frame, level in zip(frames, levels):
            if level >= cutoff:
                selected.append(frame)
            elif frame.get('audio_latent') is not None:
                selected.append({k:v for k,v in frame.items() if k not in ('latent', FIELD)})
        branch = dict(payload)
        branch['keyframes'] = selected
        refs = payload.get('refs')
        branch.update(executor.class_obj._cond_latents(selected, refs))
        if payload.get('layout') is not None:
            branch['layout'] = PackedLayout(*payload['layout'].signature, keyframes=selected, refs=refs)
        prediction = executor(*args, **{**kwargs, 'minimax_payload':branch})
        if previous is None:
            total = prediction.clone()
        else:
            _add_guide_delta(total, prediction - previous, cutoff / 100, kwargs['latent_shapes'])
        previous = prediction
    return total


def install(model):
    from comfy.ldm.minimax.model import MiniMaxH3Model, MiniMaxH3ImageModel
    from comfy.patcher_extension import WrappersMP

    diffusion = model.get_model_object('diffusion_model')
    if not isinstance(diffusion, MiniMaxH3Model) or isinstance(diffusion, MiniMaxH3ImageModel):
        raise ValueError('逐关键帧强度需要兼容的 MiniMax H3 视频模型')
    if model.get_wrappers(WrappersMP.APPLY_MODEL, _WRAPPER):
        return model
    patched = model.clone()
    patched.add_wrapper_with_key(WrappersMP.APPLY_MODEL, _WRAPPER, _weighted_prediction)
    return patched
