"""List and select existing, project-owned shot videos."""
import hashlib
import re
from pathlib import Path
from urllib.parse import urlencode

from .core import identifier
from .output_paths import shot_code


def preview_url(relative):
    return '/view?'+urlencode({'filename':relative.name,'subfolder':relative.parent.as_posix(),'type':'output'})


def versions(store,output_root,project,shot):
    identifier(project);identifier(shot)
    root=Path(output_root).resolve()
    current=store.latest_output(project,shot)
    active=Path(current['path']).resolve() if current else None
    pattern=re.compile(r'S7D-(\d{8}-\d{6})-'+re.escape(shot_code(shot))+r'(?:-(\d+))?\.mp4',re.I)
    indexed=store.output_history(project,shot,limit=None)
    # Deduplicate by resolved path within this project's shot index.
    items={}
    for record in indexed:
        try:
            path=Path(record['path']).resolve()
            if path in items or not path.is_relative_to(root) or path.suffix.lower() not in ('.mp4','.webm','.mkv') or not path.is_file():
                continue
            stat=path.stat()
        except (ValueError,OSError,RuntimeError):
            continue
        if not stat.st_size:continue
        relative=path.relative_to(root)
        token=hashlib.sha256(relative.as_posix().encode()).hexdigest()
        match=pattern.fullmatch(path.name)
        display={'id':token,'filename':path.name,'url':preview_url(relative),'active':path==active,
                 'version':int(match[2] or 1) if match else None,
                 'created':int(stat.st_mtime),'post':record.get('post')}
        items[path]=(display,record,stat.st_mtime_ns)
    return [(display,record) for display,record,_ in sorted(items.values(),key=lambda item:item[2],reverse=True)]


def restore(store,output_root,project,shot,token):
    if not isinstance(token,str) or not re.fullmatch(r'[0-9a-f]{64}',token):
        raise ValueError('视频版本编号无效')
    match=next(((info,record) for info,record in versions(store,output_root,project,shot)
                if info['id']==token),None)
    if match is None:raise FileNotFoundError('此版本的本地视频已不可用')
    info,record=match
    from .execution_state import LOCK,live_plans
    with LOCK:
        if any(plan['id']==project for plan in live_plans()):
            raise ValueError('当前项目还有任务在运行或排队，请在任务结束后恢复版本')
        from .video_info import finished_info
        metadata=finished_info(record)
        current=store.latest_output(project,shot)
        if current is None or Path(current['path']).resolve()!=Path(record['path']).resolve():
            store.select_output(project,shot,record,info['created'])
    return {**info,**metadata,'frames':record['frame_count'],'active':True}
