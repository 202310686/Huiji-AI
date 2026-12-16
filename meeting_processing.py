"""Per-run device/model selection, propagated explicitly to child workers."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import json,os
VERSION='meeting-processing-options-v1-20261106'
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
_selected=ContextVar('meeting_processing_selection',default=None)
LABELS={'qwen3:8b-q4_K_M':'千问 8B','qwen3:14b':'千问 14B','qwen3:4b-instruct-2507-q4_K_M':'千问 4B','qwen3:1.7b':'千问 1.7B（原文摘录）'}
SUPPORTED={'gpu':['qwen3:8b-q4_K_M','qwen3:14b','qwen3:4b-instruct-2507-q4_K_M'],'cpu':['qwen3:4b-instruct-2507-q4_K_M','qwen3:8b-q4_K_M','qwen3:1.7b']}
def current():return _selected.get()

def asr_engine():
    options=current() or {}
    mode=options.get('mode') or override_mode()
    if mode is None:
        from gpu_backend import settings
        mode=settings()['mode']
    engine=options.get('asr_engine','fast' if mode=='cpu' else 'moss')
    if engine not in ('fast','moss'):raise ValueError('转写方式无效。')
    return engine if mode=='cpu' else 'moss'
def override_mode():
    mode=(current() or {}).get('mode') or os.environ.get('HUIJI_COMPUTE_MODE')
    if mode is not None and mode not in SUPPORTED:raise ValueError('计算设备选择无效。')
    return mode
@contextmanager
def selected(options):
    token=_selected.set(dict(options))
    try:yield
    finally:_selected.reset(token)
def worker_environment():
    mode=override_mode()
    return {'HUIJI_COMPUTE_MODE':mode} if mode else {}
def installed_models(mode):
    if mode not in SUPPORTED:raise ValueError('请选择Linux显卡或Windows CPU。')
    if mode=='cpu':
        base=ROOT/'ollama/models/manifests/registry.ollama.ai/library'
        available=set()
        for model in SUPPORTED[mode]:
            family,tag=model.split(':',1);path=base/family/tag
            if path.is_file():
                try:
                    data=json.loads(path.read_text(encoding='utf-8'));layers=data.get('layers',[])+[data['config']]
                    if all((ROOT/'ollama/models/blobs'/layer['digest'].replace(':','-')).is_file() for layer in layers):available.add(model)
                except (ValueError,KeyError,TypeError):continue
    else:
        from gpu_backend import base_url,session,check_health
        with selected(dict(mode=mode)):
            check_health()
            with session() as s:
                response=s.get(base_url()+'/api/tags',timeout=(3,5));response.raise_for_status()
                available={m.get('name') or m.get('model') for m in response.json().get('models',[])}
    return [m for m in SUPPORTED[mode] if m in available]
def selection_view(mode,model=None):
    import gradio as gr
    try:
        models=installed_models(mode)
        chosen=model if model in models else (models[0] if models else None)
        note=('语音转文字和纪要使用Linux显卡；姓名匹配仍在Windows完成。' if mode=='gpu' else '语音转文字和纪要使用这台Windows电脑的CPU，处理较慢；8B需要更多可用内存。')
        if model and model!=chosen:note+=' 已切换为此设备可用的默认模型，请确认后开始。'
        if not models:note='此设备没有可用的纪要模型，请检查安装或连接。'
        return gr.update(choices=[(LABELS[m],m) for m in models],value=chosen),note
    except Exception:return gr.update(choices=[],value=None),'无法读取该设备的模型，请检查连接后点击“刷新可用模型”。'

def initial_view(mode,model=None):
    """Initial rendering must not wait for a remote computer to answer."""
    if mode!='gpu':return selection_view(mode,model)
    import gradio as gr
    models=SUPPORTED['gpu'];chosen=model if model in models else models[0]
    return gr.update(choices=[(LABELS[item],item) for item in models],value=chosen),'Linux显卡连接和模型可用性将在开始前核验；也可点击“刷新可用模型”。'
def validate(mode=None,model=None,asr_engine=None,*,minutes_only=False,minutes_source=None):
    from gpu_backend import settings
    mode=mode or settings()['mode'];available=installed_models(mode)
    model=model or (available[0] if available else None)
    if model not in available:raise ValueError('所选模型在当前设备不可用，请刷新模型列表后重新选择。')
    if mode=='cpu':
        import psutil
        minimum=7.0 if model=='qwen3:8b-q4_K_M' else 4.2 if model.startswith('qwen3:4b') else 2.5
        if minutes_only:
            from minutes_preload import resident_for_minutes
            if resident_for_minutes(model):minimum=1.5
        free=psutil.virtual_memory().available/2**30
        if free<minimum and minutes_only and model=='qwen3:4b-instruct-2507-q4_K_M' and minutes_source:
            from minutes_cpu_long import uses_source_editorial
            if uses_source_editorial(minutes_source):minimum=0
        if free<minimum:
            from minutes_runtime import release_before_memory_check
            release_before_memory_check()
            free=psutil.virtual_memory().available/2**30
        if free<minimum:raise ValueError(f'当前可用内存{free:.1f}GiB，{LABELS[model]} CPU模式至少需要{minimum}GiB；请关闭其他软件，或选择更小的模型/显卡。')
    engine=asr_engine or ('fast' if mode=='cpu' else 'moss')
    if engine not in ('fast','moss'):raise ValueError('转写方式无效。')
    return dict(version=VERSION,mode=mode,model=model,asr_engine=engine if mode=='cpu' else 'moss')
def persist(job,options=None):
    options=options or current()
    if not options:return
    path=Path(job)/'processing-options.json';tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(options,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)
def saved(identifier):
    from long_meeting import folder
    path=folder(identifier)/'processing-options.json'
    if not path.is_file():return {}
    data=json.loads(path.read_text(encoding='utf-8'))
    return {k:data[k] for k in ['mode','model','asr_engine'] if k in data}
def run_selected(events,options):
    iterator=iter(events)
    try:
        while True:
            with selected(options):
                try:event=next(iterator)
                except StopIteration:return
            yield event
    finally:
        with selected(options):
            close=getattr(iterator,'close',None)
            if close:close()
