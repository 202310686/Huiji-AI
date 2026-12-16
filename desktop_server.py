"""Loopback service owned by one desktop host process."""
import argparse,os,secrets,threading,time
from pathlib import Path
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
APP_ID='huiji-desktop-v01'
# Background preparation and dependent UI updates share this bounded waiting
# room. Actual inference still has concurrency_limit=1 plus inference.lock.
QUEUE_CAPACITY=32

def control_routes(app,token,exit_func=os._exit):
    from fastapi import Request,HTTPException
    def authenticate(request):
        supplied=request.headers.get('x-desktop-token','')
        if not secrets.compare_digest(supplied,token):raise HTTPException(status_code=403,detail='Forbidden')
    @app.get('/desktop/health')
    def health(request:Request):
        authenticate(request)
        import minutes_ui,long_minutes,minutes_editorial
        runtime=dict(ui=getattr(minutes_ui,'PIPELINE_VERSION','legacy'),long=getattr(long_minutes,'PIPELINE_VERSION','legacy'),editorial=getattr(minutes_editorial,'VERSION','legacy'))
        from meeting_processing import VERSION
        return dict(app=APP_ID,version='0.1.0',instance=token,ready=True,minutes_runtime=runtime,processing_runtime=VERSION,pause_runtime=__import__('minutes_control').VERSION,history_processing_runtime=__import__('history_ui').PROCESSING_VERSION,history_detail_runtime=__import__('history_ui').DETAIL_VERSION,long_gpu_runtime=__import__('long_gpu_minutes').VERSION)
    @app.post('/desktop/shutdown')
    def shutdown(request:Request):
        authenticate(request)
        def stop():time.sleep(.3);exit_func(0)
        threading.Thread(target=stop,daemon=True).start()
        return dict(stopping=True)
    from startup_shell import library
    def reader_origin(request):
        port=request.scope['server'][1]
        host='127.0.0.1:'+str(port)
        if request.headers.get('host')!=host or request.headers.get('origin','http://'+host)!='http://'+host:
            raise HTTPException(status_code=403,detail='Forbidden')
    @app.get('/desktop/startup')
    def startup_page(request:Request):
        reader_origin(request)
        from fastapi.responses import HTMLResponse
        from startup_white import home_page
        return HTMLResponse(home_page(),headers={'Cache-Control':'no-store'})
    @app.get('/desktop/startup/status')
    def startup_status(request:Request):
        reader_origin(request)
        return dict(ready=True,phase='complete',error=False,windows_4b=dict(started=False,ready=False))
    @app.get('/desktop/startup/records')
    def startup_records(request:Request):
        reader_origin(request);return library(ROOT)
    @app.get('/desktop/startup/records/{identifier}')
    def startup_record(identifier:str,request:Request):
        reader_origin(request)
        try:record=library(ROOT,identifier)
        except ValueError:raise HTTPException(status_code=400,detail='会议编号无效。')
        if record is None:raise HTTPException(status_code=404,detail='会议不存在。')
        return record
    return app

def create_app(token,port):
    if len(token)<32:raise ValueError('Desktop instance token is required.')
    from desktop_runtime import prepare_ui_imports
    prepare_ui_imports()
    from fastapi import FastAPI
    import gradio as gr
    from voiceprint_app import build_app
    from desktop_ui import CSS
    from startup_white import WORKBENCH_HEAD
    app=control_routes(FastAPI(),token)
    demo=build_app(True).queue(max_size=QUEUE_CAPACITY)
    theme=gr.themes.Soft(primary_hue='blue',neutral_hue='slate',font=['Microsoft YaHei','Arial','sans-serif'])
    return gr.mount_gradio_app(app,demo,path='/',server_name='127.0.0.1',server_port=port,
        allowed_paths=[str(ROOT/'results/meetings')],show_error=True,footer_links=[],css=CSS,theme=theme,head=WORKBENCH_HEAD)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,required=True);parser.add_argument('--parent',type=int,required=True)
    args=parser.parse_args()
    if not 1024<=args.port<=65535:raise ValueError('Invalid local port.')
    from trial_core import watch_parent
    watch_parent(args.parent)
    os.environ['GRADIO_ANALYTICS_ENABLED']='False'
    os.environ['HF_HUB_OFFLINE']='1'
    from startup_shell import serve_until_ready
    token=os.environ.get('HUIJI_INSTANCE_TOKEN','')
    if len(token)<32:raise ValueError('Desktop instance token is required.')
    def build():
        import uvicorn
        return create_app(token,args.port)
    app,bootstrap=serve_until_ready(ROOT,token,args.port,build)
    import uvicorn
    try:uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=args.port,log_level='warning')).run(sockets=[bootstrap.socket])
    finally:bootstrap.server_close()

if __name__=='__main__':main()
