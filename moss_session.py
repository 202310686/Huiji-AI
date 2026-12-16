"""One CPU FP32 model lifetime per meeting; independent greedy decodes per chunk."""
import os,time,json
from pathlib import Path
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
for name,value in dict(HF_HOME=ROOT/'cache/huggingface',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_DEACTIVATE_ASYNC_LOAD='1',TEMP=ROOT/'temp',TMP=ROOT/'temp',OMP_NUM_THREADS='4',MKL_NUM_THREADS='4').items():os.environ[name]=str(value)

class MossSession:
    def __init__(self,check_stop=lambda:None,hotwords_snapshot=None):
        self.started=time.perf_counter();self.check_stop=check_stop;self.calls=0
        from asr_hotwords import checked_snapshot,load_folder
        self.hotwords=load_folder() if hotwords_snapshot is None else checked_snapshot(hotwords_snapshot)
        from gpu_backend import enabled,RemoteMossSession
        self.remote=RemoteMossSession(check_stop,hotwords_snapshot=self.hotwords) if enabled() else None
        if self.remote is not None:return
        from meeting_resources import check_meeting_memory
        self.initial_memory=check_meeting_memory();check_stop()
        import torch
        torch.set_num_threads(4);torch.set_num_interop_threads(1)
        from transformers import AutoModelForCausalLM,AutoProcessor,AutoConfig,GenerationConfig
        from transformers.initialization import no_init_weights
        from readonly_weights import load_readonly_state
        path=str(ROOT/'models/moss-0.9b');load_start=time.perf_counter()
        config=AutoConfig.from_pretrained(path,trust_remote_code=True)
        with no_init_weights():
            self.model=AutoModelForCausalLM.from_config(config,trust_remote_code=True,dtype=torch.float32,attn_implementation='sdpa')
        self.model.tie_weights();load_readonly_state(self.model,sorted(Path(path).glob('*.safetensors')))
        self.model.generation_config=GenerationConfig.from_pretrained(path);self.model.eval()
        self.processor=AutoProcessor.from_pretrained(path,trust_remote_code=True)
        self.load_seconds=time.perf_counter()-load_start;check_stop()

    def transcribe(self,audio,sha256):
        if self.remote is not None:return self.remote.transcribe(audio,sha256)
        from trial_core import decode_audio
        from meeting_resources import available_commit_gib
        from moss_transcribe_diarize import parse_transcript
        from moss_transcribe_diarize.inference_utils import build_transcription_messages,generate_transcription,DEFAULT_PROMPT
        import torch,psutil
        started=self.started if self.calls==0 else time.perf_counter()
        self.check_stop();samples=decode_audio(audio,31);seconds=len(samples)/16000
        if not 3<=seconds<=30:raise ValueError('分段时长不在3~30秒范围内。')
        def progress(*args,**kwargs):
            self.check_stop()
            if available_commit_gib()<.75:raise RuntimeError('系统提交内存余量不足0.75GiB，已停止本次转写。')
        infer_start=time.perf_counter()
        with torch.inference_mode():
            generated=generate_transcription(self.model,self.processor,build_transcription_messages(str(audio),prompt=__import__('asr_hotwords').compose_prompt(DEFAULT_PROMPT,self.hotwords['terms'])),max_new_tokens=512,do_sample=False,device=torch.device('cpu'),dtype=torch.float32,token_callback=progress)
        infer_seconds=time.perf_counter()-infer_start
        segments=[dict(start=s.start,end=s.end,speaker=s.speaker,text=s.text) for s in parse_transcript(generated['text'])]
        result=dict(model='moss',input=str(Path(audio).resolve()),audio_sha256=sha256,processed_seconds=seconds,requested_seconds=30,text=generated['text'],segments=segments,total_seconds=time.perf_counter()-started,load_seconds=self.load_seconds if self.calls==0 else 0.,inference_seconds=infer_seconds,inference_rtf=infer_seconds/seconds,peak_process_memory_gib=getattr(psutil.Process().memory_info(),'peak_wset',0)/2**30,generated_tokens=generated['generated_tokens'],possibly_truncated=generated['generated_tokens']>=512,device='cpu',dtype='float32',loading='read-only mmap copy to owned parameters',experimental=True,initial_memory=self.initial_memory,batch_model_reused=self.calls>0,batch_model_load_count=1 if self.calls==0 else 0)
        result.update(hotwords_sha256=self.hotwords['sha256'],hotwords_count=len(self.hotwords['terms']),hotwords_terms=self.hotwords['terms'],hotwords_warnings=self.hotwords['warnings'])
        self.calls+=1
        return result
