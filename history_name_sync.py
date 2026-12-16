"""Versioned name refresh followed by minutes regeneration."""
import json,os,subprocess,time
from pathlib import Path
from uuid import uuid4
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent));WORKER=ROOT/'run_name_sync.py'

def match_events(history,record):
    from trial_core import stop_process_tree
    from meeting_ui import worker_environment
    job=history.folder(record['id'])/'name-sync'/uuid4().hex;job.mkdir(parents=True)
    request=job/'request.json';output=job/'result.json';logfile=job/'worker.log'
    request.write_text(json.dumps(dict(record_id=record['id'],source=record['transcript'],threshold=record.get('sync_threshold'),margin=record.get('sync_margin')),ensure_ascii=False),encoding='utf-8')
    command=[str(ROOT/'env-qwen/Scripts/python.exe'),'-u',str(WORKER),'--request',str(request),'--output',str(output),'--parent-pid',str(os.getpid())]
    process=None;started=time.monotonic()
    try:
        with logfile.open('w',encoding='utf-8') as log:
            process=subprocess.Popen(command,cwd=ROOT,env=dict(worker_environment(),ASR_APP_ROOT=str(ROOT)),stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            while process.poll() is None:
                if time.monotonic()-started>600:raise RuntimeError('姓名更新超过10分钟，已停止；原纪要保留。')
                progress='正在使用当前声纹库更新未确认姓名。'
                for line in logfile.read_text(encoding='utf-8',errors='replace').splitlines():
                    try:progress=json.loads(line).get('progress',progress)
                    except (ValueError,TypeError):pass
                yield dict(progress=progress);time.sleep(1)
        if process.returncode!=0 or not output.is_file():
            lines=logfile.read_text(encoding='utf-8',errors='replace').strip().splitlines();raise RuntimeError(lines[-1] if lines else '姓名更新失败，原纪要保留。')
        yield dict(result=json.loads(output.read_text(encoding='utf-8')))
    finally:
        if process is not None and process.poll() is None:stop_process_tree(process);process.wait(timeout=10)

def synchronize(history,identifier,title,source,minutes,revision,model,matcher=None,generator=None,threshold=None,margin=None):
    from meeting_history import digest
    from meeting_name_sync import apply_names,unknown_labels
    from minutes_presentation import save_evidence
    from processing_time import duration
    if matcher is None:matcher=match_events
    if generator is None:
        from minutes_ui import generate_minutes
        generator=generate_minutes
    start=time.monotonic();record=history.open(identifier);old_files=[]
    if record['revision']!=revision:raise ValueError('会议已在其他页面更新，请重新打开；没有覆盖其他修改。')
    if source!=record['transcript'] or title!=record['title']:record=history.save_transcript(identifier,title,source,record['revision'])
    if minutes!=record['minutes']:record=history.save_minutes(identifier,minutes,record['transcript'],record['revision'])
    old_files=history.exports(record);current_files=old_files
    def event(status,**extra):return dict(status=status,record=record,files=current_files,metrics={},**extra)
    yield event('当前草稿已保存，旧版本保留。正在更新未确认姓名，不重新语音转文字。')
    result=dict(record_id=identifier,source_hash=digest(record['transcript']),mapping={},asr_reused=True)
    if unknown_labels(record['transcript']):
        result=None
        for update in matcher(history,dict(record,sync_threshold=threshold,sync_margin=margin)):
            if 'result' in update:result=update['result']
            else:yield event(update.get('progress','正在更新姓名。'))
        if not result or result.get('record_id')!=identifier or result.get('source_hash')!=digest(record['transcript']) or result.get('asr_reused') is not True:raise ValueError('姓名更新结果与当前会议文字不对应，未采用。')
    revised,count=apply_names(record['transcript'],result['mapping']);naming_seconds=time.monotonic()-start
    if not count and record['minutes'] and not record['minutes_stale']:
        yield event('没有可可靠更新的姓名；原纪要保留。过短、重叠或分数不足的片段不会强行认人，可在“批量修改说话人姓名”中人工核对。' if unknown_labels(record['transcript']) else '当前文字稿没有未确认姓名，纪要已与文字稿同步，无需重复生成。');return
    # Optimistic version check also catches an edit made while matching ran.
    if count:
        before=record;record=history.save_transcript(identifier,record['title'],revised,record['revision']);current_files=list(dict.fromkeys(old_files+history.exports(record)))
        from meeting_name_resolutions import save_resolutions
        resolution_warning=save_resolutions(history,before,record,result['mapping'],'voiceprint')
        if resolution_warning:yield event(resolution_warning)
    naming_revision=record['revision'];generated=False;minute_started=time.monotonic()
    yield event((f'已更新{count}处姓名，' if count else '使用当前已修订文字稿，')+'正在重新生成纪要。')
    for status,new_minutes,metrics,files in generator(record['transcript'],model):
        if files and new_minutes.strip() and not metrics.get('possibly_truncated'):
            record=history.save_minutes(identifier,new_minutes,record['transcript'],naming_revision)
            metrics=dict(metrics);metrics['name_sync']=dict(updated_prefixes=count,asr_reused=True,naming_seconds=naming_seconds,minutes_seconds=time.monotonic()-minute_started,total_seconds=time.monotonic()-start,prior_revision=naming_revision-1,matching_settings=result.get('matching_settings',[]))
            warning=save_evidence(history,record,metrics);new_files=history.exports(record);generated=True
            yield dict(status=(f'已更新{count}处姓名，' if count else '已同步当前文字稿，')+f'并重新生成、保存纪要。未重新转写录音。姓名更新：{duration(naming_seconds)}；生成纪要：{duration(time.monotonic()-minute_started)}。旧版可从下载文件查看。'+warning,record=record,files=list(dict.fromkeys(old_files+new_files)),metrics=metrics)
        elif not generated:yield event(status+' 姓名已更新；旧纪要保留并标记需更新。')
    if not generated:yield event('姓名已更新，但新纪要未成功生成；旧纪要及旧版本均保留，已标记需重新生成。')
