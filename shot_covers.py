"""Small, versioned posters for the current cut of each shot."""
import base64
import hashlib
import io
import os
import threading
import urllib.parse
import uuid
from pathlib import Path

from .core import identifier
from .storage import Storage

_decode = threading.Semaphore(2)


def cover(root, project, shot, path):
    import av
    from .project_store import LOCK

    stat = path.stat()
    version = hashlib.sha256(f'{path}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()[:24]
    folder = root.resolve() / 'projects' / identifier(project) / 'previews' / 'covers' / identifier(shot)
    if folder.resolve() != folder:
        raise ValueError('封面目录不能重定向')
    target = folder / (version + '.jpg')
    with _decode:
        if target.is_file():
            data = target.read_bytes()
        else:
            with av.open(str(path)) as container:
                stream = container.streams.video[0]
                stream.thread_count = 2
                frame = next(container.decode(stream), None)
                if frame is None:
                    raise ValueError("视频没有可读取的画面")
                scale = min(1, 640 / max(frame.width, frame.height))
                image = frame.reformat(width=max(1, round(frame.width*scale)),
                                       height=max(1, round(frame.height*scale)), format='rgb24').to_image()
            out = io.BytesIO()
            image.save(out, 'JPEG', quality=80)
            data = out.getvalue()
            with LOCK:
                if (folder.parents[2] / 'index.sqlite3').exists():
                    folder.mkdir(parents=True, exist_ok=True)
                    tmp = folder / (uuid.uuid4().hex + '.tmp')
                    try:
                        tmp.write_bytes(data)
                        os.replace(tmp, target)
                    finally:
                        tmp.unlink(missing_ok=True)
                    for old in folder.glob('*.jpg'):
                        if old != target and len(old.stem) == 24:
                            old.unlink(missing_ok=True)
    return 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii')


def shot_covers(root, output, project, shots):
    project = identifier(project)
    output = Path(output).resolve()
    result = {}
    store = Storage(root)
    for shot in shots:
        record = store.latest_output(project, shot)
        if not record:
            continue
        path = Path(record['path']).resolve()
        if not path.is_relative_to(output) or not path.is_file():
            continue
        relative = path.relative_to(output)
        url = '/view?' + urllib.parse.urlencode(dict(filename=relative.name,
            subfolder=relative.parent.as_posix(), type='output'))
        try:
            poster = cover(root, project, shot, path)
        except (OSError, ValueError, StopIteration, IndexError):
            continue
        result[shot] = dict(url=url, poster=poster, frames=record['frame_count'], post=record.get('post'))
    return result
