"""One LAN ASR producer and one serial CPU naming consumer, bounded to one future."""
from concurrent.futures import ThreadPoolExecutor
import json,time
VERSION='gpu-speech-overlap-v1-20261109'

def overlap(items,produce,name,commit,stop=lambda:None,waiting=lambda item:None):
    pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='meeting-names');pending=None
    def flush(pair):
        future,item=pair
        if not future.done():waiting(item)
        result=future.result(timeout=175);stop();commit(item,result);stop()
    try:
        for item in items:
            stop();request=produce(item);stop()
            if request is None:continue
            if pending is not None:flush(pending);pending=None
            pending=(pool.submit(name,request),item)
        if pending is not None:flush(pending);pending=None
    finally:
        if pending is not None and not pending[0].done():waiting(pending[1])
        pool.shutdown(wait=True,cancel_futures=True)

def run(task,job,pending,hotwords,stop,update,reusable_moss):
    """Same ASR retry/source checks and same names execute; only scheduling changes."""
    from long_meeting import write_json,verified_result,silence_result
    from gpu_backend import RemoteMossSession
    from moss_retry import transcribe_complete
    from run_meeting_names import execute
    session=None;started=time.monotonic();counts=dict(asr_new=0,asr_reused=0,named=0,silent=0);timing=dict(asr_requests_seconds=0.,cpu_naming_seconds=0.)
    def progress(phase,index):update(phase,index,parallel_names=True)
    def produce(item):
        nonlocal session
        index,chunk=item;directory=(job/chunk['audio']).parent;stop()
        silent=silence_result(job,chunk)
        if silent is not None:write_json(job/chunk['output'],silent);counts['silent']+=1;return None
        if not reusable_moss(job,chunk):
            if session is None:progress('loading',index);session=RemoteMossSession(stop,hotwords_snapshot=hotwords)
            progress('transcribing',index)
            asr_started=time.monotonic()
            result=transcribe_complete(session,job/chunk['audio'],chunk['sha256'],stop,lambda depth:progress('retrying_output_limit',index));stop()
            timing['asr_requests_seconds']+=time.monotonic()-asr_started
            write_json(directory/'moss.json',result)
            if result['possibly_truncated']:raise RuntimeError('分段识别可能被截断，未发布完整会议。')
            counts['asr_new']+=1
        else:counts['asr_reused']+=1
        request=dict(audio=str(job/chunk['audio']),sha256=chunk['sha256'],moss_result=str(directory/'moss.json'),selected=task['selected'],threshold=task['threshold'],margin=task['margin'])
        write_json(directory/'request.json',request);return request
    def commit(item,result):
        index,chunk=item;stop()
        if result.get('audio_sha256')!=chunk['sha256'] or result.get('possibly_truncated'):raise ValueError('人物匹配结果与分段音频不一致。')
        result['speech_pipeline']=dict(version=VERSION,overlap_enabled=True,naming_serial=True,memory_basis='shared_remote_asr_client_and_cpu_naming_process')
        write_json(job/chunk['output'],result)
        if verified_result(job,chunk) is None:raise ValueError('人物匹配结果未通过分段完整性校验。')
        (job/chunk['output']).with_suffix('.txt').write_text(result['transcript']+'\n\n说明：'+'；'.join(result['warnings']),encoding='utf-8-sig')
        timing['cpu_naming_seconds']+=result['naming_seconds'];counts['named']+=1
    try:overlap(pending,produce,execute,commit,stop,lambda item:progress('naming',item[0]))
    finally:
        if session is not None:session.close()
    report=dict(version=VERSION,wall_seconds=time.monotonic()-started,counts=counts,max_naming_workers=1,max_pending_naming=1,recognition_and_identity_rules='unchanged')
    report['validated_gpu_asr_responses']=getattr(session,'calls',0) if session is not None else 0
    report['timing']=dict(timing,overlapped_seconds_lower_bound=max(0,sum(timing.values())-report['wall_seconds']))
    write_json(job/'gpu-speech-pipeline.json',report)
    return report
