export function mountVideoHistory({button, getProject, getShot, onRestore}) {
    const dialog = document.createElement('dialog');
    dialog.id = 'video-history-dialog';
    dialog.setAttribute('aria-labelledby', 'video-history-heading');
    dialog.innerHTML = `
        <div class="section dialog-header">
            <h2 id="video-history-heading">镜头历史</h2><button type="button" data-close>关闭</button>
        </div>
        <div class="video-history-body">
            <video controls playsinline preload="metadata" aria-label="历史版本预览" hidden></video>
            <div class="video-history-list"></div>
        </div>
        <p class="video-history-message" role="status" hidden></p>`;
    document.body.append(dialog);
    const heading = dialog.querySelector('h2');
    const player = dialog.querySelector('video');
    const list = dialog.querySelector('.video-history-list');
    const message = dialog.querySelector('[role="status"]');
    const setMessage = text => { message.textContent = text; message.hidden = !text; };
    const date = new Intl.DateTimeFormat('zh-CN', {dateStyle:'medium', timeStyle:'medium', hour12:false});
    let session = 0;
    let entries = [];
    let previewId;
    let saving = false;

    function preview(entry) {
        previewId = entry.id;
        player.hidden = false;
        player.src = entry.url;
        for (const row of list.children) {
            row.querySelector('.history-preview').setAttribute('aria-pressed', String(row.dataset.id === entry.id));
        }
    }

    function render(restore) {
        list.replaceChildren();
        for (const entry of entries) {
            const row = document.createElement('div');
            row.className = 'video-history-row';
            row.dataset.id = entry.id;
            const view = document.createElement('button');
            view.type = 'button';
            view.className = 'history-preview';
            view.setAttribute('aria-pressed', String(entry.id === previewId));
            const title = document.createElement('strong');
            const post = entry.post;
            const stage = !post ? '历史画面' : post.hd && post.face ? '二采＋修脸' :
                post.hd ? '二采' : post.face ? '修脸' : '一采';
            title.textContent = (entry.version == null ? '' : '版本 '+entry.version+' · ')+stage;
            const detail = document.createElement('small');
            detail.textContent = date.format(entry.created * 1000);
            detail.title = entry.filename;
            view.append(title, detail);
            view.onclick = () => preview(entry);
            const select = document.createElement('button');
            select.type = 'button';
            select.className = 'history-restore';
            select.disabled = entry.active || saving;
            select.textContent = entry.active ? '当前使用' : '恢复此版本';
            select.onclick = () => restore(entry);
            row.append(view, select);
            list.append(row);
        }
    }

    button.onclick = async () => {
        const shot = getShot(), projectId = getProject();
        if (!shot || saving || dialog.open) return;
        const ticket = ++session;
        const url = '/star7/director/history/'+encodeURIComponent(projectId)+'/'+encodeURIComponent(shot.id);
        const valid = () => ticket === session && dialog.open;
        async function restore(entry) {
            if (saving || !valid()) return;
            saving = true;
            for (const action of list.querySelectorAll('.history-restore')) action.disabled = true;
            setMessage('正在恢复…');
            try {
                const response = await fetch(url+'/restore', {
                    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({version:entry.id})
                });
                const result = await response.json();
                if (!response.ok) throw Error(result.error);
                onRestore({...result, projectId, shotId:shot.id});
                if (!valid()) return;
                for (const item of entries) item.active = item.id === entry.id;
                setMessage('已恢复为当前镜头画面');
                preview(entry);
            } catch (error) {
                if (valid()) setMessage('恢复失败：'+error.message);
            } finally {
                saving = false;
                if (valid()) {
                    render(restore);
                    Array.from(list.children).find(row => row.dataset.id === entry.id)?.querySelector('.history-preview').focus();
                }
            }
        }
        heading.textContent = '镜头历史 · '+(shot.name || shot.id);
        setMessage('正在读取历史视频…');
        dialog.showModal();
        try {
            const response = await fetch(url, {cache:'no-store'});
            const data = await response.json();
            if (!valid()) return;
            if (!response.ok) throw Error(data.error);
            entries = data.versions;
            const first = entries.find(entry => entry.active) || entries[0];
            render(restore);
            if (first) preview(first);
            setMessage(first ? '' : '当前镜头还没有生成记录');
        } catch (error) {
            if (valid()) setMessage('读取失败：'+error.message);
        }
    };
    dialog.querySelector('[data-close]').onclick = () => dialog.close();
    dialog.addEventListener('close', () => {
        session++;
        entries = [];
        previewId = undefined;
        list.replaceChildren();
        player.pause();
        player.removeAttribute('src');
        player.load();
        player.hidden = true;
    });
    player.addEventListener('error', () => {
        if (dialog.open && player.getAttribute('src')) setMessage('这个视频暂时无法预览');
    });
    return {update() { button.disabled = !getShot(); }};
}
