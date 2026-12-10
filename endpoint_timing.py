"""Keep a supplied last frame when H3 rounds the native temporal length up."""
def frame_indices(count,frames,device=None):
    """The exact frame selection used by the endpoint-preserving export."""
    import torch
    if frames==1:return torch.tensor([count-1],device=device)
    return torch.linspace(0,count-1,frames,device=device).round().long()

def fit_audio(audio,count,frames):
    """Apply the original pitch-preserving endpoint export to its source audio."""
    import torch,subprocess,imageio_ffmpeg
    output=dict(audio);rate=audio['sample_rate'];wave=audio['waveform'];target=round(frames/24*rate);source=round(count/24*rate)
    factor=count/frames;filters=[]
    while factor>2:filters.append('atempo=2');factor/=2
    filters.append('atempo='+str(factor));rows=[]
    for row in wave:
        pcm=row[...,:source].detach().float().cpu().T.contiguous().numpy().tobytes();channels=row.shape[0]
        command=[imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-f','f32le','-ar',str(rate),'-ac',str(channels),'-i','pipe:0','-af',','.join(filters),'-f','f32le','pipe:1']
        result=subprocess.run(command,input=pcm,capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise ValueError('首尾帧音视频时长对齐失败：'+result.stderr.decode(errors='replace'))
        import numpy as np
        samples=torch.from_numpy(np.frombuffer(result.stdout,dtype=np.float32).copy().reshape(-1,channels).T)
        if samples.shape[-1]<target:samples=torch.nn.functional.pad(samples,(0,target-samples.shape[-1]))
        rows.append(samples[...,:target])
    output['waveform']=torch.stack(rows).to(device=wave.device,dtype=wave.dtype)
    return output

def fit_endpoints(images,audio,frames):
    count=len(images)
    if count<=frames:return images,audio
    indices=frame_indices(count,frames,images.device)
    output=fit_audio(audio,count,frames)
    from .vendor.h3.frame_memory import SelectedFrames,storage_active
    lazy=storage_active()
    selected=SelectedFrames(images,indices.cpu().tolist()) if lazy else images[indices]
    if lazy:
        import logging
        logging.getLogger('Star7DirectorFrames').info('Star7 endpoint timing | %d -> %d frames | index-only view; no full RGB copy',count,frames)
    return selected,output
