"""One-click recording -> transcript -> minutes; retain versioned evidence."""
from speaker_policy import DEFAULT_THRESHOLD
from meeting_history import History
import re
from processing_time import ProcessingClock,timing_text

MODEL='qwen3:4b-instruct-2507-q4_K_M'

def finish_meeting(events,history=None,generate=None,model=None):
    from minutes_ui import generate_minutes
    history=history or History();generate=generate or generate_minutes
    final=None;clock=ProcessingClock()
    def emit(minutes='',metrics=None):
        detail=dict(metrics or {});detail['timing']=clock.snapshot()
        from minutes_control import current as pause_control
        paused=pause_control().paused_seconds() if pause_control() else 0
        if paused:
            detail['timing']['total_seconds']=max(0,detail['timing']['total_seconds']-paused)
            if detail['timing']['minutes_seconds'] is not None:detail['timing']['minutes_seconds']=max(0,detail['timing']['minutes_seconds']-paused)
            detail['timing']['paused_seconds']=paused
        from meeting_processing import current
        if current():detail['processing_options']=dict(current())
        values=list(final);values[4]=dict(values[4] or {},timing=detail['timing'])
        values[1]=values[1].split('\n本次耗时｜',1)[0]+'\n'+timing_text(detail['timing'])
        return tuple(values)+(minutes,detail)
    for event in events:
        final=list(event)
        original=final[1];final[4]=dict(final[4] or {},processing_status=original)
        if not final[5] and not any(word in original for word in ['未完成','未创建','暂停','失败','超时']):
            match=re.search(r'已保存(\d+)/(\d+)段',original)
            current=re.search(r'第(\d+)/(\d+)段',original)
            if match:done,total=map(int,match.groups())
            elif current:
                number,total=map(int,current.groups());done=number-1
            else:done=total=0
            final[1]=original+'\n'+(f'已完成约{done*100//total}%的录音；完成后自动生成纪要。' if total else '完成转写后自动生成纪要。')
        # Intermediate outputs clear the previous meeting's minutes.
        if final[5]:final[1]='转写及人物匹配已完成，正在准备会议纪要。'
        yield emit()
    if final is None or not final[5]:return
    clock.speech_done(reused='已读取保存结果' in original)
    identifier=final[0]
    try:
        record=history.open(identifier)
        # Use the current archived text, including any saved corrections.
        source=record['transcript'].strip();revision=record['revision']
        final[3]=source
        if record['minutes'] and not record['minutes_stale']:
            final[1]='已读取保存的会议纪要；未覆盖已有内容。'
            final[5]=history.exports(record)
            from minutes_presentation import load_evidence
            clock.finish()
            yield emit(record['minutes'],load_evidence(history,record));return
        if not source:
            final[1]='未检测到可供整理的转写文字，录音与处理记录已保留，不生成虚构纪要。'
            clock.finish();yield emit();return
        final[1]='转写已自动保存，正在生成会议纪要，无需手动打开转写记录。'
        clock.start_minutes();yield emit()
        last=None
        from minutes_models import default_model
        for status,minutes,metrics,files in generate(source,model or default_model()):
            last=(status,minutes,metrics,files)
            final[1]='正在生成纪要：'+status.split('\n生成纪要耗时：',1)[0]
            yield emit(minutes,metrics)
        clock.finish()
        if last is None or not last[3] or not last[1].strip() or last[2].get('possibly_truncated'):
            final[1]='转写已保留；纪要未完成或被截断。可点击“重试纪要”，无需重新转写。'+(' '+last[0] if last else '')
            yield emit((last[1] if last else ''),(last[2] if last else {}));return
        try:
            record=history.save_minutes(identifier,last[1],source,revision)
        except (ValueError,OSError) as exc:
            final[1]=f'纪要未保存：{exc}；转写已保留，可打开会议记录查看或重试。'
            yield emit(last[1],last[2]);return
        from minutes_presentation import save_evidence
        last[2]['timing']=emit(metrics=last[2])[7]['timing']
        from meeting_processing import current
        if current():last[2]['processing_options']=dict(current())
        final[1]='整场会议纪要已生成并自动保存。'+last[0].split('\n生成纪要耗时：',1)[0]+save_evidence(history,record,last[2])
        try:final[5]=history.exports(record)
        except (OSError,ValueError) as exc:final[1]+=f' 下载文件暂未生成：{exc}'
        yield emit(record['minutes'],last[2])
    except Exception as exc:
        final[1]=f'转写已保留；纪要未完成：{exc}。可点击“重试纪要”。'
        clock.finish();yield emit()

def create_automatic_meeting(title,audio,scope='all',selected=None,threshold=DEFAULT_THRESHOLD,margin=.1,compute_mode=None,model=None,asr_engine=None):
    from desktop_core import create_meeting
    from meeting_processing import validate,run_selected
    from long_meeting_ui import display
    try:options=validate(compute_mode,model,asr_engine)
    except Exception as exc:
        yield display('',f'未创建：{exc}')+('',{});return
    yield from run_selected(finish_meeting(create_meeting(title,audio,scope,selected,threshold,margin),model=options['model']),options)

def resume_automatic_meeting(identifier,compute_mode=None,model=None,asr_engine=None):
    from desktop_core import resume_meeting
    from meeting_processing import validate,run_selected,saved
    from long_meeting_ui import display
    try:
        old=saved(identifier)
        options=validate(compute_mode or old.get('mode'),model or old.get('model'),asr_engine or old.get('asr_engine'))
        from long_meeting import folder
        job=folder(identifier)
        old_engine=old.get('asr_engine','moss')
        if options['asr_engine']!=old_engine and any(job.glob('chunks/*/named.json')) and not (job/'named.json').exists():
            raise ValueError('此会议已有已保存分段，请选择原来的转写方式继续，避免混用不同模型结果。')
    except Exception as exc:
        yield display(identifier,f'未恢复：{exc}')+('',{});return
    yield from run_selected(finish_meeting(resume_meeting(identifier),model=options['model']),options)

def create_trial_meeting(audio,scope='all',selected=None,threshold=DEFAULT_THRESHOLD,margin=.1,compute_mode=None,model=None,asr_engine=None):
    yield from create_automatic_meeting('',audio,scope,selected,threshold,margin,compute_mode,model,asr_engine)
