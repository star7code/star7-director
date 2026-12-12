export function driveAudioRange(clip, shotDuration) {
 const speed=clip.speed_percent/100;
 const selected=(clip.end_seconds-clip.start_seconds)/speed;
 const target=Math.max(1,Math.round(shotDuration*24))/24;
 const used=Math.min(selected,target);
 return {speed,selected,used,end:clip.start_seconds+used*speed};
}

async function readWaveform(url,signal) {
 const response=await fetch(url,{signal});
 if(!response.ok)throw Error('无法读取音频');
 const bytes=await response.arrayBuffer();
 signal.throwIfAborted();
 // Only the amplitude envelope is retained, so switching shots does not keep decoded PCM.
 const context=new OfflineAudioContext(1,1,8000);
 const buffer=await context.decodeAudioData(bytes);
 signal.throwIfAborted();
 const peaks=new Float32Array(Math.min(512,buffer.length));
 for(let channel=0;channel<buffer.numberOfChannels;channel++){
  const samples=buffer.getChannelData(channel);
  for(let bin=0;bin<peaks.length;bin++){
   const from=Math.floor(bin*samples.length/peaks.length);
   const to=Math.floor((bin+1)*samples.length/peaks.length);
   for(let i=from;i<to;i++)peaks[bin]=Math.max(peaks[bin],Math.abs(samples[i]));
  }
 }
 const max=Math.max(.015,...peaks);
 return peaks.map(peak=>peak/max);
}

export function mountDriveAudio(root,{getShot,getProject,hasShot,canEdit,onChange,onMatchDuration,upload,mediaURL,notice}) {
 const field=name=>root.querySelector('[data-drive="'+name+'"]');
 const toggle=field('enabled'),file=field('file'),importButton=field('import'),play=field('play');
 const editor=field('editor'),track=field('track'),canvas=track.querySelector('canvas'),playhead=field('playhead');
 const start=field('start'),end=field('end'),speed=field('speed'),audio=field('audio');
 const match=field('match');
 const formatTime=value=>Number(value.toFixed(3)).toString();
 const seconds=value=>formatTime(value)+' 秒';
 const clamp=(value,min,max)=>Math.min(max,Math.max(min,value));
 const sourceDuration=clip=>clip.source_duration||clip.end_seconds;
 let shownShot,shownClip,shownDuration,loading=false,playing=false,loop=0,position=0,drag;
 let waveformURL,waveformRequest,peaks;
 const waveforms=new Map();

 function drawWaveform() {
  const width=canvas.clientWidth,height=canvas.clientHeight;
  if(!width||!height)return;
  const ratio=window.devicePixelRatio||1;
  canvas.width=Math.round(width*ratio);
  canvas.height=Math.round(height*ratio);
  if(!peaks)return;
  const ctx=canvas.getContext('2d');
  ctx.scale(ratio,ratio);
  ctx.fillStyle='#85819e';
  const bars=Math.min(peaks.length,Math.max(1,Math.floor(width/3)));
  const step=width/bars;
  for(let i=0;i<bars;i++){
   const from=Math.floor(i*peaks.length/bars),to=Math.floor((i+1)*peaks.length/bars);
   let amplitude=0;
   for(let k=from;k<to;k++)amplitude=Math.max(amplitude,peaks[k]);
   const size=Math.max(1,amplitude*(height-8));
   ctx.fillRect(i*step+(step-1.5)/2,(height-size)/2,1.5,size);
  }
 }
 const observer=new ResizeObserver(drawWaveform);
 observer.observe(canvas);
 window.addEventListener('pagehide',event=>{
  if(event.persisted)return;
  observer.disconnect();
  waveformRequest?.abort();
 });

 function showWaveform(url) {
  if(url===waveformURL)return;
  waveformURL=url;
  waveformRequest?.abort();
  waveformRequest=null;
  peaks=waveforms.get(url);
  drawWaveform();
  track.dataset.waveform=peaks?'ready':url?'loading':'empty';
  if(!url||peaks)return;
  const request=new AbortController();
  waveformRequest=request;
  readWaveform(url,request.signal).then(result=>{
   if(request.signal.aborted)return;
   if(waveforms.size>=6)waveforms.delete(waveforms.keys().next().value);
   waveforms.set(url,result);
   peaks=result;
   track.dataset.waveform='ready';
   drawWaveform();
  }).catch(()=>{
   if(!request.signal.aborted)track.dataset.waveform='unavailable';
  });
 }
 function updatePosition(time,total) {
  position=time;
  track.style.setProperty('--drive-playhead',time/total*100+'%');
  playhead.setAttribute('aria-valuenow',time);
  playhead.setAttribute('aria-valuetext',seconds(time));
 }
 function stop() {
  playing=false;
  audio.pause();
  cancelAnimationFrame(loop);
  play.textContent='▶';
  play.title='播放';
  play.setAttribute('aria-label','播放驱动音频');
 }
 function tick() {
  if(!playing||!shownClip)return;
  const range=driveAudioRange(shownClip,shownDuration);
  updatePosition(Math.min(audio.currentTime,range.end),sourceDuration(shownClip));
  if(audio.currentTime>=range.end||audio.ended){stop();return}
  loop=requestAnimationFrame(tick);
 }
 function showSelection(clip) {
  const total=sourceDuration(clip);
  const gap=Math.min(.01,total);
  const editable=canEdit();
  track.style.setProperty('--drive-start',clip.start_seconds/total*100+'%');
  track.style.setProperty('--drive-end',clip.end_seconds/total*100+'%');
  const range=driveAudioRange(clip,shownDuration);
  if(!drag)updatePosition(clamp(position,clip.start_seconds,range.end),total);
  playhead.setAttribute('aria-valuemin',clip.start_seconds);
  playhead.setAttribute('aria-valuemax',range.end);
  start.disabled=end.disabled=!editable;
  for(const [handle,value,min,max] of [
   [start,clip.start_seconds,0,Math.max(0,clip.end_seconds-gap)],
   [end,clip.end_seconds,Math.min(total,clip.start_seconds+gap),total],
  ]){
   handle.setAttribute('aria-valuemin',min);
   handle.setAttribute('aria-valuemax',max);
   handle.setAttribute('aria-valuenow',value);
   handle.setAttribute('aria-valuetext',seconds(value));
   handle.title=handle.getAttribute('aria-label')+' '+seconds(value);
  }
  const previewSpeed=document.activeElement===speed&&speed.validity.valid?Number(speed.value):clip.speed_percent;
  const selected=(clip.end_seconds-clip.start_seconds)*100/previewSpeed;
  const timing=field('timing');
  timing.textContent=formatTime(selected)+' / '+seconds(total);
  timing.title='选中（变速后） '+seconds(selected)+' · 完整音频 '+seconds(total);
  timing.setAttribute('aria-label',timing.title);
  match.title='将当前分镜设为 '+seconds(selected);
 }
 function render() {
  const shot=getShot(),clip=shot?.drive_audio,enabled=!!clip?.enabled;
  const source=clip?mediaURL(clip.source):null;
  if(shot!==shownShot||clip!==shownClip||shot?.duration!==shownDuration||source!==audio.getAttribute('src')){
   stop();
   drag=undefined;
   if(source!==audio.getAttribute('src')){
    if(source)audio.src=source;
    else if(audio.hasAttribute('src')){audio.removeAttribute('src');audio.load()}
   }
   if(shot!==shownShot||clip?.source!==shownClip?.source)position=clip?.start_seconds||0;
   shownShot=shot;shownClip=clip;shownDuration=shot?.duration;
  }
  root.hidden=!shot;
  toggle.checked=enabled;
  toggle.disabled=!clip||loading||!canEdit();
  importButton.disabled=!shot||loading||!canEdit();
  importButton.textContent=loading?'导入中…':clip?'更换':'导入音频';
  const name=field('name');
  name.hidden=!clip;
  name.textContent=clip?(clip.original_name||clip.source.split('/').pop()):'';
  name.title=name.textContent;
  editor.hidden=!enabled;
  showWaveform(enabled?source:null);
  if(!enabled)return;
  speed.disabled=!canEdit();
  match.disabled=loading||!canEdit();
  if(document.activeElement!==speed)speed.value=String(clip.speed_percent);
  showSelection(drag?.clip||clip);
 }
 function change(clip,shot=getShot()) {
  if(!shot||!canEdit())return false;
  shot.drive_audio=clip;
  onChange();
  render();
  return true;
 }
 function setSelection(from,to) {
  const clip=getShot()?.drive_audio;
  if(!clip||!Number.isFinite(from)||!Number.isFinite(to)||from<0||from>=to||to>sourceDuration(clip))return false;
  if(from===clip.start_seconds&&to===clip.end_seconds)return canEdit();
  return change({...clip,start_seconds:from,end_seconds:to});
 }
 function shifted(clip,delta) {
  const total=sourceDuration(clip),length=clip.end_seconds-clip.start_seconds;
  const from=clamp(clip.start_seconds+delta,0,Math.max(0,total-length));
  return {...clip,start_seconds:from,end_seconds:Math.min(total,from+length)};
 }
 function moveSelection(delta) {
  const clip=getShot()?.drive_audio;
  if(!clip||!Number.isFinite(delta))return false;
  const next=shifted(clip,delta);
  return setSelection(next.start_seconds,next.end_seconds);
 }
 function seek(time) {
  if(!shownClip?.enabled||!Number.isFinite(time))return false;
  const range=driveAudioRange(shownClip,shownDuration);
  const next=clamp(time,shownClip.start_seconds,range.end);
  audio.currentTime=next;
  updatePosition(next,sourceDuration(shownClip));
  return true;
 }
 function setSpeed(percent) {
  const clip=getShot()?.drive_audio;
  if(!clip||!Number.isFinite(percent)||percent<25||percent>400||Math.abs(Math.round(percent*100)-percent*100)>1e-8)return false;
  return change({...clip,speed_percent:percent});
 }
 function trim(clip,handle,time) {
  const total=sourceDuration(clip),gap=Math.min(.01,total);
  const value=time>=total?total:Math.round(time*1000)/1000;
  return handle===start
   ?{...clip,start_seconds:clamp(value,0,Math.max(0,clip.end_seconds-gap))}
   :{...clip,end_seconds:clamp(value,Math.min(total,clip.start_seconds+gap),total)};
 }
 for(const handle of [start,end,playhead]){
  handle.onkeydown=event=>{
   const clip=shownClip;
   if(!clip||(handle!==playhead&&!canEdit()))return;
   const value=handle===playhead?position:handle===start?clip.start_seconds:clip.end_seconds;
   const step=event.shiftKey?.1:.01;
   const next={ArrowLeft:value-step,ArrowDown:value-step,ArrowRight:value+step,ArrowUp:value+step,Home:0,End:sourceDuration(clip)}[event.key];
   if(next===undefined)return;
   event.preventDefault();
   if(handle===playhead){seek(next);return}
   const edited=trim(clip,handle,next);
   setSelection(edited.start_seconds,edited.end_seconds);
  };
 }
 const timeAt=x=>(x-drag.left)*drag.secondsPerPixel;
 track.onpointerdown=event=>{
  if(!shownClip||drag||event.button!==0)return;
  const target=event.target;
  const trimHandle=target===start||target===end;
  const mode=trimHandle?'trim':target.closest('.drive-selection')&&canEdit()?'move':'click';
  if(trimHandle&&!canEdit())return;
  const bounds=track.getBoundingClientRect();
  track.setPointerCapture(event.pointerId);
  const secondsPerPixel=sourceDuration(shownClip)/bounds.width;
  drag={mode,id:event.pointerId,x:event.clientX,y:event.clientY,left:bounds.left,secondsPerPixel,
   target,time:target===start?shownClip.start_seconds:shownClip.end_seconds,clip:shownClip};
  if(mode==='trim')stop();
 };
 track.onpointermove=event=>{
  if(drag?.id!==event.pointerId)return;
  const pixels=event.clientX-drag.x;
  if(!drag.moved&&Math.hypot(pixels,event.clientY-drag.y)<3)return;
  if(!drag.moved){
   drag.moved=true;
   if(drag.mode!=='click')stop();
  }
  if(drag.mode==='click'||!canEdit())return;
  const delta=pixels*drag.secondsPerPixel;
  drag.clip=drag.mode==='trim'?trim(shownClip,drag.target,drag.time+delta):shifted(shownClip,Math.round(delta*1000)/1000);
  showSelection(drag.clip);
 };
 track.onpointerup=event=>{
  if(drag?.id!==event.pointerId)return;
  track.onpointermove(event);
  const {clip,mode,moved}=drag;
  const time=timeAt(event.clientX);
  drag=undefined;
  if(!moved&&mode!=='trim'){seek(time);return}
  if(mode==='click')return;
  if(!setSelection(clip.start_seconds,clip.end_seconds))render();
 };
 track.onlostpointercapture=event=>{
  if(drag?.id===event.pointerId){drag=undefined;render()}
 };
 toggle.onchange=()=>{const clip=getShot()?.drive_audio;if(clip)change({...clip,enabled:toggle.checked})};
 speed.oninput=()=>{if(shownClip)showSelection(shownClip)};
 speed.onchange=()=>{
  if(!shownClip)return;
  if(speed.reportValidity())setSpeed(Number(speed.value));
  else speed.value=String(shownClip.speed_percent);
 };
 speed.onblur=()=>{if(shownClip)showSelection(shownClip)};
 importButton.onclick=()=>file.click();
 function matchDuration(){
  const shot=getShot(),clip=shot?.drive_audio;
  if(!clip?.enabled||loading||drag||!canEdit())return false;
  return onMatchDuration(driveAudioRange(clip,shot.duration).selected);
 }
 match.onclick=matchDuration;
 async function importFile(selected){
  const shot=getShot(),project=getProject();
  if(Object.prototype.toString.call(selected)!=='[object File]'||!shot||loading||!canEdit())return false;
  loading=true;render();
  try {
   const media=await upload(selected);
   if(getProject()!==project||!hasShot(shot)||!canEdit())return false;
   if(!Number.isFinite(media.source_duration)||media.source_duration<=0)throw Error('无法读取音频时长');
   return change({...media,enabled:true,start_seconds:0,end_seconds:media.source_duration,speed_percent:100},shot);
  }catch(error){notice('导入驱动音频失败：'+error.message,true);return false}
  finally{loading=false;render()}
 }
 file.onchange=()=>{
  const selected=file.files?.[0];
  file.value='';
  return importFile(selected);
 };
 for(const zone of [root.querySelector('.shot-audio-options'),editor]){
  zone.title='拖入音频文件即可导入或更换';
  zone.ondragover=event=>{
   if(!event.dataTransfer.types.includes('Files'))return;
   event.preventDefault();
   event.stopPropagation();
   const ready=canEdit()&&!loading;
   event.dataTransfer.dropEffect=ready?'copy':'none';
   zone.classList.toggle('audio-hover',ready);
  };
  zone.ondragleave=event=>{
   if(!zone.contains(event.relatedTarget))zone.classList.remove('audio-hover');
  };
  zone.ondrop=event=>{
   event.preventDefault();
   event.stopPropagation();
   zone.classList.remove('audio-hover');
   const files=event.dataTransfer.files;
   if(files.length!==1||!file.accept.split(',').some(ext=>files[0].name.toLowerCase().endsWith(ext))){
    notice('请拖入一个音频文件（WAV、MP3、FLAC、OGG 或 M4A）。',true);
    return;
   }
   return importFile(files[0]);
  };
 }
 async function playSelection(){
  if(playing)return true;
  const clip=shownClip;
  if(!clip?.enabled)return false;
  const range=driveAudioRange(clip,shownDuration);
  audio.playbackRate=range.speed;
  audio.currentTime=position>=range.end?clip.start_seconds:position;
  playing=true;play.textContent='Ⅱ';play.title='暂停';
  play.setAttribute('aria-label','暂停驱动音频');
  try{
   await audio.play();
   if(!playing||shownClip!==clip)return false;
   tick();
   return true;
  }catch(error){
   if(shownClip===clip&&playing){stop();notice('无法播放驱动音频：'+error.message,true)}
   return false;
  }
 }
 play.onclick=()=>playing?stop():playSelection();
 audio.onended=()=>stop();
 const controls=Object.freeze({
  getState(){
   const shot=getShot(),clip=shot?.drive_audio;
   if(!clip)return null;
   const range=driveAudioRange(clip,shot.duration);
   return {shotId:shot.id,enabled:clip.enabled,startSeconds:clip.start_seconds,endSeconds:clip.end_seconds,
    speedPercent:clip.speed_percent,selectedSeconds:range.selected,totalSeconds:sourceDuration(clip),
    playheadSeconds:position,playing};
  },
  importFile,setSelection,moveSelection,seek,setSpeed,matchDuration,play:playSelection,pause:stop,
  setEnabled(enabled){
   const clip=getShot()?.drive_audio;
   return !!clip&&typeof enabled==='boolean'&&change({...clip,enabled});
  }
 });
 return {render,controls,get loading(){return loading}};
}
