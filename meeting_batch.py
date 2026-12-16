"""Resumable meeting-wide worker orchestration with per-phase timeouts."""
import os,json,time,subprocess
from pathlib import Path
from uuid import uuid4
APP=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
WORKER=Path(__file__).resolve().parent/'meeting_batch_worker.py'

def run_task_batch(task,job):
    from long_meeting import verified_result,write_json
    from trial_core import stop_process_tree
    from meeting_ui import worker_environment
    process=None
    try:
        for mode,environment,timeout in [('moss','env-moss',600),('names','env-qwen',180)]:
            from gpu_backend import enabled
            if mode=='moss' and enabled():environment='env-qwen'
            attempt=uuid4().hex;progress_path=job/'batch-progress.json';phase_key=None;phase_started=time.monotonic()
            command=[str(APP/environment/'Scripts/python.exe'),'-u',str(WORKER),'--mode',mode,'--job',str(job),'--parent-pid',str(os.getpid()),'--attempt',attempt]
            env=worker_environment();env['ASR_APP_ROOT']=str(APP)
            logfile=job/f'batch-{mode}.log'
            with logfile.open('w',encoding='utf-8') as log:
                process=subprocess.Popen(command,cwd=APP,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
                while process.poll() is None:
                    if (job/'stop.request').exists():raise InterruptedError('已暂停')
                    progress={}
                    try:
                        progress=json.loads(progress_path.read_text(encoding='utf-8'))
                        if progress.get('attempt')!=attempt:progress={}
                    except (OSError,ValueError):pass
                    key=(progress.get('phase'),progress.get('chunk'))
                    if key!=phase_key:phase_key=key;phase_started=time.monotonic()
                    elapsed=time.monotonic()-phase_started
                    if elapsed>(180 if progress.get('parallel_names') and progress.get('phase')=='naming' else timeout):raise RuntimeError('语音处理阶段超时，已保存的识别结果可继续使用。')
                    completed=sum(verified_result(job,c) is not None for c in task['chunks'])
                    if task.get('completed')!=completed:task['completed']=completed;write_json(job/'task.json',task)
                    label={'loading':'加载语音模型（本场会议一次）','transcribing':'语音转文字','retrying_output_limit':'当前片段结果不完整或时间定位异常，正在自动缩短重试','naming':'匹配说话人','complete':'阶段已完成'}.get(progress.get('phase'),'准备语音处理')
                    if progress.get('parallel_names') and progress.get('phase')=='transcribing':label='显卡转文字，同时在本机匹配人物'
                    label+=f'（{progress.get("chunk",0)}/{len(task["chunks"])}段）'
                    display_completed=completed
                    if mode=='moss' and progress.get('attempt')==attempt and not progress.get('parallel_names'):
                        display_completed=len(task['chunks']) if progress.get('phase')=='complete' else max(0,int(progress.get('chunk',0))-1)
                    yield f'{label}，当前阶段已等待{int(elapsed)}秒；已保存{display_completed}/{len(task["chunks"])}段。'
                    time.sleep(2)
            if process.returncode:
                lines=logfile.read_text(encoding='utf-8',errors='replace').strip().splitlines();last=lines[-1] if lines else '语音处理失败'
                raise RuntimeError(last+f'（退出码{process.returncode}）')
        if any(verified_result(job,c) is None for c in task['chunks']):raise RuntimeError('仍有分段未完成，未发布完整会议。')
    finally:
        if process is not None and process.poll() is None:stop_process_tree(process);process.wait(timeout=10)
