"""FP32 CPU MOSS worker with read-only checkpoint streaming.

The original ASR entry point is unchanged. A read-only mapping is used only
as a copy source; all inference parameters own ordinary writable FP32 storage.
"""
import argparse,json,os,sys,time,traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parent
for name,value in dict(HF_HOME=ROOT/'cache/huggingface',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_DEACTIVATE_ASYNC_LOAD='1',TEMP=ROOT/'temp',TMP=ROOT/'temp',OMP_NUM_THREADS='4',MKL_NUM_THREADS='4').items():os.environ[name]=str(value)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--audio',required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--parent-pid',type=int,required=True)
    args=parser.parse_args()
    from trial_core import watch_parent,decode_audio
    watch_parent(args.parent_pid)
    import msvcrt,psutil
    with open(ROOT/'work/inference.lock','a+b') as lock:
        lock.seek(0,2)
        if not lock.tell():lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('已有语音或纪要任务运行，请完成后重试。')
        try:
            from minutes_runtime import release_for_speech
            from gpu_backend import enabled
            if not enabled():release_for_speech(force=True)
            started=time.perf_counter();samples=decode_audio(args.audio,31);seconds=len(samples)/16000
            if not 3<=seconds<=30:raise ValueError('本次仅接受3~30秒会议录音。')
            from asr_hotwords import load_folder,compose_prompt
            hotwords=load_folder()
            from gpu_backend import enabled,RemoteMossSession
            if enabled():
                import hashlib
                remote=RemoteMossSession(hotwords_snapshot=hotwords)
                try:result=remote.transcribe(args.audio,hashlib.sha256(Path(args.audio).read_bytes()).hexdigest())
                finally:remote.close()
                args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
                return
            from meeting_resources import check_meeting_memory,available_commit_gib
            initial_memory=check_meeting_memory()
            import torch
            torch.set_num_threads(4);torch.set_num_interop_threads(1)
            from transformers import AutoModelForCausalLM,AutoProcessor,AutoConfig,GenerationConfig
            from transformers.initialization import no_init_weights
            from readonly_weights import load_readonly_state
            from moss_transcribe_diarize import parse_transcript
            from moss_transcribe_diarize.inference_utils import build_transcription_messages,generate_transcription,DEFAULT_PROMPT
            path=str(ROOT/'models/moss-0.9b');load_start=time.perf_counter()
            print('正在加载MOSS（CPU FP32，只读映射逐项拷入，试验模式）...',flush=True)
            config=AutoConfig.from_pretrained(path,trust_remote_code=True)
            with no_init_weights():
                model=AutoModelForCausalLM.from_config(config,trust_remote_code=True,dtype=torch.float32,attn_implementation='sdpa')
            model.tie_weights()
            load_readonly_state(model,sorted(Path(path).glob('*.safetensors')))
            model.generation_config=GenerationConfig.from_pretrained(path)
            model.eval()
            processor=AutoProcessor.from_pretrained(path,trust_remote_code=True)
            load_seconds=time.perf_counter()-load_start
            print('开始多人转写...',flush=True)
            infer_start=time.perf_counter()
            def progress(*args,**kwargs):
                if available_commit_gib()<.75:raise RuntimeError('系统提交内存余量不足0.75GiB，已提前停止本次转写。请关闭不用的软件后重试。')
            with torch.inference_mode():
                generated=generate_transcription(model,processor,build_transcription_messages(args.audio,prompt=compose_prompt(DEFAULT_PROMPT,hotwords['terms'])),max_new_tokens=512,do_sample=False,device=torch.device('cpu'),dtype=torch.float32,token_callback=progress)
            infer_seconds=time.perf_counter()-infer_start
            segments=[dict(start=s.start,end=s.end,speaker=s.speaker,text=s.text) for s in parse_transcript(generated['text'])]
            result=dict(model='moss',input=str(Path(args.audio).resolve()),processed_seconds=seconds,requested_seconds=30,
                text=generated['text'],segments=segments,total_seconds=time.perf_counter()-started,load_seconds=load_seconds,
                inference_seconds=infer_seconds,inference_rtf=infer_seconds/seconds,
                peak_process_memory_gib=getattr(psutil.Process().memory_info(),'peak_wset',0)/2**30,
                generated_tokens=generated['generated_tokens'],possibly_truncated=generated['generated_tokens']>=512,
                device='cpu',dtype='float32',loading='read-only mmap copy to owned parameters',experimental=True,initial_memory=initial_memory)
            result.update(hotwords_sha256=hotwords['sha256'],hotwords_count=len(hotwords['terms']),hotwords_terms=hotwords['terms'],hotwords_warnings=hotwords['warnings'])
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({k:result[k] for k in ['load_seconds','inference_seconds','peak_process_memory_gib','generated_tokens']}),flush=True)
        finally:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

if __name__=='__main__':
    try:main()
    except Exception:traceback.print_exc();sys.exit(1)
