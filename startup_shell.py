"""A small read-only meeting homepage available before UI framework imports."""
import json,os,re,secrets,sqlite3,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from contextlib import closing
from urllib.parse import urlsplit
APP_ID='huiji-desktop-v01'

def library(root,identifier=None):
    if identifier is not None and not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('会议编号无效。')
    path=Path(root)/'results/meetings/history.sqlite3'
    if not path.is_file():return None if identifier else []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as connection:
        connection.row_factory=sqlite3.Row
        if identifier:
            row=connection.execute('SELECT id,title,transcript,minutes,updated FROM meetings WHERE id=?',(identifier,)).fetchone()
            return dict(row) if row else None
        rows=connection.execute('SELECT id,title,updated FROM meetings ORDER BY updated DESC,id DESC LIMIT 100').fetchall()
        return [dict(row) for row in rows]

def home_page():
    from startup_white import home_page as white_home
    return white_home()

class BootState:
    def __init__(self):self.started=time.monotonic();self.app=None;self.error=None;self.built=threading.Event()
    def status(self):
        timed_out=time.monotonic()-self.started>120
        return dict(ready=False,phase='preparing',error=bool(self.error or timed_out))

def handler_for(root,token,state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send_body(self,status,body,kind='application/json; charset=utf-8'):
            data=body.encode('utf-8') if isinstance(body,str) else json.dumps(body,ensure_ascii=False).encode('utf-8')
            self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
            if self.command!='HEAD':self.wfile.write(data)
        def local(self):
            expected='127.0.0.1:'+str(self.server.server_port)
            return self.headers.get('Host')==expected and self.headers.get('Origin','http://'+expected)=='http://'+expected
        def authorized(self):return secrets.compare_digest(self.headers.get('X-Desktop-Token',''),token)
        def do_HEAD(self):self.do_GET()
        def do_GET(self):
            if not self.local():self.send_body(403,dict(error='Forbidden'));return
            path=urlsplit(self.path).path
            if path in ('/','/desktop/startup'):self.send_body(200,home_page(),'text/html; charset=utf-8')
            elif path=='/desktop/health':
                if not self.authorized():self.send_body(403,dict(error='Forbidden'));return
                self.send_body(200,dict(app=APP_ID,instance=token,ready=False,phase='startup_reader'))
            elif path=='/desktop/startup/status':self.send_body(200,state.status())
            elif path=='/desktop/startup/records' or path.startswith('/desktop/startup/records/'):
                identifier=None if path=='/desktop/startup/records' else path.rsplit('/',1)[-1]
                try:
                    data=library(root,identifier)
                    self.send_body(200 if data is not None else 404,data if data is not None else dict(error='会议不存在。'))
                except ValueError:self.send_body(400,dict(error='会议编号无效。'))
                except sqlite3.Error:self.send_body(503,dict(error='会议记录暂时无法读取。'))
            else:self.send_body(404,dict(error='Not found'))
        def do_POST(self):
            if not self.local() or not self.authorized():self.send_body(403,dict(error='Forbidden'));return
            if urlsplit(self.path).path!='/desktop/shutdown':self.send_body(404,dict(error='Not found'));return
            self.send_body(200,dict(stopping=True))
            def stop():time.sleep(.3);os._exit(0)
            threading.Thread(target=stop,daemon=True).start()
    return Handler

def serve_until_ready(root,token,port,build):
    state=BootState()
    server=ThreadingHTTPServer(('127.0.0.1',port),handler_for(root,token,state));server.daemon_threads=True
    print(json.dumps(dict(startup_phase='reader_ready',seconds=time.monotonic()-state.started)),flush=True)
    def prepare():
        try:
            state.app=build();state.built.set()
            print(json.dumps(dict(startup_phase='full_app_built',seconds=time.monotonic()-state.started)),flush=True)
            server.shutdown()
        except Exception as exc:
            state.error=type(exc).__name__;state.built.set()
            import traceback
            traceback.print_exc()
    threading.Thread(target=prepare,daemon=True).start()
    try:server.serve_forever(poll_interval=.05)
    except BaseException:
        server.server_close();raise
    # Keep listening while Uvicorn adopts this socket. A navigation arriving
    # during handover waits in the backlog instead of failing to connect.
    return state.app,server
