"""Task-owned LAN GPU client. Voiceprint data never enters these requests."""
from pathlib import Path
from urllib.parse import urlsplit
import hashlib,ipaddress,json,math,os,time,wave
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent));CONFIG=ROOT/'gpu-backend.json'
MODEL='qwen3:4b-instruct-2507-q4_K_M'
def settings():
 try:d=json.loads(CONFIG.read_text(encoding='utf-8'))
 except FileNotFoundError:d=dict(mode='cpu')
 from meeting_processing import override_mode
 override=override_mode()
 if override:d=dict(d,mode=override)
 if d.get('mode') not in ['cpu','gpu']:raise ValueError('计算位置配置无效。')
 if d['mode']=='gpu':
  u=urlsplit(d.get('url',''))
  if u.scheme!='http' or u.username or u.password or u.path or u.query or u.fragment or u.port!=8768 or not ipaddress.ip_address(u.hostname).is_private:raise ValueError('GPU地址必须是已配置的局域网服务。')
  if not isinstance(d.get('token'),str) or len(d['token'])<32:raise ValueError('GPU连接凭据缺失。')
 return d

def enabled():return settings().get('mode')=='gpu'
def base_url():return settings()['url']
def backend_label():return 'Linux GPU' if enabled() else 'Windows本机CPU'
def session():
 import requests
 s=requests.Session();s.trust_env=False
 d=settings()
 if d.get('mode')=='gpu':s.headers['Authorization']='Bearer '+d['token']
 return s

def check_health():
 if not enabled():return dict(service='cpu',ready=True)
 try:
  with session() as s:r=s.get(base_url()+'/health',timeout=(3,5));r.raise_for_status();d=r.json()
  if d.get('service')!='huiji-gpu-v1' or d.get('device')!='cuda' or not d.get('ready'):raise ValueError('服务类型不匹配。')
  return d
 except Exception:raise RuntimeError('连接Linux GPU失败，请确认Linux主机已开机，或切换为Windows本机CPU。') from None

class RemoteMossSession:
 def __init__(self,check_stop=lambda:None,hotwords_snapshot=None):
  from asr_hotwords import checked_snapshot,load_folder
  self.hotwords=load_folder() if hotwords_snapshot is None else checked_snapshot(hotwords_snapshot)
  self.check_stop=check_stop;self.calls=0;health=check_health()
  if self.hotwords['terms'] and not health.get('hotwords_supported'):raise RuntimeError('GPU服务尚未支持热词，请更新服务后重试。')
 def close(self):
  try:
   with session() as s:s.post(base_url()+'/v1/release',timeout=(3,30)).raise_for_status()
  except Exception:pass

 def transcribe(self,audio,sha256):
  self.check_stop();path=Path(audio).resolve();data=path.read_bytes()
  if hashlib.sha256(data).hexdigest()!=sha256:raise ValueError('音频快照校验失败，未发送。')
  with wave.open(str(path),'rb') as w:
   if w.getnchannels()!=1 or w.getframerate()!=16000 or w.getsampwidth()!=2:raise ValueError('GPU请求需要16kHz单声道PCM录音。')
   seconds=w.getnframes()/w.getframerate()
  if not 3<=seconds<=30 or len(data)>2_000_000:raise ValueError('GPU请求分段时长或大小无效。')
  from asr_hotwords import encode_header
  headers={'Content-Type':'audio/wav'}
  if self.hotwords['terms']:headers['X-ASR-Hotwords-B64']=encode_header(self.hotwords['terms'])
  start=time.monotonic()
  try:
   with session() as s:r=s.post(base_url()+'/v1/transcribe',data=data,headers=headers,timeout=(5,600));r.raise_for_status();d=r.json()
  except Exception:raise RuntimeError('Linux GPU转写失败；已保存的分段仍可继续，请检查后端连接。') from None
  self.check_stop()
  if d.get('audio_sha256')!=sha256 or d.get('model')!='moss' or d.get('device')!='cuda-remote' or d.get('dtype')!='float32' or not isinstance(d.get('segments'),list) or not isinstance(d.get('processed_seconds'),(int,float)) or not math.isfinite(d['processed_seconds']) or abs(d['processed_seconds']-seconds)>.002:raise ValueError('GPU结果与本次音频不一致，未进入姓名匹配。')
  if d.get('hotwords_sha256',self.hotwords['sha256'] if not self.hotwords['terms'] else None)!=self.hotwords['sha256']:raise ValueError('GPU结果与本场热词不一致，未采用。')
  d.update(hotwords_sha256=self.hotwords['sha256'],hotwords_count=len(self.hotwords['terms']),hotwords_terms=self.hotwords['terms'],hotwords_warnings=self.hotwords['warnings'])
  for row in d['segments']:
   if not isinstance(row,dict) or not isinstance(row.get('text'),str) or not isinstance(row.get('speaker'),str) or any(not isinstance(row.get(k),(int,float)) or isinstance(row.get(k),bool) or not math.isfinite(row[k]) for k in ['start','end']):raise ValueError('GPU转写片段格式无效。')
  d.update(input=str(path),server_total_seconds=d.get('total_seconds'),total_seconds=time.monotonic()-start,backend='Linux GPU',peak_process_memory_gib=getattr(__import__('psutil').Process().memory_info(),'peak_wset',0)/2**30,experimental=True)
  self.calls+=1;return d

def set_mode(value):
 if value not in ['gpu','cpu']:raise ValueError('计算位置无效。')
 import msvcrt
 with (ROOT/'work/inference.lock').open('a+b') as lock:
  lock.seek(0)
  try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
  except OSError:raise ValueError('有处理任务正在运行，请完成或暂停后再切换计算位置。')
  try:
   d=json.loads(CONFIG.read_text(encoding='utf-8'));d['mode']=value
   temp=CONFIG.with_suffix('.json.tmp');temp.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(CONFIG)
  finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
 return connection_status()

def connection_status():
 if not enabled():return '当前使用Windows本机CPU。'
 try:d=check_health();return 'Linux GPU已连接：'+d.get('gpu','NVIDIA GPU')+'。姓名匹配仍在Windows本机完成。'
 except RuntimeError as e:return str(e)

def build_controls(gr):
 with gr.Accordion('计算位置',open=False):
  mode=gr.Radio(choices=[('Linux GPU（推荐）','gpu'),('Windows本机CPU','cpu')],value='gpu' if enabled() else 'cpu',label='语音转文字与纪要生成')
  status=gr.Textbox(value='Linux显卡将在使用前检查连接；可点下方按钮检查。' if enabled() else '当前使用Windows本机CPU。',interactive=False,label='连接状态')
  refresh=gr.Button('检查GPU连接');refresh.click(connection_status,[],[status],queue=False,api_name=False)
  def change(value):
   try:return gr.update(value=value),set_mode(value)
   except ValueError as exc:return gr.update(value=settings().get('mode','cpu')),str(exc)
  mode.input(change,[mode],[mode,status],queue=False,api_name=False)
 from asr_hotwords import build_controls as hotword_controls
 hotword_controls(gr)

