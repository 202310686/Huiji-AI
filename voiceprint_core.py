"""Local experimental voice enrollment; single-speaker clips only."""
from speaker_policy import DEFAULT_THRESHOLD
import hashlib
import os
import json
import sqlite3
import time
import threading
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
import numpy as np

ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
DB=ROOT/'voiceprints'/'profiles.sqlite3'
MODEL=ROOT/'models/wespeaker-cnceleb-resnet34/cnceleb_resnet34.onnx'
MODEL_SHA='78817ca21a9707ad886d50745162231027a09c997fbf2ecf741c5d8ff4db1bf8'

def unit(vector):
    vector=np.asarray(vector,dtype=np.float32)
    if vector.shape!=(256,) or not np.isfinite(vector).all() or np.linalg.norm(vector)<1e-8:
        raise ValueError('声纹向量无效。')
    return vector/np.linalg.norm(vector)

@contextmanager
def connect(db=DB):
    db=Path(db);db.parent.mkdir(parents=True,exist_ok=True)
    connection=sqlite3.connect(db,timeout=10)
    connection.row_factory=sqlite3.Row
    try:
        with connection:
            connection.execute('CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, embedding TEXT NOT NULL, model TEXT NOT NULL, created TEXT NOT NULL)')
            yield connection
    finally:
        connection.close()

def list_profiles(db=DB):
    with connect(db) as c:
        return [dict(r) for r in c.execute('SELECT id,name,created FROM profiles ORDER BY created,id')]

def save_profile(name,embedding,db=DB):
    name=str(name or '').strip()
    if not 1<=len(name)<=40 or any(ord(ch)<32 for ch in name):
        raise ValueError('姓名须为1~40字，不能包含控制字符。')
    embedding=unit(embedding)
    identifier=uuid4().hex
    try:
        with connect(db) as c:
            c.execute('INSERT INTO profiles VALUES (?,?,?,?,?)',(identifier,name,json.dumps(embedding.tolist()),MODEL_SHA,time.strftime('%Y-%m-%d %H:%M:%S')))
    except sqlite3.IntegrityError:
        raise ValueError('该姓名已存在；重新录入前请先删除原档案。') from None
    return identifier

def delete_profile(identifier,db=DB):
    with connect(db) as c:
        count=c.execute('DELETE FROM profiles WHERE id=?',(str(identifier),)).rowcount
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='profile_calibrations'").fetchone():
            c.execute('DELETE FROM profile_calibrations WHERE profile_id=?',(str(identifier),))
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meeting_voice_learning'").fetchone():
            c.execute('DELETE FROM meeting_voice_learning WHERE profile_id=?',(str(identifier),))
    if count!=1:raise ValueError('档案不存在，请刷新列表。')

def decide(embedding,profiles,threshold=DEFAULT_THRESHOLD,margin=.10):
    if not np.isfinite([threshold,margin]).all() or not -1<=threshold<=1 or not 0<=margin<=2:
        raise ValueError('实验阈值参数无效。')
    if not profiles:raise ValueError('请先录入人员，并选择本场候选人员。')
    vector=unit(embedding)
    scores=sorted([{'id':p['id'],'name':p['name'],'similarity':float(np.clip(np.dot(vector,unit(p['embedding'])),-1,1))} for p in profiles],key=lambda p:p['similarity'],reverse=True)
    best=scores[0]
    reason='通过实验阈值，仍需用真实人员验证'
    if best['similarity']<threshold:reason='最高相似度不足'
    elif len(scores)>1 and best['similarity']-scores[1]['similarity']<margin:reason='前两名过于接近'
    accepted=reason.startswith('通过')
    return {'name':best['name'] if accepted else '未知说话人','accepted':accepted,'reason':reason,'scores':scores,'threshold':threshold,'margin':margin,'calibrated':False,'note':'余弦相似度不是概率；仅适用于清晰单人片段，不进行多人分离。'}

def resolve_candidates(selected=None,db=DB):
    """None means current whole library; explicit [] never expands scope."""
    available=[p['id'] for p in list_profiles(db)]
    if selected is None:
        if not available:raise ValueError('还没有声纹档案，请先录入人员。')
        return available
    if not isinstance(selected,(list,tuple)) or not selected:
        raise ValueError('手动筛选模式下请至少选择一人，或改用全部已登记人员。')
    if any(identifier not in available for identifier in selected):
        raise ValueError('人员档案已变更，请刷新人员列表并重新筛选。')
    return list(dict.fromkeys(selected))

def identify_embedding(embedding,selected=None,threshold=DEFAULT_THRESHOLD,margin=.10,db=DB):
    selected=resolve_candidates(selected,db)
    with connect(db) as c:
        rows=[dict(r) for r in c.execute('SELECT * FROM profiles')]
    profiles=[dict(r,embedding=json.loads(r['embedding'])) for r in rows if r['id'] in selected and r['model']==MODEL_SHA]
    if len(profiles)!=len(set(selected)):raise ValueError('人员档案已变更或模型版本不匹配，请刷新列表。')
    return decide(embedding,profiles,threshold,margin)

def extract(path):
    from trial_core import decode_audio
    if not path or not Path(path).is_file():raise ValueError('请先录音或上传单人音频。')
    return extract_samples(decode_audio(path,31))

_VOICEPRINT_LOCK=threading.RLock()
_VOICEPRINT_SESSION=None
_VOICEPRINT_STAMP=None
_VOICEPRINT_LOADS=0
_VOICEPRINT_HITS=0

def _model_stamp():
    st=MODEL.stat()
    return (str(MODEL.resolve()),MODEL_SHA,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino)

def clear_voiceprint_runtime():
    global _VOICEPRINT_SESSION,_VOICEPRINT_STAMP,_VOICEPRINT_LOADS,_VOICEPRINT_HITS
    with _VOICEPRINT_LOCK:
        _VOICEPRINT_SESSION=None;_VOICEPRINT_STAMP=None;_VOICEPRINT_LOADS=0;_VOICEPRINT_HITS=0

def voiceprint_runtime_stats():
    with _VOICEPRINT_LOCK:return dict(model_loads=_VOICEPRINT_LOADS,cache_hits=_VOICEPRINT_HITS)

def _voiceprint_session(ort):
    """Reuse only the immutable model, never audio or speaker features.

    Meeting workers are separate processes. Every fresh worker validates the
    checksum; an edited/replaced model invalidates this process-local cache.
    """
    global _VOICEPRINT_SESSION,_VOICEPRINT_STAMP,_VOICEPRINT_LOADS,_VOICEPRINT_HITS
    with _VOICEPRINT_LOCK:
        stamp=_model_stamp()
        if _VOICEPRINT_SESSION is not None and _VOICEPRINT_STAMP==stamp:
            _VOICEPRINT_HITS+=1
            return _VOICEPRINT_SESSION,stamp
        _VOICEPRINT_SESSION=None;_VOICEPRINT_STAMP=None
        if hashlib.sha256(MODEL.read_bytes()).hexdigest()!=MODEL_SHA:raise RuntimeError('声纹模型校验失败。')
        options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
        session=ort.InferenceSession(str(MODEL),options,providers=['CPUExecutionProvider'])
        if _model_stamp()!=stamp:raise RuntimeError('声纹模型在加载期间发生变更。')
        _VOICEPRINT_SESSION=session;_VOICEPRINT_STAMP=stamp;_VOICEPRINT_LOADS+=1
        return session,stamp

def extract_samples(samples):
    # Adapted from WeSpeaker's Apache-2.0 infer_onnx.py feature pipeline.
    # Copyright (c) 2022 Shuai Wang. Changes: PyAV decoding, quality/length
    # checks, bounded chunks, CPU options and normalized aggregation.
    import sys
    sys.path.append(str(ROOT/'voiceprint-deps'))
    import onnxruntime as ort
    import torch
    import torchaudio.compliance.kaldi as kaldi
    samples=np.asarray(samples,dtype=np.float32)
    if samples.ndim!=1:raise ValueError('声纹输入必须为16k单声道采样。')
    seconds=len(samples)/16000
    if not 3<=seconds<=30:raise ValueError(f'音频为{seconds:.2f}秒，本次验证仅接受3~30秒；建议清晰讲话10~20秒。')
    if not np.isfinite(samples).all():raise ValueError('音频含无效数据。')
    frames=samples[:len(samples)//320*320].reshape(-1,320)
    rms=np.sqrt(np.mean(frames**2,axis=1))
    active=np.flatnonzero(rms>max(.003,float(rms.max())*.08))
    if len(active)<100 or np.sqrt(np.mean(samples**2))<.003:
        raise ValueError('有效声音不足或音量太低，请重新录制清晰讲话。')
    if np.mean(np.abs(samples)>=.999)>.03:raise ValueError('录音削波失真较多，请降低麦克风音量后重录。')
    samples=samples[active[0]*320:min(len(samples),(active[-1]+1)*320)]
    if len(samples)<32000:raise ValueError('有效片段太短，请连续讲话。')
    torch.set_num_threads(2)
    session,model_stamp=_voiceprint_session(ort)
    vectors=[]
    for start in range(0,len(samples),80000):
        chunk=samples[start:start+80000]
        if len(chunk)<32000 or np.sqrt(np.mean(chunk**2))<.003:continue
        waveform=torch.from_numpy(chunk.copy()).unsqueeze(0)*32768
        features=kaldi.fbank(waveform,num_mel_bins=80,frame_length=25,frame_shift=10,dither=0.,sample_frequency=16000,window_type='hamming',use_energy=False)
        features-=features.mean(dim=0)
        vector=session.run(['embs'],{'feats':features.unsqueeze(0).numpy()})[0][0]
        vectors.append(unit(vector))
    if _model_stamp()!=model_stamp:
        clear_voiceprint_runtime();raise RuntimeError('声纹模型在识别期间发生变更。')
    if not vectors:raise ValueError('未提取到足够的声音，请重新录制。')
    return unit(np.mean(vectors,axis=0)),{'audio_seconds':seconds,'chunks':len(vectors),'device':'CPU','model':'WeSpeaker CNCeleb ResNet34','model_sha256':MODEL_SHA,'quality_note':'音量筛查不等于语音检测，不能自动排除音乐、噪声或多人混合。'}
