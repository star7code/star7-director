"""Recover the audible end of a selected output from its bound AV latent."""
from .vendor.aimixer.h3_motion_context import AUDIO_HZ,FPS


def visible_audio(previous,layout,audio_vae=None):
    audio=previous['samples'].unbind()[1]
    if audio.ndim==3:
        audio=audio.unsqueeze(0)
    frames=layout['guide_frames']
    ticks=round(frames*AUDIO_HZ/FPS)
    end=layout['source_end']
    if 'source_visible_frames' in layout:
        # Legacy exports with a last/middle anchor used FFmpeg atempo across
        # the whole clip. Reuse the same waveform operation before taking the
        # tail: a linear resize of audio latent ticks would alter the sound.
        from comfy_extras.nodes_audio import vae_decode_audio
        from .endpoint_timing import fit_audio
        from .vendor.aimixer.h3_motion_context import _encode_tail_audio
        if audio_vae is None:
            raise ValueError('前段成片经过音频变速，需要音频 VAE 才能恢复其末尾声音')
        native_start=layout['source_native_start']
        decoded=vae_decode_audio(audio_vae,{'samples':audio})
        rate=decoded['sample_rate']
        decoded['waveform']=decoded['waveform'][...,round(native_start/FPS*rate):]
        delivered=fit_audio(decoded,end-native_start,layout['source_visible_frames'])
        tail,_=_encode_tail_audio(audio_vae,delivered,frames/FPS)
        if tail.shape[-1]<ticks:
            raise ValueError('前段变速后的音频缓存长度不足，无法建立运动引导')
        return tail[...,:ticks].contiguous()
    stop=round(end*AUDIO_HZ/FPS)
    start=stop-ticks
    if start<0 or stop>audio.shape[-1]:
        raise ValueError('前段音频缓存没有覆盖成片末尾的完整引导区间')
    return audio[...,start:stop].clone()
