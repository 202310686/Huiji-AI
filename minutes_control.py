"""Session-scoped pause controls; generation callbacks retain their own state."""
from contextvars import ContextVar
import threading,time
VERSION='minutes-pause-v1-20261106'
_current=ContextVar('minutes_control',default=None)
_registry={};_lock=threading.RLock()
class Control:
    def __init__(self):
        self.requested=threading.Event();self.active=False;self.pause_started=None;self.paused=0.0
    def begin_pause(self):
        if self.pause_started is None:self.pause_started=time.monotonic()
    def end_pause(self):
        if self.pause_started is not None:self.paused+=time.monotonic()-self.pause_started;self.pause_started=None
    def paused_seconds(self):return self.paused+(time.monotonic()-self.pause_started if self.pause_started is not None else 0)
def current():return _current.get()
def run(events,request,channel):
    key=(getattr(request,'session_hash',None),channel);control=Control();iterator=iter(events)
    with _lock:
        if key in _registry:raise ValueError('此页面已有正在处理的任务，请先完成。')
        _registry[key]=control
    try:
        while True:
            token=_current.set(control)
            try:
                try:event=next(iterator)
                except StopIteration:return
            finally:_current.reset(token)
            yield event
    finally:
        control.active=False;control.end_pause()
        token=_current.set(control)
        try:
            close=getattr(iterator,'close',None)
            if close:close()
        finally:
            _current.reset(token)
            with _lock:
                if _registry.get(key) is control:_registry.pop(key,None)
def command(request,channel,pause):
    key=(getattr(request,'session_hash',None),channel)
    with _lock:
        control=_registry.get(key)
        if not control or not control.active:return '当前页面没有正在生成的纪要。'
        if pause:
            control.requested.set();return '正在暂停纪要，请等待释放模型；已完成步骤会保留。'
        control.requested.clear();return '已请求继续生成，将复用已完成步骤。'
def build_buttons(gr,channel):
    with gr.Row():
        pause=gr.Button('暂停纪要',size='sm');resume=gr.Button('继续生成',size='sm')
    note=gr.Markdown('暂停会保留已完成步骤；继续时重做被中断的步骤。暂停期间请保持软件打开。')
    def do_pause(request:gr.Request):return command(request,channel,True)
    def do_resume(request:gr.Request):return command(request,channel,False)
    pause.click(do_pause,[],[note],queue=False,api_name=channel+'_minutes_pause')
    resume.click(do_resume,[],[note],queue=False,api_name=channel+'_minutes_continue')
