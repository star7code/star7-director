"""Build an H3 video guide from the pictures that were actually delivered."""
from .vendor.aimixer.h3_motion_context import pixel_frames_for_latent_t, steps_for_frames, video_from_latent


def _visible_pixels(video, indices, vae):
    from .vendor.h3.h3_stream_decode_star7 import _decode_video_frames

    # The stock decoder blends the preceding 17-frame chunk into the current
    # one. Include that chunk and the seven tokens needed by the last chunk.
    # The noncausal Sol decoder can attend farther back and needs the clip.
    first_chunk = max(0, indices[0] // 17 - 1)
    start_token = first_chunk * 5
    end_token = (indices[-1] // 17) * 5 + 7
    if getattr(getattr(vae, "first_stage_model", None), "noncausal", False):
        first_chunk, start_token, end_token = 0, 0, video.shape[2]
    decoded = _decode_video_frames(vae, video[:, :, start_token:end_token])
    offsets = [index - first_chunk * 17 for index in indices]
    if offsets[-1] >= len(decoded):
        raise ValueError("视频 VAE 解码的时间范围不足，无法取得前段可见尾帧")
    return decoded[offsets]


def encode_visible_video(previous, layout, video_vae):
    """Use original phase-aligned tokens whenever possible, or re-encode the exact visible window."""
    video = video_from_latent(previous)
    count = layout['guide_frames']
    end = layout['guide_end']
    indices = layout.get('source_indices', range(end - count, end))
    steps = steps_for_frames(count)
    native_frames = pixel_frames_for_latent_t(video.shape[2])
    if (not steps or len(indices) != count or indices[0] < 0
            or indices[-1] >= native_frames):
        raise ValueError("前段可见尾帧与衔接缓存的时间范围不一致")
    overlays = previous.get('star7_face_latent_overlays') or []
    # Only the real end of the latent has the same right-hand decode boundary.
    # At an internal cut the source decoder mixed in the following chunk.
    if not overlays and end == native_frames and indices[0] % 17 == 0 and indices[-1] - indices[0] + 1 == count:
        start = (indices[0] // 17) * 5
        return video[:, :, start:start + steps]
    native = getattr(video_vae, "first_stage_model", None)
    decoder_only = type(native).__name__ == 'MiniMaxH3VideoVAE' and not hasattr(native, 'encoder')
    if not callable(getattr(video_vae, "encode", None)) or decoder_only:
        raise ValueError("提取成片的可见尾帧需要 H3 视频 VAE 同时包含编码器和解码器，请检查导演台的视频 VAE 输入")
    pixels = _visible_pixels(video, indices, video_vae)
    if overlays:
        import torch.nn.functional as F
        from .vendor.h3.h3_face_refine_star7 import _stitch_face_overlay

        for overlay in overlays:
            repaired = _visible_pixels(overlay['latent'], indices, video_vae)
            selected = {**overlay, 'segments': [(0, count)]}
            for key in ('boxes', 'weights', 'face_rects'):
                selected[key] = [overlay[key][index] for index in indices]
            pixels = _stitch_face_overlay(pixels, repaired, selected)
        size = (video.shape[-2] * 16, video.shape[-1] * 16)
        if pixels.shape[1:3] != size:
            pixels = F.interpolate(pixels.movedim(-1, 1), size=size, mode='area').movedim(1, -1)
    encoded = video_vae.encode(pixels)
    if encoded.shape != (*video.shape[:2], steps, *video.shape[3:]):
        raise ValueError("视频 VAE 编码返回的运动引导尺寸或时间长度不匹配")
    return encoded
