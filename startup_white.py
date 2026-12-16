"""Fast, dependency-free Chengbai startup reader and warm UI handover."""

WORKBENCH_HEAD=r'''<script>
(()=>{
 function ready(){
  const tabs=[...document.querySelectorAll('#huiji-navigation > .tab-wrapper [role="tab"]')];
  if(!tabs.some(tab=>tab.textContent.trim()==='新建会议'))return false;
  if(window.parent!==window)window.parent.postMessage({type:'huiji-workbench-ready'},location.origin);
  return true;
 }
 function watch(){if(ready())return;const observer=new MutationObserver(()=>{if(ready())observer.disconnect()});observer.observe(document.body,{childList:true,subtree:true,characterData:true});setTimeout(()=>observer.disconnect(),120000)}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',watch,{once:true});else watch();
 document.addEventListener('click',event=>{if(event.target.closest('#huiji-navigation > .tab-wrapper [role="tab"]'))window.scrollTo({top:0,behavior:'instant'})});
})();
</script>'''

def home_page():
    return r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>会记 · 本地会议助手</title><style>
*{box-sizing:border-box}html,body{margin:0;min-height:100%;background:#fff;color:#303946;font:14px "Segoe UI","Microsoft YaHei UI","Microsoft YaHei",sans-serif}button,input{font:inherit}button{cursor:pointer}button:focus-visible,input:focus-visible{outline:2px solid #6290db;outline-offset:3px}button:disabled{cursor:default;opacity:.55}.sidebar{position:fixed;inset:0 auto 0 0;width:214px;background:#f4f5f7;border-right:1px solid #e7eaf0;padding:30px 16px}.brand{display:flex;gap:10px;align-items:center;font-size:25px;font-weight:600;padding:3px 10px 38px;color:#25282f}.brand svg{width:25px;height:30px;color:#2868da}.nav{display:flex;align-items:center;gap:12px;width:100%;background:none;border:0;border-radius:7px;color:#7a8390;font-size:13px;text-align:left;padding:12px 13px;margin-bottom:6px}.nav svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.5}.nav.active{background:#e5ebf5;color:#315b9c}.nav.new{background:#252a33;color:white;margin-bottom:24px}.nav-separator{height:16px}.local{position:absolute;bottom:24px;left:25px;font-size:11px;color:#7c8490}.local:before{content:'';display:inline-block;width:5px;height:5px;border-radius:50%;background:#7f9f8b;margin-right:8px}main{margin-left:214px;padding:20px 40px 40px 46px;max-width:1600px}.loading-line{font-size:11px;color:#8a929e;padding:0 0 14px;border-bottom:1px solid #edf0f4;display:flex;align-items:center;justify-content:space-between;min-height:39px;margin-bottom:28px;gap:16px}.status-text{display:flex;align-items:center;gap:9px}.indicator{width:6px;height:6px;border-radius:50%;background:#87a6d7}.enter{background:#edf3fd;border:0;border-radius:6px;color:#426da9;padding:6px 11px;font-size:11px}.eyebrow{font-size:11px;color:#89919e;padding-top:8px}h1{font-size:32px;letter-spacing:-1px;font-weight:600;margin:8px 0 10px;color:#25282f}.subtitle{color:#818a97;font-size:13px;margin:0 0 26px;line-height:1.9}.actions{display:flex;gap:10px;margin-bottom:26px}.primary{background:#2868da;color:white;border:0;border-radius:8px;padding:11px 19px;font-size:12px}.secondary{background:none;color:#738095;border:0;padding:10px 16px;font-size:12px}.tools{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #edf0f4;padding-bottom:16px;gap:15px}.filter{font-size:12px;color:#3f6aaf;background:#edf3fd;border-radius:6px;padding:9px 12px}.search{font-size:12px;border:1px solid #edf0f5;background:#f6f7fa;color:#536278;border-radius:8px;padding:11px 14px;width:280px;max-width:50%;outline:0}.list{margin-top:10px;max-height:65vh;overflow:auto}.head,.record{display:grid;grid-template-columns:minmax(0,55fr) minmax(0,27fr) minmax(0,18fr);gap:12px;width:100%;padding:20px 16px;text-align:left;border:0;border-bottom:1px solid #edf0f5;background:white;color:#354257;line-height:1.8}.head{padding:13px 16px;font-size:11px;color:#8b95a5;background:#fafbfd}.record{font-size:13px}.record:hover{background:#f7faff}.record span{overflow-wrap:anywhere}.record small{font-size:11px;color:#8794a7}.note{font-size:11px;line-height:1.9;color:#8b96a6;margin:16px 0}.empty{padding:40px 16px;font-size:13px;color:#8b96a6}.reader{padding-top:15px}.reader h2{font-size:25px;font-weight:500;line-height:1.6;margin:10px 0 14px}.reader pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/2 "Segoe UI","Microsoft YaHei UI",sans-serif;max-width:860px;color:#556378}.reader details{margin-top:25px;color:#7d8ca1;font-size:12px}.back{border:0;background:none;color:#6181b3;padding:8px 0;font-size:12px}.error{color:#a86560;font-size:12px;line-height:1.8}.hidden{display:none!important}#workbench{position:fixed;inset:0;width:100%;height:100%;border:0;background:#fff;z-index:50;visibility:hidden;opacity:0;transition:opacity .16s ease}#workbench.visible{visibility:visible;opacity:1}@media(max-width:900px){.sidebar{width:180px}main{margin-left:180px;padding:20px 24px}.brand{font-size:23px}h1{font-size:27px}}@media(max-width:600px){.sidebar{position:static;width:100%;padding:16px;display:flex;align-items:center;gap:14px;border-right:0;border-bottom:1px solid #edf0f4}.brand{padding:0;font-size:22px}.nav,.local,.nav-separator{display:none}main{margin:0;padding:16px}.loading-line{margin-bottom:20px}h1{font-size:26px}.head,.record{grid-template-columns:minmax(0,1fr) 105px}.head span:last-child,.record small:last-child{display:none}.search{width:200px}.record{padding:16px 10px}}@media(prefers-reduced-motion:reduce){#workbench{transition:none}}
.capture-actions:not([hidden]){display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin:16px 0}#capture .actions{flex-wrap:wrap;margin-bottom:14px}</style></head><body><div id="shell"><aside class="sidebar"><div class="brand"><svg viewBox="0 0 28 32" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" aria-hidden="true"><path d="M4 11v10M10 5v22M16 8v16M22 13v6"/></svg>会记</div><button class="nav active" onclick="showList()"><svg viewBox="0 0 24 24"><path d="m3 10 9-7 9 7v10H3Z"/><path d="M9 20v-7h6v7"/></svg>会议首页</button><button class="nav new" onclick="newMeeting()"><svg viewBox="0 0 24 24"><rect x="8" y="3" width="8" height="12" rx="4"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3"/></svg>新建会议</button><button class="nav" onclick="showList()"><svg viewBox="0 0 24 24"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>会议记录</button><div class="nav-separator"></div><button class="nav" onclick="enterWorkbench('人员与声音')">人员与声音</button><button class="nav" onclick="enterWorkbench('设置')">设置</button><div class="local">本地会议工作台</div></aside><main><div class="loading-line"><span class="status-text"><i class="indicator"></i><span id="status" role="status" aria-live="polite">正在载入完整工作台，可先录音或查看已保存的会议。</span></span><button class="enter" id="enter" onclick="enterWorkbench()" disabled>正在准备</button></div><div id="library"><div class="eyebrow">我的工作空间</div><h1>把讨论，留在这里。</h1><p class="subtitle">录音、文字稿和会议纪要，在一处整理。</p><div class="actions"><button class="primary" onclick="newMeeting()">＋ 新建会议</button><button class="secondary" onclick="enterWorkbench('会议纪要')">从文字整理纪要</button></div><div class="tools"><span class="filter">全部会议</span><input class="search" id="search" aria-label="搜索会议" placeholder="搜索会议名称" oninput="renderRecords()"></div><div class="head"><span>会议名称</span><span>最近更新</span><span>查看记录</span></div><div class="list" id="records"><p class="empty">正在读取本地会议…</p></div><p class="note" id="count"></p></div><section class="reader hidden" id="capture">
<button class="back" onclick="showList()">‹ 返回会议列表</button>
<h2>新建会议</h2>
<div class="actions">
<button id="start-capture" class="primary" onclick="startCapture()">开始录音</button>
<button id="stop-capture" class="secondary" onclick="stopCapture()" disabled>停止录音</button>
<button id="pick-audio" class="secondary" onclick="el('capture-file').click()">选择录音文件</button>
<input id="capture-file" type="file" hidden accept="audio/*,.webm,.m4a,.opus,.mp4" onchange="if(this.files[0])setCapture(this.files[0]);this.value=''">
</div>
<p class="note" id="capture-status" role="status"></p>
<audio id="capture-preview" controls hidden></audio>
<div id="capture-actions" class="capture-actions" hidden>
<button id="continue-capture" class="primary" onclick="continueCapture()" disabled>继续到转写</button>
<button id="save-capture" class="secondary" onclick="saveCapture()" hidden>保存音频</button>
<button id="clear-capture" class="secondary" onclick="if(confirm('清除这段音频？'))setCapture(null)">清除音频</button>
</div></section><section class="reader hidden" id="reader"><button class="back" onclick="showList()">‹ 返回会议列表</button><h2 id="title"></h2><p class="note">已保存的会议 · 当前只读，编辑请进入完整工作台。</p><pre id="minutes"></pre><details id="source-box"><summary>查看会议文字</summary><pre id="source"></pre></details></section><p class="error" id="error" role="alert"></p><a class="back hidden" id="direct-entry" href="/?desktop_direct=1">直接打开完整工作台</a></main></div><iframe id="workbench" title="会记完整工作台" aria-hidden="true" tabindex="-1"></iframe><script>

const el=id=>document.getElementById(id);
let rows=[],ready=false,loadingFrame=false,frameTimer,frameFailed=false,pendingMeeting=null,recordRequest=0,pendingTab=null;
let recorder=null,recordingFile=null,mediaUrl=null,capturePending=false,transferring=false;

async function get(path){
 const response=await fetch(path,{cache:'no-store'});
 if(!response.ok)throw Error('暂未读取成功，请稍后重试。');
 return response.json();
}
function showPanel(name){
 for(const panel of ['library','reader','capture'])el(panel).classList.toggle('hidden',panel!==name);
 window.scrollTo(0,0);
}
function showList(){
 if(capturePending||recorder||recordingFile||transferring){showPanel('capture');return}
 pendingMeeting=null;pendingTab=null;recordRequest++;
 el('error').textContent='';
 showPanel('library');
}
function renderRecords(){
 const q=el('search').value.trim().toLowerCase();
 const visible=rows.filter(r=>r.title.toLowerCase().includes(q));
 el('records').replaceChildren();
 for(const r of visible){
  const button=document.createElement('button');button.className='record';
  const title=document.createElement('span');title.textContent=r.title;
  const date=document.createElement('small');date.textContent=r.updated.replace('T',' ').slice(0,16);
  const open=document.createElement('small');open.textContent='查看 ›';
  button.append(title,date,open);button.onclick=()=>openRecord(r.id);el('records').append(button);
 }
 if(!visible.length){
  const p=document.createElement('p');p.className='empty';
  p.textContent=rows.length?'没有找到符合条件的会议。':'还没有已保存的会议。';el('records').append(p);
 }
 el('count').textContent=visible.length+' 场会议 · 录音、文字与历史版本保留在本地。';
}
async function openRecord(id){
 if(!/^[a-f0-9]{32}$/.test(id))return;
 pendingMeeting=id;pendingTab=null;
 if(openFullRecord())return;
 const request=++recordRequest;
 el('error').textContent='';
 el('title').textContent='正在读取会议…';
 el('minutes').textContent='';
 el('source-box').open=false;el('source-box').hidden=true;
 showPanel('reader');
 try{
  const record=await get('/desktop/startup/records/'+id);
  if(request!==recordRequest)return;
  el('title').textContent=record.title;
  el('minutes').textContent=record.minutes||'这场会议还没有保存纪要。';
  el('source').textContent=record.transcript||'';
  el('source-box').hidden=!record.transcript;
 }catch(error){if(request===recordRequest)el('error').textContent=error.message}
}
async function listRecords(){try{rows=await get('/desktop/startup/records');renderRecords()}catch(error){el('error').textContent=error.message}}
function workbenchTab(title){
 const doc=el('workbench').contentDocument;
 return [...doc.querySelectorAll('#huiji-navigation > .tab-wrapper [role="tab"]')].find(tab=>tab.textContent.trim()===title);
}
function showWorkbench(){
 el('shell').hidden=true;
 const frame=el('workbench');
 frame.classList.add('visible');frame.removeAttribute('aria-hidden');frame.removeAttribute('tabindex');frame.focus();
}
function openFullRecord(){
 if(!ready||!pendingMeeting)return false;
 const button=el('workbench').contentDocument.querySelector('[data-meeting-id="'+pendingMeeting+'"]');
 if(!button)return false;
 pendingMeeting=null;recordRequest++;button.click();showWorkbench();return true;
}
function enterWorkbench(tab){
 if(capturePending||recorder||recordingFile||transferring){showPanel('capture');return}
 if(tab){pendingTab=tab;pendingMeeting=null;recordRequest++}
 if(frameFailed){loadWorkbench();return}
 if(!ready){
  if(tab)el('status').textContent='准备好后将打开「'+tab+'」。';
  return;
 }
 if(pendingMeeting&&!openFullRecord()){
  el('status').textContent='完整会议列表仍在载入，你可以继续查看。';
 }else if(!el('shell').hidden){
  if(pendingTab)workbenchTab(pendingTab)?.click();
  showWorkbench();
 }
}
function newMeeting(){
 if(ready){enterWorkbench('新建会议');return}
 recordRequest++;pendingMeeting=null;pendingTab='新建会议';
 el('error').textContent='';showPanel('capture');
}
function updateCapture(){
 el('start-capture').disabled=capturePending||Boolean(recorder||recordingFile);
 el('stop-capture').disabled=!recorder||recorder.state==='inactive';
 el('pick-audio').disabled=capturePending||Boolean(recorder||recordingFile);
 const actions=el('capture-actions');
 if(capturePending||recorder||recordingFile)el('direct-entry').classList.add('hidden');
 actions.hidden=!recordingFile;
 el('continue-capture').disabled=!ready||transferring;
 el('clear-capture').disabled=transferring;
 el('save-capture').hidden=typeof window.showSaveFilePicker!=='function';
}
function setCapture(file){
 if(mediaUrl)URL.revokeObjectURL(mediaUrl);
 recordingFile=file;
 mediaUrl=file?URL.createObjectURL(file):null;
 if(mediaUrl){
  el('capture-preview').src=mediaUrl;
 }else{el('capture-preview').removeAttribute('src')}
 el('capture-preview').hidden=!file;
 el('capture-status').textContent=file?(ready?'音频已就绪，可以继续处理。':'音频已就绪，工作台打开后可继续处理。'):'';
 updateCapture();
}
async function startCapture(){
 if(capturePending||recorder||recordingFile)return;
 capturePending=true;updateCapture();
 el('capture-status').textContent='正在打开麦克风…';
 let stream;
 try{
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw Error();
  stream=await navigator.mediaDevices.getUserMedia({audio:true});
  const active=new MediaRecorder(stream);
  const chunks=[];
  active.addEventListener('dataavailable',event=>{if(event.data.size)chunks.push(event.data)});
  active.addEventListener('stop',()=>{
   stream.getTracks().forEach(track=>track.stop());
   recorder=null;
   if(chunks.length){
    const type=active.mimeType||chunks[0].type||'audio/webm';
    const ext=type.includes('ogg')?'ogg':type.includes('mp4')?'m4a':'webm';
    const stamp=new Date().toISOString().slice(0,19).replace(/:/g,'-');
    setCapture(new File(chunks,'会议录音-'+stamp+'.'+ext,{type}));
   }else{el('capture-status').textContent='未收到音频，请检查麦克风后重试。';updateCapture()}
  });
  active.addEventListener('error',()=>{el('capture-status').textContent='麦克风录制中断，正在保留已录到的音频。';if(active.state!=='inactive')active.stop()});
  active.start(1000);recorder=active;
  el('capture-status').textContent='正在录音。工作台载入时会继续录制。';
 }catch(error){
  if(stream)stream.getTracks().forEach(track=>track.stop());
  el('capture-status').textContent='无法打开麦克风，请检查权限或选择已有录音。';
 }finally{capturePending=false;updateCapture()}
}
function stopCapture(){
 if(recorder&&recorder.state!=='inactive'){recorder.stop();updateCapture()}
}
async function saveCapture(){
 const file=recordingFile;
 if(!file||!window.showSaveFilePicker)return;
 try{
  const handle=await window.showSaveFilePicker({suggestedName:file.name});
  const output=await handle.createWritable();
  await output.write(file);await output.close();
  el('capture-status').textContent='音频已保存。';
 }catch(error){
  if(error.name!=='AbortError')el('capture-status').textContent='保存失败，音频仍保留在这一页。';
 }
}
async function waitForElement(find,timeout){
 const deadline=Date.now()+timeout;
 do{
  const result=find();
  if(result)return result;
  await new Promise(resolve=>setTimeout(resolve,100));
 }while(Date.now()<deadline);
 throw Error();
}
async function continueCapture(){
 if(!ready||!recordingFile||transferring)return;
 transferring=true;updateCapture();
 el('capture-status').textContent='正在把音频载入新建会议…';
 try{
  workbenchTab('新建会议').click();
  const doc=el('workbench').contentDocument;
  const input=await waitForElement(()=>doc.querySelector('#meeting-input-audio input[type=file]'),5000);
  const transfer=new DataTransfer();
  transfer.items.add(recordingFile);
  input.files=transfer.files;
  input.dispatchEvent(new Event('change',{bubbles:true}));
  await waitForElement(()=>{
   const audio=doc.querySelector('#meeting-input-audio audio');
   return audio&&!audio.error&&doc.querySelector('#meeting-input-audio button[aria-label="播放"]:not(:disabled), #meeting-input-audio button[aria-label="Play"]:not(:disabled)');
  },30000);
  setCapture(null);showWorkbench();
 }catch(error){el('capture-status').textContent='音频未能载入工作台，仍保留在这一页。请重试。'}
 finally{transferring=false;updateCapture()}
}
window.addEventListener('beforeunload',event=>{
 if(capturePending||recorder||recordingFile){event.preventDefault();event.returnValue=''}
});
window.addEventListener('message',event=>{
 if(event.origin!==location.origin||event.source!==el('workbench').contentWindow||event.data?.type!=='huiji-workbench-ready')return;
 clearTimeout(frameTimer);frameFailed=false;ready=true;
 el('direct-entry').classList.add('hidden');
 el('status').textContent='工作台已准备好。';
 el('enter').disabled=false;el('enter').textContent='进入工作台';
 if(recordingFile&&!transferring)el('capture-status').textContent='音频已就绪，可以继续处理。';
 updateCapture();
 if(!pendingMeeting&&el('capture').classList.contains('hidden'))enterWorkbench();
});
function frameFailure(){
 if(ready)return;
 frameFailed=true;loadingFrame=false;
 el('status').textContent='操作界面加载未完成，可继续查看会议或录音。';
 el('enter').disabled=false;el('enter').textContent='重新加载界面';
 if(!capturePending&&!recorder&&!recordingFile)el('direct-entry').classList.remove('hidden');
}
function loadWorkbench(){
 clearTimeout(frameTimer);frameFailed=false;loadingFrame=true;
 el('enter').disabled=true;el('enter').textContent='正在准备';
 el('status').textContent='正在载入完整工作台，可先录音或查看已保存的会议。';
 el('workbench').onerror=frameFailure;
 el('workbench').src='/?desktop_frame=1&attempt='+Date.now();
 frameTimer=setTimeout(frameFailure,45000);
}
async function poll(){
 try{
  const data=await get('/desktop/startup/status');
  if(data.error){el('status').textContent='完整工作台启动失败。可继续录音和查看会议。';return}
  if(data.ready&&!loadingFrame){loadWorkbench();return}
 }catch(error){}
 setTimeout(poll,250);
}
listRecords();poll();
</script></body></html>'''
