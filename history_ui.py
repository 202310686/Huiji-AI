"""Meeting archive/edit UI. No speech inference is needed to reopen drafts."""
from speaker_policy import DEFAULT_THRESHOLD
import gradio as gr
from meeting_history import History,speakers,rename_speaker
from meeting_labels import meeting_choices
HISTORY=History()
_reader_records={}

def reader_changed(identifier,request):
    if request is None:return False
    from minutes_control import _lock
    session=getattr(request,'session_hash',None)
    with _lock:return session in _reader_records and _reader_records[session]!=identifier

def download(record):
    try:return HISTORY.exports(record),''
    except (OSError,ValueError) as exc:return [],f' 数据已保存，但导出文件暂时失败：{exc}'

def info(record):
    from minutes_presentation import load_evidence
    from meeting_name_resolutions import current_result
    from meeting_core import naming_explanation
    current=current_result(HISTORY,record)
    rows=[[r['start'],r['end'],r['speaker'],r.get('name') or '未确认',r['text'],naming_explanation(r)] for r in current.get('segments',[])]
    return dict(updated=record['updated'],minutes_stale=record['minutes_stale'],original_warnings=record['warnings'],original_may_be_truncated=record['possibly_truncated'],review_required=True,minutes_evidence=load_evidence(HISTORY,record),current_matching_rows=rows)

def refresh_history(query=''):
    records=HISTORY.list(query)
    choices=meeting_choices(records)
    return gr.update(choices=choices,value=None),f'找到{len(records)}条记录。'+(f'有{len(HISTORY.errors)}条原始记录暂时无法读取，请检查原文件。' if HISTORY.errors else '')

def open_history(identifier,*,record=None):
    try:
        record=record if record is not None else HISTORY.open(identifier)
        files,export_warning=download(record)
        status='已打开；修改后请保存。'+(' 旧纪要已过期，请重新生成。' if record['minutes_stale'] else '')
        from meeting_name_sync import unknown_labels
        if unknown_labels(record['transcript']):status+=' 有未确认姓名；补录声纹后可点“更新姓名并重新生成纪要”。'
        metadata=info(record)
        if record['minutes']:
            from history_timing import attach_time,record_timing
            status=attach_time(status,record_timing(HISTORY,record,metadata.get('minutes_evidence',{})),label='最近一次',unknown=True)
        return status+export_warning,record['title'],record['transcript'],record['minutes'],record['audio'],record['revision'],files,record['id'],gr.update(choices=speakers(record['transcript']),value=None),metadata
    except Exception as exc:return (f'未打开：{exc}',)+tuple(gr.skip() for _ in range(9))

def save_history(identifier,title,text,revision,request:gr.Request=None):
    if reader_changed(identifier,request):return ('已切换会议，原页面排队保存已取消。',)+tuple(gr.skip() for _ in range(4))
    try:
        record=HISTORY.save_transcript(identifier,title,text,revision)
        files,export_warning=download(record)
        message='会议名称及转写修订稿已保存。'+(' 原纪要已标记过期，请重新生成。' if record['minutes_stale'] else '')
        return message+export_warning,record['revision'],files,info(record),gr.update(choices=speakers(record['transcript']),value=None)
    except Exception as exc:return f'未保存：{exc}',gr.skip(),gr.skip(),gr.skip(),gr.skip()

def rename_draft(text,old,new):
    try:
        revised,count=rename_speaker(text,old,new)
        return revised,gr.update(choices=speakers(revised),value=new),f'草稿中已修改{count}处说话人前缀；请点击“保存会议名称及转写”。'
    except Exception as exc:return gr.skip(),gr.skip(),str(exc)

def save_minutes_draft(identifier,minutes,source,revision,request:gr.Request=None):
    if reader_changed(identifier,request):return ('已切换会议，原页面排队保存已取消。',)+tuple(gr.skip() for _ in range(3))
    try:
        record=HISTORY.save_minutes(identifier,minutes,source.strip(),revision)
        files,export_warning=download(record)
        return '纪要草稿已保存，内容仍需核对。'+export_warning,record['revision'],files,info(record)
    except Exception as exc:return f'未保存：{exc}',gr.skip(),gr.skip(),gr.skip()

def _uncontrolled_regenerate_history(identifier,title,source,revision,model):
    from minutes_ui import generate_minutes
    try:
        source=source.strip()
        record=HISTORY.save_transcript(identifier,title,source,revision)
        revision=record['revision']
        files,export_warning=download(record)
        yield '转写已保存，正在生成纪要。'+export_warning,gr.skip(),{},files,revision,info(record)
        for status,minutes,metrics,files in generate_minutes(source,model):
            if files:
                record=HISTORY.save_minutes(identifier,minutes,source,revision)
                from minutes_presentation import save_evidence
                evidence_warning=save_evidence(HISTORY,record,metrics)
                revision=record['revision']
                files,export_warning=download(record)
                yield status+' 已保存到当前会议。'+export_warning+evidence_warning,minutes,metrics,files,revision,info(record)
            else:yield status,minutes,metrics,gr.skip(),revision,info(record)
    except Exception as exc:yield f'未完成：{exc}',gr.skip(),{},gr.skip(),revision,gr.skip()

def _uncontrolled_sync_history_names(identifier,title,source,minutes,revision,model,threshold=DEFAULT_THRESHOLD,margin=.10):
    from history_name_sync import synchronize
    try:
        for event in synchronize(HISTORY,identifier,title,source,minutes,revision,model,threshold=threshold,margin=margin):
            r=event['record']
            yield event['status'],r['transcript'],r['minutes'],event['metrics'],event['files'],r['revision'],gr.update(choices=speakers(r['transcript']),value=None),info(r)
    except Exception as exc:yield f'姓名同步未完成：{exc} 已有录音和历史版本保留；若姓名已更新而纪要未生成，请根据当前文字稿重新生成。',*(gr.skip() for _ in range(7))

def _uncontrolled_confirm_history_name(identifier,title,source,minutes,revision,model,old,new):
    from history_name_sync import synchronize
    from meeting_history import digest
    try:
        before=HISTORY.open(identifier);resolution_saved=False
        source,count=rename_speaker(source,old,new)
        if not count:raise ValueError('没有找到所选说话人。')
        def manual_only(history,record):yield dict(result=dict(record_id=record['id'],source_hash=digest(record['transcript']),mapping={},asr_reused=True))
        for event in synchronize(HISTORY,identifier,title,source,minutes,revision,model,matcher=manual_only):
            r=event['record'];metrics=dict(event['metrics'])
            if not resolution_saved:
                from meeting_name_resolutions import save_resolutions
                warning=save_resolutions(HISTORY,before,r,{old:new},'manual');event['status']+=warning;resolution_saved=True
            if metrics.get('name_sync'):
                metrics['name_sync']['manual_confirmation']=dict(previous_label=old,confirmed_name=new,updated_prefixes=count)
                from minutes_presentation import save_evidence
                save_evidence(HISTORY,r,metrics)
            yield event['status'],r['transcript'],r['minutes'],metrics,event['files'],r['revision'],gr.update(choices=speakers(r['transcript']),value=None),info(r)
    except Exception as exc:yield f'人工确认未完成：{exc} 已有记录和旧版本保留。',*(gr.skip() for _ in range(7))

def _regenerate_current(identifier,title,source,revision,model,mode):
    from history_regeneration import regenerate
    for event in regenerate(identifier,title,source,revision,mode,model,history=HISTORY):
        r=event['record']
        if r is None:
            yield event['status'],*(gr.skip() for _ in range(9));continue
        yield event['status'],r['title'],r['transcript'],r['minutes'],event['metrics'],event['files'] or gr.skip(),r['revision'],r['id'],gr.update(choices=speakers(r['transcript']),value=None),info(r)

def regenerate_current(identifier,title,source,revision,model,mode,compute_mode,request:gr.Request):
    yield from selected_history(_regenerate_current(identifier,title,source,revision,model,mode),compute_mode,model,request,10,minutes_only=mode=='text',identifier=identifier)

def build_history_tab(gr,label='5. 会议记录',product=False,library=None,navigation=None):
    with gr.Tab(label,id='history' if product else None,elem_id='white-history-page' if product else None) as history_tab:
        gr.HTML('<div class="page-heading"><span class="eyebrow">回听与核对</span><h1>会议记录</h1><p>回听原声、修订文字，或用最新规则重新整理纪要。</p></div>')
        with gr.Row(elem_classes=['workspace-shell'],elem_id='white-history-layout' if product else None):
            with gr.Column(scale=1,min_width=270,elem_classes=['workspace-controls']):
                with gr.Accordion('切换或搜索会议',open=not product):
                    gr.Markdown('### 会议列表')
                    query=gr.Textbox(label='搜索',placeholder='会议名称或文字内容')
                    refresh=gr.Button('搜索 / 刷新',size='sm')
                    selection=gr.Dropdown(label='选择会议记录')
                    open_button=gr.Button('打开会议',variant='primary')
                    gr.Markdown('打开记录不会重新识别录音，历史版本会保留。',elem_classes=['muted-note'])
            with gr.Column(scale=3,min_width=360,elem_classes=['workspace-result']):
                status=gr.Textbox(label='记录状态',value='选择左侧会议，查看文字与纪要。',interactive=False,lines=2,max_lines=2,elem_id='white-history-status',elem_classes=['status-panel'])
                identifier=gr.Textbox(visible=False)
                revision=gr.Number(value=0,precision=0,visible=False)
                title=gr.Textbox(label='会议名称',elem_id='history-title')
                from meeting_processing import selection_view,initial_view
                from gpu_backend import settings as backend_settings
                from minutes_models import default_model
                from minutes_preload import initial_selection
                initial_mode,preferred_model=initial_selection(backend_settings()['mode'],default_model())
                with gr.Accordion('重新整理纪要 · 模型与处理设备',open=False,elem_id='history-regenerate-controls'):
                    gr.Markdown('### 更换模型并重新生成纪要')
                    with gr.Row():
                        compute_mode=gr.Radio(choices=[('Linux主机显卡（推荐）','gpu'),('Windows本机CPU','cpu')],value=initial_mode,label='纪要处理设备')
                        initial_model,initial_note=initial_view(initial_mode,preferred_model)
                        model=gr.Dropdown(choices=initial_model.get('choices',[]),value=initial_model.get('value'),label='纪要模型',allow_custom_value=False)
                    compute_note=gr.Markdown(initial_note)
                    from minutes_preload import bind_preload,prepare_chosen_model
                    preload_status=bind_preload(gr,compute_mode,model)
                    with gr.Row():
                        fresh_generate=gr.Button('使用所选模型重新生成纪要',variant='primary',elem_id='history-regenerate-selected-model')
                        refresh_models=gr.Button('刷新可用模型',size='sm')
                    gr.Markdown('先打开会议，再选择设备和模型。默认使用当前文字重新生成，无需重跑录音；生成成功后自动保存，旧纪要保留在历史版本中。',elem_classes=['muted-note'])
                changed_device=compute_mode.input(selection_view,[compute_mode,model],[model,compute_note],queue=False,api_name='history_processing_choices')
                changed_device.then(prepare_chosen_model,[compute_mode,model],[preload_status],concurrency_id='voiceprint',concurrency_limit=1,api_name=False,show_progress='hidden')
                refresh_models.click(selection_view,[compute_mode,model],[model,compute_note],queue=False,api_name='history_processing_refresh')
                audio=gr.Audio(label='录音回放',interactive=False,type='filepath',elem_id='history-detail-audio')
                from meeting_detail import build_seek
                build_seek(gr,audio,'history-detail-audio')
                detail_context=gr.State({})
                with gr.Tabs(elem_id='history-reader'):
                    with gr.Tab('会议纪要',id='minutes'):
                        with gr.Accordion('编辑纪要与生成控制',open=False,elem_id='white-history-editor'):
                            with gr.Column(elem_classes=['white-editor-actions']):
                                from minutes_control import build_buttons
                                build_buttons(gr,'history')
                                save_minutes=gr.Button('保存编辑后的纪要',size='sm')
                            with gr.Accordion('重新生成方式',open=False):
                                regenerate_mode=gr.Radio(choices=[('使用当前文字，只重新生成纪要','text'),('从原录音重新处理，另存新会议','audio')],value='text',label='处理方式')
                                gr.Markdown('每次点击都会重新运行模型。旧纪要保留，可在“版本对比”中查看。',elem_classes=['muted-note'])
                            from minutes_presentation import build_minutes_view
                            minutes=build_minutes_view(gr,'纪要草稿',lines=12,editable=True,preview=False)
                        from meeting_detail import build_report
                        detail_report=build_report(gr,detail_context,minutes,'history-detail-audio','history-detail-report')
                        with gr.Accordion('历史版本对比',open=False):
                            from history_regeneration_ui import build as build_comparison
                            comparison_refresh,comparison_inputs,comparison_outputs=build_comparison(gr,identifier)
                        generate=gr.Button('根据修订稿重新生成并保存纪要',visible=False)
                    with gr.Tab('文字记录',id='transcript'):
                        from meeting_detail import build_transcript
                        raw_view,raw_page,raw_speaker=build_transcript(gr,detail_context,'history-detail-audio','history-detail-transcript')
                        with gr.Accordion('人工修订与姓名核对（不改变ASR原文）',open=False):
                            transcript=gr.Textbox(label='文字修订稿',lines=16,max_lines=30,buttons=['copy'])
                            save=gr.Button('保存会议名称与文字',variant='primary')
                            gr.Markdown('文字修改后，旧纪要会标记为待更新。保存后可重新生成。',elem_classes=['muted-note'])
                            with gr.Accordion('核对或修改说话人姓名',open=False):
                                old=gr.Dropdown(label='选择说话人标签')
                                new=gr.Textbox(label='确认姓名或化名')
                                with gr.Row():
                                    rename=gr.Button('替换文字中的说话人',size='sm')
                                    confirm_name=gr.Button('确认姓名并同步纪要',size='sm')
                                gr.Markdown('仅替换每行开头的姓名，不改正文中提到的人名。')
                            with gr.Accordion('补录后重新匹配姓名',open=False):
                                gr.Markdown('复用已保存的转写，保留已确认或手工修订的姓名，匹配后重新生成纪要。')
                                sync_threshold=gr.Slider(.50,.90,value=DEFAULT_THRESHOLD,step=.01,label='最低相似度（不是准确率）')
                                sync_margin=gr.Slider(0,1,value=.10,step=.01,label='前两名最小分差')
                                sync_names=gr.Button('更新姓名并重新生成',size='sm')
                            from meeting_learning_ui import build as build_learning
                            learning_scan,learning_inputs,learning_outputs,learning_person=build_learning(gr,identifier)
                        with gr.Accordion('人物匹配与时间戳详情',open=False):
                            from timeline_view import build_timeline
                            current_rows=build_timeline(gr,['开始（秒）','结束（秒）','原说话人标签','当前姓名','原始识别文字','姓名依据'])
                with gr.Accordion('纪要依据与运行指标',open=False):metrics=gr.JSON()
                with gr.Accordion('记录核对提示',open=False):record_info=gr.JSON()
                downloads=gr.File(label='下载当前文字与纪要 · TXT / JSON',file_count='multiple',interactive=False,height=100)
        refresh.click(refresh_history,[query],[selection,status],concurrency_id='history_read',concurrency_limit=1,api_name='history_list')
        detail_outputs=[detail_context,detail_report,raw_view,raw_page,raw_speaker,current_rows,metrics]
        opening=open_button.click(open_history_browsing,[selection],[status,title,transcript,minutes,audio,revision,downloads,identifier,old,record_info]+detail_outputs,js="(...args) => {window.scrollTo({top:0,behavior:'instant'});return args;}",concurrency_id='history_read',concurrency_limit=1,api_name='history_open')
        opening.then(comparison_refresh,comparison_inputs,comparison_outputs,queue=False,api_name=False)
        opening.then(learning_scan,learning_inputs,learning_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name=False)
        from voiceprint_app import learning_people
        opening.then(learning_people,[],[learning_person],queue=False,api_name=False)
        if library is not None and navigation is not None:
            picked=library[0].click(open_library_event,[],[status,title,transcript,minutes,audio,revision,downloads,identifier,old,record_info]+detail_outputs+[selection,navigation,library[2]],concurrency_id='history_open',concurrency_limit=1,trigger_mode='always_last',api_name='desktop_open_meeting',show_progress='hidden',js="(...args) => {window.scrollTo({top:0,behavior:'instant'});return args;}")
            picked.then(comparison_refresh,comparison_inputs,comparison_outputs,queue=False,api_name=False)
            picked.then(learning_scan,learning_inputs,learning_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name=False)
            picked.then(learning_people,[],[learning_person],queue=False,api_name=False)
        updated=save.click(save_history,[identifier,title,transcript,revision],[status,revision,downloads,record_info,old],concurrency_id='voiceprint',concurrency_limit=1,api_name='history_save')
        updated.then(refresh_history_snapshot,[identifier],detail_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name=False)
        rename.click(rename_draft,[transcript,old,new],[transcript,old,status],queue=False,api_name='history_rename')
        regenerated=fresh_generate.click(regenerate_current,[identifier,title,transcript,revision,model,regenerate_mode,compute_mode],[status,title,transcript,minutes,metrics,downloads,revision,identifier,old,record_info],concurrency_id='voiceprint',concurrency_limit=1,api_name='history_regenerate_current')
        regenerated.then(refresh_history_snapshot,[identifier],detail_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name=False)
        regenerated.then(comparison_refresh,comparison_inputs,comparison_outputs,queue=False,api_name=False)
        updated=generate.click(regenerate_history,[identifier,title,transcript,revision,model,compute_mode],[status,minutes,metrics,downloads,revision,record_info],concurrency_id='voiceprint',concurrency_limit=1,api_name='history_generate_minutes')
        updated.then(refresh_history_snapshot,[identifier],detail_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name=False)
        updated=sync_names.click(sync_history_names,[identifier,title,transcript,minutes,revision,model,sync_threshold,sync_margin,compute_mode],[status,transcript,minutes,metrics,downloads,revision,old,record_info],concurrency_id='voiceprint',concurrency_limit=1,api_name='history_sync_names')
        updated.then(refresh_history_snapshot,[identifier],detail_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name=False)
        updated=confirm_name.click(confirm_history_name,[identifier,title,transcript,minutes,revision,model,old,new,compute_mode],[status,transcript,minutes,metrics,downloads,revision,old,record_info],concurrency_id='voiceprint',concurrency_limit=1,api_name='history_confirm_name')
        updated.then(refresh_history_snapshot,[identifier],detail_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name=False)
        updated=save_minutes.click(save_minutes_draft,[identifier,minutes,transcript,revision],[status,revision,downloads,record_info],concurrency_id='voiceprint',concurrency_limit=1,api_name='history_save_minutes')
        updated.then(refresh_history_snapshot,[identifier],detail_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name=False)
    return compute_mode,model,compute_note


def regenerate_history(identifier,title,source,revision,model,compute_mode,request:gr.Request):
    yield from selected_history(_uncontrolled_regenerate_history(identifier,title,source,revision,model),compute_mode,model,request,6,minutes_only=True,identifier=identifier)


def sync_history_names(identifier,title,source,minutes,revision,model,threshold,margin,compute_mode,request:gr.Request):
    yield from selected_history(_uncontrolled_sync_history_names(identifier,title,source,minutes,revision,model,threshold,margin),compute_mode,model,request,8,identifier=identifier)


def confirm_history_name(identifier,title,source,minutes,revision,model,old,new,compute_mode,request:gr.Request):
    yield from selected_history(_uncontrolled_confirm_history_name(identifier,title,source,minutes,revision,model,old,new),compute_mode,model,request,8,identifier=identifier)


PROCESSING_VERSION='history-devices-v1-20261106'
def selected_history(events,compute_mode,model,request,outputs,*,minutes_only=False,identifier=None):
    from meeting_processing import validate,run_selected
    from minutes_control import run
    def checked():
        from minutes_control import _lock
        session=getattr(request,'session_hash',None)
        with _lock:changed=identifier is not None and session in _reader_records and _reader_records[session]!=identifier
        if changed:
            close=getattr(events,'close',None)
            if close:close()
            yield ('已切换会议，原页面排队任务已取消；当前内容保留。',)+tuple(gr.skip() for _ in range(outputs-1));return
        try:options=validate(compute_mode,model,minutes_only=minutes_only)
        except Exception as exc:
            yield (f'未开始重新处理：{exc}',)+tuple(gr.skip() for _ in range(outputs-1));return
        for event in run_selected(events,options):
            from history_timing import attach_time,record_timing
            metric_index={10:4,8:3,6:2}.get(outputs)
            if metric_index is not None and len(event)>metric_index and isinstance(event[0],str):
                timed_metrics=event[metric_index]
                record_id=event[7] if outputs==10 and len(event)>7 and isinstance(event[7],str) else identifier
                if record_id:
                    try:timed_metrics=record_timing(HISTORY,HISTORY.open(record_id),timed_metrics)
                    except (OSError,ValueError,KeyError,TypeError):pass
                event=(attach_time(event[0],timed_metrics),)+tuple(event[1:])
            # Audio regeneration may intentionally switch to a newly saved
            # meeting. Keep subsequent actions bound to that displayed record.
            if outputs==10 and len(event)>7 and isinstance(event[7],str):
                from re import fullmatch
                if fullmatch('[a-f0-9]{32}',event[7]):
                    with _lock:_reader_records[session]=event[7]
            yield event
    yield from run(checked(),request,'history')

def open_history_browsing(identifier,request:gr.Request):
    # Only background preparation permits concurrent navigation. A running
    # history edit/generation still owns this reader until its final output.
    from minutes_control import _lock,_registry
    with _lock:
        if (getattr(request,'session_hash',None),'history') in _registry:
            return ('本页正在处理会议，请完成后再切换记录。',)+tuple(gr.skip() for _ in range(16))
        result=open_history_snapshot(identifier)
        session=getattr(request,'session_hash',None)
        _reader_records[session]=result[7]
        return result


DETAIL_VERSION='history-record-snapshot-v1-20261106'
def record_detail_snapshot(record,record_info=None):
    from meeting_detail import context_for_record,report_html,transcript_html,speaker_update
    data=context_for_record(HISTORY,record)
    metadata=record_info if record_info is not None else info(record)
    return data,report_html(data,record['minutes']),transcript_html(data)[0],1,speaker_update(data),metadata.get('current_matching_rows',[]),metadata.get('minutes_evidence',{})

def empty_detail_snapshot():
    from meeting_detail import report_html,transcript_html,speaker_update
    return {},report_html({},''),transcript_html({})[0],1,speaker_update({}),[],{}

def open_history_snapshot(identifier):
    try:
        record=HISTORY.open(identifier)
        base=open_history(identifier,record=record)
        if base[7]!=record['id']:raise ValueError('会议未能完整打开，请重试。')
        return base+record_detail_snapshot(record,base[9])
    except Exception as exc:
        # Clear every reader on failure, so another meeting never appears under the requested title.
        return (f'未打开：{exc}','','','',None,0,[],'',gr.update(choices=[],value=None),{})+empty_detail_snapshot()

def refresh_history_snapshot(identifier):
    try:return record_detail_snapshot(HISTORY.open(identifier))
    except Exception:return empty_detail_snapshot()


def open_library_event(evt:gr.EventData,request:gr.Request):
    data=evt._data if isinstance(evt._data,dict) else {}
    return open_library_record(data.get('payload',''),request)


def open_library_record(payload,request:gr.Request):
    """Open all detail fields atomically, directly from the clicked record ID."""
    from desktop_white import requested_identifier
    from meeting_labels import short_title
    try:
        chosen=requested_identifier(payload)
        result=open_history_browsing(chosen,request)
        if result[7]!=chosen:
            return tuple(result)+(gr.skip(),gr.skip(),result[0])
        selection=gr.update(choices=[(short_title(result[1]),chosen)],value=chosen)
        return tuple(result)+(selection,gr.update(selected='history'),'已打开会议，可回听录音、查看纪要和文字记录。')
    except Exception as exc:
        return tuple(gr.skip() for _ in range(19))+(f'未打开会议：{exc} 请重新点击或刷新列表。',)
