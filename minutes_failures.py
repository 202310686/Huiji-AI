"""Local stage diagnostics and faithful error messages; no inference."""
from pathlib import Path
import json,re,hashlib

def reason(error):
    text=str(error).strip();lines=[line.strip() for line in text.splitlines() if line.strip()]
    exceptions=[line for line in lines if re.match(r'^(?:[\w.]*Error|[\w.]*Exception):',line)]
    return (exceptions[-1] if exceptions else lines[-1] if lines else '未返回有效结果。')[:600]

class StageJournal:
    def __init__(self,output,invoke,resume=False):
        self.output=Path(output);self.invoke=invoke;self.steps=[];self.current={};self.last_final={};self.replaying=resume
    def __call__(self,payload,started,stage='提取原文依据'):
        fields=list(payload.get('format',{}).get('properties',{}))
        if 'groups' in fields:stage='整理整场议题与章节'
        elif fields==['meeting_info']:stage='恢复整场总结'
        elif fields==['chapters']:stage='恢复章节概要'
        elif fields==['checks']:stage='核对纪要原文依据'
        self.current=dict(index=len(self.steps)+1,stage=stage,fields=fields)
        self.last_final={}
        fingerprint=hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        saved_path=self.output.with_suffix('.steps')/f'{self.current["index"]:03d}.json'
        restored=None
        if self.replaying:
            try:
                saved=json.loads(saved_path.read_text(encoding='utf-8'))
                if saved.get('request_sha256')==fingerprint and saved.get('done') and saved.get('done_reason')!='length':restored=saved
            except (OSError,ValueError,TypeError):pass
            if restored is None:self.replaying=False
        if restored is not None:
            raw,final=restored['content'],restored['final']
            print(json.dumps({'partial':f'已恢复第{self.current["index"]}个完成步骤：{stage}。'},ensure_ascii=False),flush=True)
        else:raw,final=self.invoke(payload,started,stage)
        self.last_final=final
        summary=dict(self.current,done=final.get('done'),done_reason=final.get('done_reason'),prompt_tokens=final.get('prompt_eval_count'),output_tokens=final.get('eval_count'))
        self.steps.append(summary)
        try:
            folder=self.output.with_suffix('.steps');folder.mkdir(exist_ok=True)
            data=dict(summary,request_sha256=fingerprint,resumed=restored is not None,model=payload.get('model'),content=raw,final={k:v for k,v in final.items() if k not in ['message','context']})
            target=folder/f'{summary["index"]:03d}.json';temporary=target.with_suffix('.tmp')
            temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(target)
        except OSError:pass
        return raw,final
    def error(self,exc):
        data=dict(error_type=type(exc).__name__,message=reason(exc),stage=self.current.get('stage','准备纪要'),step=self.current.get('index'),possibly_truncated=self.last_final.get('done_reason')=='length',completed_steps=len(self.steps))
        try:self.output.with_suffix('.error.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        except OSError:pass
        return data

def read_error(output,log):
    try:
        data=json.loads(Path(output).with_suffix('.error.json').read_text(encoding='utf-8'))
        if isinstance(data,dict) and isinstance(data.get('message'),str):return data
    except (OSError,ValueError):pass
    return dict(message=reason(log),error_type='generation_failed',possibly_truncated=False)
