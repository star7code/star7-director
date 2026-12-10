"""Shot-local audio selection, playback speed and H3 timeline lock."""
import math


def validate(clip):
    if not isinstance(clip, dict) or type(clip.get('enabled')) is not bool:
        raise ValueError('驱动音频设置无效')
    if not isinstance(clip.get('source'), str) or not clip['source'].strip():
        raise ValueError('驱动音频缺少文件')
    for key, low, high in (('start_seconds', 0, 86400), ('end_seconds', 0, 86400),
                           ('speed_percent', 25, 400)):
        value = clip.get(key)
        if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError('驱动音频的裁切时间或速度无效')
    if clip['end_seconds'] <= clip['start_seconds']:
        raise ValueError('驱动音频结束时间必须晚于开始时间')


def active(shot):
    clip = shot.get('drive_audio')
    if clip and clip.get('enabled'):
        return {key: clip[key] for key in ('source', 'start_seconds', 'end_seconds', 'speed_percent')}
    return None


def media(shot):
    clip = shot.get('drive_audio')
    return [{**clip, 'type': 'audio', 'asset_id': '驱动音频'}] if clip else []


def duration(clip):
    return (clip['end_seconds'] - clip['start_seconds']) * 100 / clip['speed_percent']


def load(clip, frames):
    """Return the selected, pitch-preserved audio at the exact delivered length."""
    import imageio_ffmpeg
    import numpy as np
    import subprocess
    import torch
    from .runtime import resolve_media

    rate = 48000
    seconds = frames / 24
    speed = clip['speed_percent'] / 100
    stages = []
    # The tempo filter is most predictable between 0.5 and 2 per stage.
    remaining = speed
    while remaining < 0.5 or remaining > 2:
        step = 0.5 if remaining < 0.5 else 2
        stages.append(f'atempo={step}')
        remaining /= step
    if remaining != 1:
        stages.append(f'atempo={remaining:.9g}')
    output_seconds = min(seconds, duration(clip))
    # Decode a little beyond the delivery boundary when the selection allows
    # it, so the tempo filter is not flushed right on the last audible sample.
    read_seconds = min(clip['end_seconds'] - clip['start_seconds'], output_seconds * speed + .12)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-v', 'error',
           '-ss', str(clip['start_seconds']), '-t', str(read_seconds),
           '-i', str(resolve_media(clip['source'])), '-map', '0:a:0', '-vn']
    if stages:
        cmd += ['-af', ','.join(stages)]
    cmd += ['-t', str(output_seconds), '-ar', str(rate), '-ac', '2', '-f', 'f32le', 'pipe:1']
    result = subprocess.run(cmd, capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode or not result.stdout:
        raise ValueError('驱动音频片段无法读取，请检查文件和裁切范围')
    decoded = np.frombuffer(result.stdout, dtype=np.float32).reshape(-1, 2)
    waveform = torch.zeros((1, 2, round(seconds * rate)), dtype=torch.float32)
    count = min(len(decoded), round(output_seconds * rate), waveform.shape[-1])
    waveform[0, :, :count] = torch.from_numpy(decoded[:count].T.copy())
    return {'waveform': waveform, 'sample_rate': rate}


def lock_latent(latent, audio_vae, audio, head):
    """Keep the previous guide's audio prefix and freeze only the driven region."""
    import torch
    from comfy.nested_tensor import NestedTensor
    from comfy_extras.nodes_minimax_h3 import AUDIO_LATENT_FPS, _encode_ref_audio

    video, sound = latent['samples'].unbind()
    encoded, _ = _encode_ref_audio(audio_vae, audio)
    first = round(head / 24 * AUDIO_LATENT_FPS)
    if first >= sound.shape[-1]:
        raise ValueError('驱动音频的起点超出了 H3 时间轴')
    driven = sound.clone()
    driven[..., first:] = 0
    count = min(encoded.shape[-1], driven.shape[-1] - first)
    driven[..., first:first + count] = encoded[..., :count].to(driven)
    previous_mask = latent.get('noise_mask')
    if previous_mask is not None and getattr(previous_mask, 'is_nested', False):
        video_mask, sound_mask = previous_mask.unbind()
        sound_mask = sound_mask.expand_as(sound).clone()
    else:
        video_mask = previous_mask if previous_mask is not None else torch.ones_like(video)
        sound_mask = torch.ones_like(sound)
    sound_mask[..., first:] = 0
    return {**latent, 'samples': NestedTensor((video, driven)),
            'noise_mask': NestedTensor((video_mask, sound_mask))}
