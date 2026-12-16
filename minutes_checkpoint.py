"""Resume only verified prefixes of failed runs; completed runs are never reused."""
from pathlib import Path
import hashlib,json

def digest(text):return hashlib.sha256(text.encode('utf-8')).hexdigest()
def file_hash(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def pipeline_tag():
    root=Path(__file__).resolve().parent
    paths=set(root.glob('minutes*.py'))|{root/'run_minutes.py',root/'long_minutes.py'}
    paths|=set((root/'纪要规则').glob('*.txt'))
    return digest(json.dumps({p.name:file_hash(p) for p in sorted(paths) if p.is_file()},sort_keys=True))

class LongCheckpoint:
    def __init__(self,root,source,model):
        self.source=source;self.model=model;self.pipeline=pipeline_tag();self.entries=[]
        self.key=digest(json.dumps([digest(source),model,self.pipeline],ensure_ascii=False))
        self.folder=Path(root)/'long-minutes-work'/self.key;self.path=self.folder/'progress.json'
    def restore(self,requests):
        try:
            saved=json.loads(self.path.read_text(encoding='utf-8'))
            if saved.get('state')!='failed' or saved.get('key')!=self.key:return []
            out=[]
            for index,entry in enumerate(saved.get('completed',[])):
                if index>=len(requests) or entry.get('index')!=index or entry.get('source_hash')!=digest(requests[index].strip()):break
                path=Path(entry['output'])
                if not path.is_file() or file_hash(path)!=entry.get('output_hash'):break
                data=json.loads(path.read_text(encoding='utf-8'))
                if data.get('source_text')!=requests[index].strip() or data.get('model')!=self.model or data.get('possibly_truncated') or not isinstance(data.get('minutes_sections'),dict) or not isinstance(data.get('minutes'),str) or not data['minutes'].strip():break
                if self.model in ['qwen3:8b-q4_K_M','qwen3:14b'] and data.get('semantic_summary',{}).get('audit')!='complete':break
                metrics={k:v for k,v in data.items() if k not in ['source_text','minutes','raw_extraction','facts']}
                metrics['resumed_failed_part']=True
                out.append(('已读取上次失败任务中完成核验的部分。',data['minutes'],metrics,[str(path)]))
                self.entries.append(entry)
            return out
        except (OSError,ValueError,KeyError,TypeError):
            self.entries=[]
            return []
    def write(self,state,failure=None):
        from long_meeting import write_json
        self.folder.mkdir(parents=True,exist_ok=True)
        source_path=self.folder/'input.txt'
        if not source_path.exists():source_path.write_text(self.source,encoding='utf-8')
        write_json(self.path,dict(version=1,key=self.key,state=state,model=self.model,source_hash=digest(self.source),pipeline=self.pipeline,completed=self.entries,failure=failure))
    def add(self,index,request,final):
        # Only actual worker artifacts qualify for reuse; never trust UI text.
        for item in final[3]:
            path=Path(item)
            if path.suffix!='.json' or not path.is_file():continue
            try:
                data=json.loads(path.read_text(encoding='utf-8'))
                if data.get('source_text')!=request.strip() or data.get('model')!=self.model or data.get('possibly_truncated') or not isinstance(data.get('minutes_sections'),dict):continue
                if self.model in ['qwen3:8b-q4_K_M','qwen3:14b'] and data.get('semantic_summary',{}).get('audit')!='complete':continue
                if index!=len(self.entries):return
                self.entries.append(dict(index=index,source_hash=digest(request.strip()),output=str(path.resolve()),output_hash=file_hash(path)))
                return
            except (OSError,ValueError,TypeError):continue
