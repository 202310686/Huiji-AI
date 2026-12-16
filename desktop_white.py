"""Chengbai presentation and meeting-list selection. No inference or writes."""
import re,json
from html import escape

VERSION='chengbai-v2'

def library_view(records,status='全部会议'):
    rows=[];identifiers=[]
    for record in records:
        stale=bool(record.get('minutes_stale'))
        ready=bool(str(record.get('minutes') or '').strip()) and not stale
        if status=='已整理' and not ready:continue
        if status=='待整理' and ready:continue
        title=str(record.get('title') or '').strip() or '未命名会议'
        label='纪要待更新' if stale else '已整理' if ready else '待整理'
        rows.append([title,str(record.get('updated') or '')[:16].replace('T',' '),label,record['id']])
        identifiers.append(record['id'])
    return rows,identifiers,f'{len(rows)} 场会议 · 点击任意一行打开，原始录音与历史版本保留。'

def selected_identifier(identifiers,index,row_value=None):
    # A click carries its rendered row's stable ID. An overlapping refresh may
    # have already reordered the server-side list by the time we handle it.
    if row_value is not None:
        if not isinstance(row_value,(tuple,list)) or len(row_value)!=4:raise ValueError('会议列表已变化，请刷新后重选。')
        identifier=row_value[3]
        if not isinstance(identifier,str) or not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('会议编号无效，请刷新列表。')
        return identifier
    if not isinstance(index,(tuple,list)) or len(index)!=2:raise ValueError('请点击会议列表中的一行。')
    row=index[0]
    if type(row) is not int or not 0<=row<len(identifiers):raise ValueError('会议列表已变化，请刷新后重选。')
    identifier=identifiers[row]
    if not isinstance(identifier,str) or not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('会议编号无效，请刷新列表。')
    return identifier

def refresh_library(query='',status='全部会议'):
    from meeting_history import History
    history=History()
    rows,identifiers,note=library_view(history.list(query),status)
    if history.errors:note+=f' 有 {len(history.errors)} 条记录暂时无法读取。'
    return library_html(rows),identifiers,note

def requested_identifier(payload):
    if not isinstance(payload,str) or len(payload)>512:raise ValueError('会议打开请求无效，请重新点击。')
    try:data=json.loads(payload)
    except ValueError:raise ValueError('会议打开请求无效，请重新点击。') from None
    identifier=data.get('id') if isinstance(data,dict) else None
    if not isinstance(identifier,str) or not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('会议编号无效，请刷新后重试。')
    return identifier

def library_html(rows):
    parts=['<div class="white-meeting-list"><div class="white-row-heading"><span>会议名称</span><span>最近更新</span><span>记录状态</span></div>']
    for title,updated,status,identifier in rows:
        if not re.fullmatch('[a-f0-9]{32}',str(identifier)):continue
        parts.append('<button type="button" class="white-meeting-row" data-meeting-id="'+identifier+'" aria-label="打开会议：'+escape(title,quote=True)+'"><span class="white-row-title">'+escape(title)+'</span><time>'+escape(updated)+'</time><span class="white-row-status">'+escape(status)+'<span aria-hidden="true"> ›</span></span></button>')
    if not rows:parts.append('<div class="white-library-empty">没有符合条件的会议，可更换关键词或新建会议。</div>')
    parts.append('<div class="white-opening-status" data-white-opening-status role="status" aria-live="polite"></div></div>')
    return ''.join(parts)

LIBRARY_JS=r'''
const root=element;
root.addEventListener('click',event=>{
 const button=event.target.closest('[data-meeting-id]');
 if(!button||!root.contains(button))return;
 const message=root.querySelector('[data-white-opening-status]');
 const payload=JSON.stringify({id:button.dataset.meetingId,nonce:Date.now()+'-'+Math.random()});
 if(message)message.textContent='正在打开「'+button.querySelector('.white-row-title').textContent+'」…';
 trigger('click',{payload});
});
'''

CSS=r'''
/* Chengbai: shared production controls and reader, no simulated data. */
:root{color-scheme:light}
body{background:#fff!important;color:#25282f!important}
.gradio-container,.dark .gradio-container{
 --body-background-fill:#fff;--background-fill-primary:#fff;--background-fill-secondary:#f5f6f8;
 --block-background-fill:#fff;--block-border-color:#e7eaf0;--body-text-color:#25282f;
 --body-text-color-subdued:#727986;--block-title-text-color:#25282f;--block-label-text-color:#687180;
 --input-background-fill:#fff;--input-border-color:#e0e5ed;--input-text-color:#25282f;
 --input-placeholder-color:#969da8;--button-primary-background-fill:#2868da;
 --button-primary-background-fill-hover:#205bc5;--button-primary-border-color:#2868da;
 --button-primary-text-color:#fff;--button-secondary-background-fill:#fff;
 --button-secondary-background-fill-hover:#f5f7fa;--button-secondary-border-color:#e1e6ed;
 --button-secondary-text-color:#626d7c;--checkbox-background-color-selected:#2868da;
 background:#fff!important;padding:20px 40px 48px 260px!important;
 font-family:"Segoe UI","Microsoft YaHei UI","Microsoft YaHei",sans-serif!important;
}
.app-brand{width:214px!important;background:#f4f5f7!important;border-right-color:#e7eaf0!important;padding:24px!important;height:100px!important}
.brand-icon{display:flex!important;align-items:center;justify-content:center;background:transparent!important;color:#2868da!important;width:26px!important;flex-basis:26px!important;border-radius:0!important}
.brand-icon svg{width:26px;height:32px}.brand-name{color:#25282f!important;font-size:25px!important;letter-spacing:-1px!important}
.brand-lockup{gap:10px!important}.local-badge{left:25px!important;color:#7c8490!important;font-size:11px!important}
.local-badge i{background:#7f9f8b!important;width:5px!important;height:5px!important}
#huiji-navigation>.tab-wrapper{width:214px!important;background:#f4f5f7!important;border-right-color:#e7eaf0!important;padding:8px 16px 80px!important}
#huiji-navigation>.tab-wrapper>[role=tablist]{gap:6px!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button{font-size:13px!important;color:#7a8390!important;min-height:42px!important;padding:11px 13px!important;border-radius:7px!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button:hover{background:#e9edf3!important;color:#3d5b8a!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button.selected{background:#e5ebf5!important;color:#315b9c!important;box-shadow:none!important;font-weight:500!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button:before{width:17px!important;height:17px!important;flex-basis:17px!important;opacity:.85}
#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(2){background:#252a33!important;color:#fff!important;margin-bottom:14px!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(2):hover{background:#383f4a!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(2).selected{background:#2868da!important}
#startup-model-status{border-bottom:1px solid #edf0f4!important;min-height:38px!important;padding:0 0 14px!important;margin-bottom:24px!important}
#startup-model-status p{color:#8a929e!important;font-size:11px!important}
.home-intro{background:#fff!important;border:0!important;border-radius:0!important;min-height:0!important;padding:8px 0 18px!important;margin-bottom:0!important}
.home-intro h1{font-size:32px!important;letter-spacing:-1px!important;font-weight:600!important;color:#25282f!important;margin:8px 0 10px!important}
.home-intro .eyebrow{font-size:11px!important;color:#89919e!important;margin-bottom:0!important}
.home-intro p{color:#818a97!important;font-size:13px!important;line-height:1.9!important}
.home-route{display:none!important}.home-actions{gap:10px!important;margin:2px 0 26px!important;flex-wrap:wrap!important;max-width:680px!important}
.home-actions button{font-size:12px!important;min-height:38px!important;padding:9px 15px!important}
.page-heading{margin:4px 0 26px!important}.page-heading .eyebrow{color:#89919e!important;font-size:11px!important}
.page-heading h1{color:#25282f!important;font-size:29px!important;letter-spacing:-.6px!important;line-height:1.5!important;margin-bottom:8px!important}
.page-heading p{color:#818a97!important;font-size:13px!important}
.workspace-shell{gap:28px!important}.workspace-controls,.workspace-result{border:1px solid #e8ecf2!important;border-radius:12px!important;box-shadow:none!important;padding:24px!important;background:#fff!important}
.workspace-controls{background:#fafbfd!important}.panel-title h3,.prose h2,.prose h3{color:#343d4b!important}
.step-number{background:#eaf0fb!important;color:#5e7eb2!important;font-size:11px!important;border-radius:6px!important}
.panel-caption{color:#9299a5!important;font-size:11px!important}
button.primary{background:#2868da!important;border-color:#2868da!important;min-height:40px!important;box-shadow:none!important;font-size:13px!important}
button.primary:hover{background:#205bc5!important;border-color:#205bc5!important}
button.secondary{border-color:#e1e6ee!important;color:#677383!important;font-size:12px!important;background:#fff!important}
button.secondary:hover{background:#f3f6fa!important}
button:focus-visible,[role=tab]:focus-visible{outline:2px solid #477ddd!important;outline-offset:3px!important}
input:focus,textarea:focus{border-color:#91b2e8!important;box-shadow:0 0 0 2px #2868da0c!important}
input,textarea{color:#354050!important;font-size:13px!important}
.block>label,.block>label>span,[data-testid=block-label],.gradio-container [data-testid=block-info],.gradio-container [data-testid=block-label] span,.gradio-container .label-wrap{color:#727d8e!important;font-size:12px!important}
.gradio-container label.selected{background:#edf3fd!important;color:#355f9e!important;border-color:#c9d9f2!important}
.gradio-container label.selected span{color:#355f9e!important}
.gradio-container input[type=radio],.gradio-container input[type=checkbox]{accent-color:#2868da!important}
[role=tablist]{border-bottom-color:#e9edf3!important;gap:18px!important}
[role=tablist] button{background:none!important;color:#8b93a0!important;font-size:12px!important;border-radius:0!important;padding:10px 0!important}
[role=tablist] button.selected{background:none!important;color:#2868da!important;box-shadow:none!important;border-bottom:2px solid #2868da!important}
.status-panel textarea{background:#f4f7fc!important;color:#667a98!important;font-size:12px!important}
.timing-panel textarea{background:#f7f8fa!important;color:#85909f!important;font-size:12px!important}
.muted-note,.muted-note p{font-size:11px!important;line-height:1.9!important;color:#8a93a0!important}
.minutes-preview{border:0!important;padding:14px 4px!important;max-height:none!important;min-height:200px!important;background:#fff!important}
.minutes-preview .prose{color:#505e70!important;font-size:14px!important;line-height:2!important}
.meeting-detail-scope{color:#4c586a!important;font-size:14px!important;line-height:2!important}
.meeting-detail-scope h1{color:#28313f!important;font-size:26px!important;letter-spacing:-.5px!important;line-height:1.5!important}
.meeting-detail-scope h2{font-size:16px!important;color:#343f50!important;border-color:#edf0f4!important;margin-top:30px!important}
.meeting-detail-scope h3{color:#424f62!important;font-size:14px!important}
.meeting-detail-scope .detail-meta{gap:18px!important}
.meeting-detail-scope .detail-meta small,.meeting-detail-scope .asr-tag{color:#9099a7!important;font-size:11px!important}
.meeting-detail-scope .detail-meta strong{font-size:13px!important;color:#66758b!important}
.meeting-detail-scope .detail-note{color:#8590a0!important;background:#f6f8fb!important;font-size:12px!important;border:0!important;border-radius:7px!important}
.meeting-detail-scope .detail-topic{border-color:#e8edf4!important;border-radius:8px!important;background:white!important;padding:20px!important}
.meeting-detail-scope .detail-topic h3{color:#3e4f69!important}
.meeting-detail-scope .detail-seek{background:#eff4fc!important;color:#547cb9!important;border-color:#dbe6f6!important;font-size:11px!important}
.meeting-detail-scope .detail-copy{border-color:#e1e7f0!important;color:#7d8ba0!important;background:white!important;font-size:11px!important}
.meeting-detail-scope .asr-avatar{color:#6886b6!important;background:#edf2fa!important;border-radius:50%!important}
.meeting-detail-scope .asr-heading strong{color:#5376aa!important;font-size:12px!important;font-weight:500!important}
.meeting-detail-scope .asr-text{color:#4d5b6e!important;font-size:14px!important;line-height:2!important}
.meeting-detail-scope .asr-turn{border-bottom-color:#edf0f5!important;padding:22px 0!important}
.meeting-detail-scope .detail-quote{background:#f8faff!important;border-color:#a9c0e6!important}
.meeting-detail-scope .detail-byline{color:#8695ab!important}
.meeting-detail-scope th,.meeting-detail-scope td{border-color:#e8edf4!important;padding:13px 15px!important;font-size:13px!important}
.meeting-detail-scope th{background:#f6f8fb!important;color:#6e7e95!important;font-weight:500!important}
.meeting-detail-scope .detail-toolbar{color:#7a889c!important}
.meeting-detail-scope .detail-seek-message{color:#6f87a8!important}
.huiji-empty-report{background:#fbfcfe!important;border-color:#e2e9f3!important;min-height:290px!important}
.huiji-empty-report svg{color:#a0b4d2!important}.huiji-empty-report h3{color:#6f829e!important}.huiji-empty-report p{color:#8b97a8!important;font-size:13px!important}
#history-detail-audio,#new-detail-audio{background:#f5f7fa!important;border:1px solid #e9edf3!important;border-radius:10px!important;padding:14px!important}
#history-detail-audio .timestamps,#new-detail-audio .timestamps{font-size:11px!important;color:#8693a7!important}
#history-title{background:transparent!important;border:0!important;padding:0!important;margin-bottom:8px!important}
#history-title textarea,#history-title input{font-size:25px!important;font-weight:500!important;letter-spacing:-.5px!important;border:0!important;padding:4px 0!important;background:white!important;box-shadow:none!important;color:#2f3948!important}
#history-title label{font-size:11px!important;color:#9ba2ad!important}
#white-library-tools{gap:20px!important;align-items:center!important;border-bottom:1px solid #edf0f4!important;padding:0 0 16px!important}
#white-library-search{background:#f6f7fa!important;border-color:#f0f2f6!important;border-radius:8px!important}
#white-library-filter{border:0!important;background:transparent!important;padding:0!important}
#white-library-filter label{border:0!important;border-radius:6px!important;font-size:12px!important}
#white-library{border:0!important;background:white!important;padding:0!important;margin-top:8px!important}
#white-library table{border-collapse:collapse!important;table-layout:fixed!important;width:100%!important}
#white-library th{background:#fafbfd!important;color:#8b95a5!important;font-size:11px!important;border:0!important;border-bottom:1px solid #edf0f5!important;padding:13px 18px!important;text-align:left!important;font-weight:400!important}
#white-library td{background:white!important;border:0!important;border-bottom:1px solid #edf0f5!important;padding:23px 18px!important;font-size:13px!important;color:#58677d!important;line-height:1.8!important;cursor:pointer!important}
#white-library td:first-child{color:#354257!important;font-weight:500!important}
#white-library td:nth-child(2),#white-library td:nth-child(3){font-size:11px!important;color:#8a96a7!important}
#white-library tr:hover td{background:#f7faff!important}
#white-library-note{color:#8b96a6!important;font-size:11px!important;padding:14px 0!important}
.white-dashboard-note{font-size:11px;color:#8c96a5;line-height:1.9;padding:20px 0;border-top:1px solid #edf0f5}
#white-history-layout>.workspace-controls{background:#f9fafc!important}
@media(min-width:1100px){#white-history-layout>.workspace-controls{flex:1 1 220px!important;min-width:220px!important;max-width:260px!important}#white-history-layout>.workspace-result{flex:4 1 600px!important;min-width:0!important;border:0!important;padding:0 0 0 4px!important}}
@media(max-width:1100px){.gradio-container,.dark .gradio-container{padding:20px 24px 40px 238px!important}.workspace-shell{gap:18px!important}.workspace-controls,.workspace-result{padding:18px!important}#white-history-layout{flex-direction:column!important}#white-history-layout>.workspace-controls,#white-history-layout>.workspace-result{width:100%!important;min-width:0!important}}
@media(max-width:900px){.gradio-container,.dark .gradio-container{padding:16px 20px 30px!important}.app-brand{position:static!important;width:auto!important;height:auto!important;background:white!important;padding:8px 0 18px!important;border:0!important}.block:has(.app-brand){height:auto!important}.local-badge{position:static!important;margin-left:auto!important}.brand-name{font-size:23px!important}#huiji-navigation>.tab-wrapper{position:static!important;width:100%!important;height:auto!important;padding:0!important;background:white!important;border:0!important;margin-bottom:24px!important}#huiji-navigation>.tab-wrapper>[role=tablist]{flex-direction:row!important;flex-wrap:wrap!important;gap:5px!important}#huiji-navigation>.tab-wrapper>[role=tablist] button{width:auto!important;min-height:36px!important;padding:8px 11px!important;font-size:12px!important}#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(2),#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(5){margin:0!important}#startup-model-status{margin-bottom:12px!important}.workspace-shell{flex-direction:column!important}.workspace-shell>.workspace-controls,.workspace-shell>.workspace-result{width:100%!important;min-width:0!important}.home-intro h1{font-size:27px!important}#white-library-tools{flex-wrap:wrap!important}#white-library td{padding:17px 10px!important;font-size:12px!important}#white-library th{padding:10px!important}}
@media(max-width:540px){.gradio-container,.dark .gradio-container{padding:12px 14px 24px!important}.local-badge{display:none!important}.page-heading h1{font-size:25px!important}#white-library td:nth-child(2),#white-library th:nth-child(2){display:none!important}#white-library table{table-layout:auto!important}#white-library td:first-child{width:75%!important}.home-actions button{flex:1 1 130px!important}}
@media(prefers-reduced-motion:reduce){*,*:before,*:after{transition:none!important;animation:none!important;scroll-behavior:auto!important}}
'''

CSS+='''
/* Gradio 6 virtualized rows use div cells rather than tbody cells. */
#white-library .table-container,#white-library .table-wrap{border:0!important;border-radius:0!important;box-shadow:none!important}
#white-library .virtual-row{background:#fff!important;border-bottom:1px solid #edf0f5!important}
#white-library .virtual-row:hover{background:#f7faff!important}
#white-library .body-cell{border:0!important;background:transparent!important;padding:18px 16px!important;font-size:13px!important;line-height:1.8!important;color:#536278!important;cursor:pointer!important;min-height:65px!important}
#white-library .body-cell .cell-wrap{padding:0!important;min-height:22px!important}
#white-library .body-cell [role=button]{font:inherit!important;color:inherit!important;text-align:left!important;line-height:1.8!important}
#white-library .body-cell[data-col="0"]{font-weight:500!important;color:#354257!important}
#white-library .body-cell[data-col="1"],#white-library .body-cell[data-col="2"]{font-size:11px!important;color:#8794a7!important}
#white-library .header-table th{border:0!important;border-bottom:1px solid #edf0f5!important;background:#fafbfd!important}
#white-library .header-table th .cell-wrap{padding:0!important}
#white-library .header-table [role=button]{font-size:11px!important;color:#8b95a5!important;cursor:default!important;pointer-events:none!important}
#white-library .cell-menu-button,#white-library [aria-label="Select column"],#white-library [aria-label="Select row"]{display:none!important}
#white-library .body-cell.selected{box-shadow:inset 0 0 0 1px #b4c9eb!important}
#white-library .body-cell[data-col="3"],#white-library .header-cell[data-heading="3"]{display:none!important}
#white-library-filter input[type=radio]{position:absolute!important;opacity:0!important;width:1px!important;height:1px!important}
#white-library-filter label{padding:8px 12px!important;box-shadow:none!important}
#white-library-filter label.selected{background:#edf3fd!important;color:#3f6aaf!important}
#white-library-tools{gap:12px!important}
#white-library-filter .wrap{flex-wrap:nowrap!important}
#white-library-filter label{white-space:nowrap!important}
@media(max-width:540px){#white-library .body-cell{padding:16px 10px!important}#white-library .body-cell[data-col="1"]{display:none!important}}
'''

CSS+="""
#white-history-page>.page-heading{display:none!important}
#white-history-page .page-heading{display:none!important}
#white-history-layout{flex-direction:column!important;gap:18px!important}
#white-history-layout>.workspace-controls{flex:none!important;width:100%!important;max-width:none!important;min-width:0!important;padding:0!important;background:white!important;border:0!important}
#white-history-layout>.workspace-result{flex:none!important;width:100%!important;min-width:0!important;max-width:none!important;border:0!important;padding:0!important}
#history-title{order:-1!important}
#white-history-layout>.workspace-controls>details{border-color:#edf0f5!important;background:#fafbfd!important}
"""

CSS+="""
/* Reading canvas, compact player, and one coherent action group. */
.gradio-container,.dark .gradio-container{padding-top:14px!important}
#startup-model-status{min-height:28px!important;padding-bottom:10px!important;margin-bottom:20px!important}
#white-history-layout{gap:12px!important;max-width:980px!important;margin:0 auto!important}
#white-history-layout>.workspace-result{gap:14px!important}
#history-title{margin:0 0 2px!important}
#history-title textarea{font-size:27px!important;line-height:1.6!important}
#white-history-status{padding:10px 13px!important;border:1px solid #edf0f5!important;background:#f8faff!important;border-radius:8px!important}
#white-history-status textarea{padding:0!important;background:transparent!important;border:0!important;box-shadow:none!important;font-size:11px!important;line-height:1.75!important;min-height:38px!important}
#white-history-status label>[data-testid="block-info"]{display:none!important}
#history-regenerate-controls,#white-history-editor{border:1px solid #edf0f5!important;border-radius:8px!important;background:#fff!important}
#history-regenerate-controls>button,#white-history-editor>button{padding:10px 13px!important;font-size:12px!important;color:#71829b!important}
#white-history-editor .white-editor-actions{gap:10px!important;min-width:0!important}
#white-history-editor .white-editor-actions>.row{flex-wrap:nowrap!important;gap:10px!important}
#white-history-editor .white-editor-actions>button{align-self:flex-start!important;flex:none!important;width:auto!important;min-width:180px!important}
#white-history-editor p{font-size:11px!important;line-height:1.8!important;color:#8190a4!important}
#history-detail-audio,#new-detail-audio{padding:12px 16px!important;background:#f6f8fc!important}
#history-detail-audio .waveform-container,#new-detail-audio .waveform-container{margin-bottom:20px!important}
#history-detail-audio .controls,#new-detail-audio .controls{min-height:32px!important;height:32px!important;margin-top:4px!important;gap:10px!important}
#history-detail-audio .controls button,#new-detail-audio .controls button{width:26px!important;height:26px!important;min-height:26px!important;padding:4px!important;min-width:0!important}
#history-detail-audio .controls .playback,#new-detail-audio .controls .playback{width:38px!important}
#history-detail-audio .timestamps,#new-detail-audio .timestamps{min-height:28px!important;line-height:24px!important;margin:4px 0 0!important;padding:2px 0!important;overflow:visible!important}
#history-detail-audio .subtitle-display:empty,#new-detail-audio .subtitle-display:empty{display:none!important}
#history-reader{margin-top:4px!important}
#history-reader>[role=tablist],#history-reader>.tab-wrapper>[role=tablist]{margin-bottom:12px!important;padding-bottom:0!important;gap:24px!important}
#history-detail-report{margin-top:4px!important}
.meeting-detail-scope{max-width:860px!important;margin:0 auto!important}
.meeting-detail-scope .detail-toolbar{padding:6px 0 12px!important;gap:12px!important;flex-wrap:wrap!important}
.meeting-detail-scope h1{font-size:24px!important;margin:0 0 8px!important}
.meeting-detail-scope h2{margin:26px 0 14px!important;font-size:16px!important}
.meeting-detail-scope .detail-meta{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:12px 24px!important;margin-bottom:18px!important}
.meeting-detail-scope .detail-topic{padding:16px 18px!important;margin:12px 0!important}
.meeting-detail-scope p{line-height:1.95!important}
.home-actions{margin-bottom:20px!important}
#white-library .body-cell{min-height:60px!important;padding:16px!important}
#white-library-tools{align-items:center!important}
#white-library-search{padding:0!important;background:transparent!important;border:0!important}
#white-library-search input{padding:10px 13px!important;background:#f6f7fa!important;box-shadow:none!important}
@media(max-width:900px){#white-history-layout{gap:10px!important}.meeting-detail-scope{max-width:none!important}#history-title textarea{font-size:24px!important}.meeting-detail-scope .detail-meta{gap:10px 14px!important}#white-history-editor .white-editor-actions>.row{flex-wrap:wrap!important}}
@media(max-width:540px){.meeting-detail-scope .detail-meta{grid-template-columns:1fr!important}#history-detail-audio,#new-detail-audio{padding:10px!important}}
"""

CSS+="""
.white-meeting-list{width:100%;border-top:1px solid #edf0f5;margin-top:12px}
.white-row-heading,.white-meeting-row{display:grid;grid-template-columns:minmax(0,55fr) minmax(0,27fr) minmax(0,18fr);gap:14px;align-items:center;width:100%;text-align:left}
.white-row-heading{padding:13px 16px;background:#fafbfd;color:#8b95a5;font-size:11px;border-bottom:1px solid #edf0f5}
button.white-meeting-row{background:#fff!important;border:0!important;border-bottom:1px solid #edf0f5!important;border-radius:0!important;box-shadow:none!important;padding:19px 16px!important;min-height:62px!important;color:#354257!important;cursor:pointer!important;font:inherit;line-height:1.8}
button.white-meeting-row:hover{background:#f5f8fd!important}
button.white-meeting-row:focus-visible{outline:2px solid #6d98dd!important;outline-offset:-2px!important;background:#f5f8fd!important}
.white-row-title{font-size:13px;font-weight:500;overflow-wrap:anywhere}
.white-meeting-row time,.white-row-status{font-size:11px;color:#8794a7;font-variant-numeric:tabular-nums}
.white-row-status{display:flex;align-items:center;justify-content:space-between}
.white-row-status>span{font-size:17px;color:#99a8bc}
.white-opening-status{font-size:12px;line-height:1.8;color:#547cb6;padding:10px 16px;min-height:38px}
.white-opening-status:empty{padding:0;min-height:0}
.white-library-empty{padding:40px 16px;font-size:13px;color:#8a97aa}
@media(max-width:600px){.white-row-heading,.white-meeting-row{grid-template-columns:minmax(0,1fr) 95px;gap:10px}.white-row-heading>span:nth-child(2),.white-meeting-row time{display:none}button.white-meeting-row{padding:17px 10px!important}.white-row-title{font-size:12px}}
"""
