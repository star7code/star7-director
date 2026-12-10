"""Lossless, output-version-bound motion handoffs; no compressed video reads."""
import copy
import json
from .run_logging import event

KEY='star7_motion_handoff'
EXPORT='star7_export_timeline'

def export_native_end(plan,shot,head,requested,decoded_frames):
    """Exclusive native frame after the last delivered picture."""
    if shot.get('drive_audio'):
        return min(decoded_frames,head+requested)
    from .core import has_motion_successor
    timed_anchors=shot.get('keyframes',{}).get('last') or shot.get('keyframe_points')
    if timed_anchors and shot['continuity']['mode'] not in ('motion_guide','previous_latent') and not has_motion_successor(plan,shot['id']):
        return decoded_frames
    return min(decoded_frames,head+requested)


def _recorded_plan(plan,sid,record):
    """Only a run that exported this exact file can describe its old layout."""
    from .runtime import data_root
    path=record.get('path')
    if not path:return None
    folder=data_root()/'projects'/plan['id']/'batches'
    for item in folder.glob('*.json'):
        try:
            batch=json.loads(item.read_text(encoding='utf-8'))
            result=batch.get('results',{}).get(sid,{})
            if result.get('path')==path and result.get('prompt_id'):return batch['plan']
        except (OSError,KeyError,ValueError):continue
    return None


def stored_layout(plan,sid,record,total,base,final,context_frames):
    """Map the selected output's visible frames back to its particular AV cache."""
    from .core import compile_shot
    from .parameter_state import PREFIX
    from .runtime import current_shot
    count=int(record['frame_count'])
    if final.get('base_version') and final['base_version']!=record.get('base_version'):
        raise ValueError(f'前段 {sid} 的成品和一采缓存版本不一致，请重新选择或生成前段')
    if 'frame_count' in final and final['frame_count']!=count:
        raise ValueError(f'前段 {sid} 的成品与衔接缓存记录的帧数不一致，请重新选择或生成前段')
    timing={**base,**final}
    head=timing.get('trim_frames')
    end=timing.get('native_end')
    if end is None and type(head) is int and (timing.get('keyframe_timeline') or head+count==total):
        end=head+count
    if end is None:
        # Old standalone keyframe shots have no keyframe_timeline flag. A
        # first-only shot used the ordinary linear slice. Last/middle anchors
        # could instead have stretched the entire native timeline to fit.
        saved=record.get('parameter_fingerprint') or ''
        try:
            shot=json.loads(saved[len(PREFIX):])['inputs']['shot'] if saved.startswith(PREFIX) else None
        except (ValueError,TypeError,KeyError):
            shot=None
        if shot and head is None and (shot.get('continuity') or {}).get('mode','independent') not in ('motion_guide','previous_latent','motion_redraw') and not shot.get('keyframe_motion'):
            head=0
        late_anchors=shot and shot.get('input_mode')=='keyframes' and (shot.get('keyframes',{}).get('last') or shot.get('keyframe_points'))
        if shot and type(head) is int and not late_anchors:
            end=head+count
        else:
            old=_recorded_plan(plan,sid,record)
            if old is not None:
                compiled=compile_shot(old,sid)
                # A legacy motion prefix varies with the preceding source's
                # phase. Its configured context alone cannot recover it.
                if head is None and compiled['continuity']['mode'] not in ('motion_guide','previous_latent'):
                    head=current_shot(old,sid)[2]
                if type(head) is int:
                    end=export_native_end(old,compiled,head,count,total)
    if type(head) is not int or type(end) is not int or not 0<=head<end<=total or count>end-head:
        raise ValueError(f'前段 {sid} 的成品缺少可验证的导出时间轴，无法定位画面的真实尾帧；请重新生成该前段')
    layout=window(total,end-count,count,context_frames)
    if end>head+count:
        from .endpoint_timing import frame_indices
        indices=frame_indices(end-head,count)[-context_frames:].tolist()
        layout['source_indices']=[head+index for index in indices]
        layout['source_native_start']=head
        layout['source_visible_frames']=count
    return layout


def check_request(plan,shot_id,prompt,*,processing=False,store=None,record=None):
    """Fail before sampling/upscaling if a legacy handoff must be rebuilt."""
    from .core import compile_shot
    from .runtime import Storage,data_root,Star7DirectorBaseCache
    from .batch_runner import approved_reference
    from .continuity import options
    from .vendor.aimixer.h3_motion_context import pixel_frames_for_latent_t
    shot=compile_shot(plan,shot_id)
    if shot['continuity']['mode'] not in ('motion_guide','previous_latent'):return
    post=next(s for s in plan['shots'] if s['id']==shot_id).get('post',{})
    store=store if store is not None else Storage(data_root());sid=shot['continuity']['source_shot']
    record=record or approved_reference(plan,shot_id,sid) or store.latest_output(plan['id'],sid)
    if not record:raise ValueError('前段 '+sid+' 没有可用成品，请先生成前段')
    def info(stage,version):
        try:
            if not version:raise ValueError('Missing version')
            return store.latent_info(plan['id'],sid,stage,version)
        except (ValueError,OSError,KeyError) as error:
            raise ValueError('前段 '+sid+' 缺少'+('二采无损衔接缓存，请先对前段执行“仅二采／修脸当前”' if stage=='final' else '一采潜空间缓存，请先重新生成前段')+'；本次尚未开始采样或二采，不会改用压缩视频参考') from error
    base=info('base',record.get('base_version'))
    final=None
    if post.get('hd'):
        final=info('final',record.get('handoff_version'))
    elif record.get('handoff_version'):
        final=info('final',record['handoff_version'])
    total=pixel_frames_for_latent_t(base['samples'][0]['shape'][2])
    if final and final['samples'][0]['shape'][2]!=base['samples'][0]['shape'][2]:
        raise ValueError('前段 '+sid+' 的一采和最终缓存时间长度不一致，请重新生成前段')
    base_timing=base.get(EXPORT,{})
    if 'trim_frames' not in base_timing and 'trim_frames' in base.get(KEY,{}):
        base_timing={**base_timing,'trim_frames':base[KEY]['trim_frames']}
    layout=stored_layout(plan,sid,record,total,base_timing,(final or {}).get(EXPORT,{}),options(plan,shot)['context_frames'])
    if processing and post.get('hd'):
        row,_=Star7DirectorBaseCache().find_for_process(plan,shot_id,prompt)
        if not row:raise ValueError('当前镜头缺少一采缓存，请先“仅重新生成当前”')
        cached=store.latent_info(plan['id'],shot_id,'base',row['version']);guide=cached.get(KEY)
        if not guide:raise ValueError('当前镜头仍是旧运动引导缓存，请先“仅重新生成当前”建立无损衔接数据；本次尚未开始二采')
        if guide['source_base_version']!=record.get('base_version'):raise ValueError('前段一采版本已改变，请重新生成当前镜头后再二采')
        if guide.get('source_final_version') and guide['source_final_version']!=record.get('handoff_version'):raise ValueError('前段二采版本已改变，请重新生成当前镜头后再二采')
    return layout


def window(total_frames,export_head,export_frames,context_frames):
    """The guide is the last N visible frames and is wholly removed at export."""
    end=int(export_head)+int(export_frames)
    if export_head<0 or export_frames<context_frames or end>total_frames:
        raise ValueError(f'运动引导需要前段最后 {context_frames} 帧，前段可见帧数或缓存范围不足')
    return {'guide_frames':context_frames,'guide_end':end,'trim_frames':context_frames,
            'source_end':end,'overshoot':0,'visible_tail':True}


def load_source(plan,info,*,final=False):
    from .runtime import data_root
    from .storage import Storage
    record=info.get('record',{});sid=info['id']
    version=record.get('handoff_version' if final else 'base_version')
    if not version:
        action='仅二采／修脸当前' if final else '仅重新生成当前'
        raise ValueError(f'前段 {sid} 缺少无损衔接缓存，请对前段执行“{action}”；不会改用压缩视频参考')
    try:return Storage(data_root()).load_latent(plan['id'],sid,'final' if final else 'base',version)
    except (ValueError,OSError) as error:
        raise ValueError(f'前段 {sid} 的无损衔接缓存已清理或不可用，请重建前段缓存；不会改用压缩视频参考') from error


def apply_base(plan,shot,positive,latent,info,video_vae,audio_vae,options):
    from comfy.nested_tensor import NestedTensor
    from .vendor.aimixer.h3_motion_context import apply_motion_context,video_from_latent
    from .visible_tail import encode_visible_video
    previous=load_source(plan,info);src=video_from_latent(previous);dst=video_from_latent(latent)
    if tuple(src.shape[1:2])+tuple(src.shape[3:])!=tuple(dst.shape[1:2])+tuple(dst.shape[3:]):
        raise ValueError('运动引导前后的一采分辨率不一致，无法无损衔接；请统一基础生成尺寸')
    layout=check_request(plan,shot['id'],None,record=info['record'])
    video=encode_visible_video(previous,layout,video_vae)
    audio=previous['samples'].unbind()[1]
    if options['audio']:
        from .visible_tail_audio import visible_audio
        audio=visible_audio(previous,layout,audio_vae)
    context={'samples':NestedTensor((video,audio))}
    transform=None
    if options['drift_control']:
        from .context_drift import taper_guides
        transform=lambda blocks:taper_guides(blocks,options['drift_strength'],shot.get('seed',0))
    out,_,gap=apply_motion_context(positive,latent,vae=video_vae,
        context_length=layout['guide_frames'],exact_context_length=True,context_latent=context,
        audio_vae=audio_vae,continue_audio=options['audio'],
        audio_context_length=layout['guide_frames'],context_transform=transform)
    if gap:raise ValueError('Lossless motion handoff unexpectedly moved the source join')
    result=dict(latent)
    result[KEY]={**layout,'source_shot':info['id'],'source_base_version':info['record']['base_version'],'source_final_version':info['record'].get('handoff_version')}
    result[EXPORT]={'trim_frames':layout['trim_frames']}
    event('motion_handoff_base',project=plan['id'],shot=shot['id'],source=info['id'],route='visible_tail',**layout)
    return out,result,layout['trim_frames']


def prepare_refinement(latent,positive,plan,shot_id,prompt,video_vae=None):
    """Protect the previous HD latent prefix from both upscale drift and noise."""
    import torch
    from comfy.nested_tensor import NestedTensor
    from .continuity import source
    from .vendor.aimixer.h3_motion_context import _video_tail_blocks,step_offsets,CTX_FRAME_KEY
    guide=latent.get(KEY)
    if not guide:
        from .core import compile_shot
        if compile_shot(plan,shot_id)['continuity']['mode'] in ('motion_guide','previous_latent'):
            raise ValueError('当前一采仍是旧运动引导缓存，请“仅重新生成当前”建立无损衔接数据；不能把旧视频参考冒充潜空间衔接')
        return latent,positive
    info=source(plan,shot_id,prompt)
    if info['record'].get('base_version')!=guide['source_base_version']:
        raise ValueError('运动引导来源的一采版本已改变，请重新生成当前镜头；不能混用不同版本的衔接缓存')
    if guide.get('source_final_version') and guide['source_final_version']!=info['record'].get('handoff_version'):
        raise ValueError('运动引导来源的二采版本已改变，请重新生成当前镜头；不能混用不同版本的衔接缓存')
    previous=load_source(plan,info,final=True)
    parts=list(latent['samples'].unbind());source_video=previous['samples'].unbind()[0]
    if tuple(source_video.shape[1:2])+tuple(source_video.shape[3:])!=tuple(parts[0].shape[1:2])+tuple(parts[0].shape[3:]):
        raise ValueError('运动引导前后二采分辨率不一致，无法锁定无损参考头；请统一二采目标尺寸')
    if guide.get('visible_tail'):
        from .visible_tail import encode_visible_video
        prefix=encode_visible_video(previous,guide,video_vae)
        blocks=prefix.split(1,dim=2)
        offsets=step_offsets(prefix.shape[2])
    else:
        # An existing first pass must keep its own protected head when refined.
        blocks,offsets,_,_,gap=_video_tail_blocks(previous,guide['guide_frames'],end_frame=guide['guide_end'])
        if gap:raise ValueError('HD motion handoff has an invalid temporal phase')
        prefix=torch.cat(blocks,dim=2)
    prefix=prefix.to(parts[0])
    video=parts[0].clone();video[:,:,:prefix.shape[2]]=prefix
    result=dict(latent);result['samples']=NestedTensor((video,parts[1]))
    old=result.get('noise_mask')
    mask=list(old.unbind())[0].clone() if old is not None else torch.ones_like(video)
    mask[:,:,:prefix.shape[2]]=0
    result['noise_mask']=NestedTensor((mask,torch.zeros_like(parts[1])))
    out=[]
    for embedding,metadata in positive:
        meta=dict(metadata)
        keep=[dict(k) for k in meta.get('minimax_keyframes',[]) if not (CTX_FRAME_KEY in k and 'latent' in k)]
        meta['minimax_keyframes']=keep+[{'resolved_frame_index':int(p),CTX_FRAME_KEY:int(p),'latent':b.to(video)} for p,b in zip(offsets,blocks)]
        out.append([embedding,meta])
    event('motion_handoff_hd',project=plan['id'],shot=shot_id,source=info['id'],route='visible_tail' if guide.get('visible_tail') else 'raw_final_latent',pinned_tokens=prefix.shape[2])
    return result,out


def restore_prefix(sampled,protected):
    from comfy.nested_tensor import NestedTensor
    from .vendor.aimixer.h3_motion_context import steps_for_frames
    guide=protected.get(KEY)
    if not guide:return sampled
    n=steps_for_frames(guide['guide_frames']);members=list(sampled['samples'].unbind())
    video=members[0].clone();video[:,:,:n]=protected['samples'].unbind()[0][:,:,:n].to(video)
    result=dict(sampled);result['samples']=NestedTensor((video,members[1]))
    result[KEY]=copy.deepcopy(guide);result[EXPORT]=copy.deepcopy(protected[EXPORT])
    return result
