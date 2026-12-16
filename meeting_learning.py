"""Auditable, human-confirmed meeting samples; predictions never train alone."""
import hashlib,json,math,re,time
from pathlib import Path
from uuid import uuid4
import numpy as np
from voiceprint_core import DB,MODEL_SHA,connect,unit
POLICY='confirmed_meeting_samples_v15'
MAX_PER_PERSON=5

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def stamp(value):return hashlib.sha256(value.encode()).hexdigest()
def write(path,value):
    path=Path(path);tmp=path.with_name(path.name+'.'+uuid4().hex+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)

def _history(history):
    if history is not None:return history
    from meeting_history import History
    return History()

def _path(job):
    folder=job/'voice-learning';folder.mkdir(exist_ok=True)
    if folder.resolve().parent!=job.resolve() or folder.is_symlink():raise ValueError('会议学习路径无效。')
    return folder

def quality(samples):
    a=np.asarray(samples,dtype=np.float32)
    if a.ndim!=1 or not np.isfinite(a).all() or not 8<=len(a)/16000<=25.01:raise ValueError('候选片段需合计8至25秒清晰单人讲话。')
    frames=a[:len(a)//320*320].reshape(-1,320);rms=np.sqrt(np.mean(frames**2,axis=1))
    active=float(np.count_nonzero(rms>max(.003,float(np.percentile(rms,95))*.08))*.02)
    if active<4 or np.sqrt(np.mean(a*a))<.003 or np.mean(np.abs(a)>=.999)>.03:raise ValueError('候选声音过少、音量过低或失真，请换一段本人录音。')
    return dict(seconds=len(a)/16000,active_seconds=active)

def _read(audio,intervals):
    import soundfile as sf
    parts=[]
    with sf.SoundFile(audio) as wave:
        if wave.samplerate!=16000 or wave.channels!=1:raise ValueError('会议音频格式已改变。')
        for a,b in intervals:
            if type(a) is not int or type(b) is not int or not 0<=a<b<=wave.frames:raise ValueError('候选声音边界无效。')
            wave.seek(a);parts.append(wave.read(b-a,dtype='float32'))
    return np.concatenate(parts)

def prepare(identifier,history=None):
    """No model inference or profile writes. At most one <=25 s preview/person."""
    import soundfile as sf
    from meeting_speaker_anchors import safe_interval
    history=_history(history);job=history.folder(identifier);dest=_path(job)
    original=json.loads((job/'named.json').read_text(encoding='utf-8'));rows=original.get('segments',[]);groups={}
    for i,r in enumerate(rows):
        match=r.get('match') or {};scores=match.get('scores') or [];seconds=r['end']-r['start']
        if not r.get('name') or not match.get('accepted') or match.get('manual_confirmation') or not scores or not 4<=seconds<=30 or not safe_interval(r,rows):continue
        top=scores[0];gap=top['similarity']-scores[1]['similarity'] if len(scores)>1 else 0
        if top.get('name')!=r['name'] or top['similarity']<.75 or gap<.20:continue
        groups.setdefault(r['name'],[]).append((i,r))
    proposals=[]
    for name,members in groups.items():
        intervals=[];indices=[];remaining=25*16000
        for i,r in sorted(members,key=lambda x:x[1]['end']-x[1]['start'],reverse=True)[:3]:
            a=round((r['start']+.1)*16000);b=min(round((r['end']-.1)*16000),a+remaining)
            if b-a<3.5*16000:continue
            intervals.append([a,b]);indices.append(i);remaining-=b-a
        if 25*16000-remaining<8*16000:continue
        samples=_read(job/'audio.wav',intervals)
        try:metrics=quality(samples)
        except ValueError:continue
        cid=hashlib.sha256(json.dumps([identifier,original['audio_sha256'],intervals],sort_keys=True).encode()).hexdigest()[:24]
        audio=dest/(cid+'.wav');sf.write(audio,samples,16000,subtype='PCM_16')
        proposals.append(dict(id=cid,suggested_name=name,intervals=intervals,source_indices=indices,audio_sha256=sha(audio),**metrics))
    manifest=dict(policy=POLICY,record_id=identifier,original_named_sha256=sha(job/'named.json'),source_audio_sha256=sha(job/'audio.wav'),candidates=proposals)
    write(dest/'candidates.json',manifest)
    return manifest

def candidate(identifier,cid,history=None,verify_source=False):
    history=_history(history);job=history.folder(identifier);dest=_path(job)
    if not isinstance(cid,str) or not re.fullmatch('[a-f0-9]{24}',cid):raise ValueError('请先选择候选片段。')
    d=json.loads((dest/'candidates.json').read_text(encoding='utf-8'))
    if d.get('policy')!=POLICY or d.get('record_id')!=identifier or d.get('original_named_sha256')!=sha(job/'named.json'):raise ValueError('候选来源已变更，请重新筛选。')
    entries=[c for c in d['candidates'] if c['id']==cid]
    if len(entries)!=1:raise ValueError('候选片段不存在，请刷新。')
    p=dest/(cid+'.wav')
    if p.resolve().parent!=dest.resolve() or sha(p)!=entries[0]['audio_sha256']:raise ValueError('试听片段已改变，请重新筛选。')
    if verify_source and sha(job/'audio.wav')!=d['source_audio_sha256']:raise ValueError('原始录音已改变，不能学习此片段。')
    return job,p,entries[0],d

def _table(c):
    c.execute('CREATE TABLE IF NOT EXISTS meeting_voice_learning (revision TEXT PRIMARY KEY,profile_id TEXT,meeting_id TEXT,source_audio_sha TEXT,vector TEXT,base_embedding TEXT,previous_aux TEXT,updated_aux TEXT,provenance TEXT,created TEXT,UNIQUE(profile_id,meeting_id))')

def _aux_write(registry,value):
    Path(registry).parent.mkdir(parents=True,exist_ok=True);write(registry,value)

def confirm(request,db=DB,history=None,extractor=None,aux_extractor=None,registry=None):
    if request.get('consent') is not True:raise ValueError('请先试听，并确认所选姓名、单人讲话及本人同意。')
    identifier=request.get('record_id');job,preview,entry,manifest=candidate(identifier,request.get('candidate_id'),history,True)
    from short_speaker import embedding,unit as aux_unit,MODEL_SHA as AUX_MODEL,REGISTRY
    registry=Path(registry or REGISTRY)
    # Reconstruct from immutable recording, never learn an uploaded/edited preview.
    samples=_read(job/'audio.wav',entry['intervals']);metrics=quality(samples)
    with connect(db) as c:
        _table(c);p=c.execute('SELECT * FROM profiles WHERE id=?',(request.get('profile_id'),)).fetchone()
        if p is None or p['model']!=MODEL_SHA:raise ValueError('请选择仍然存在的人员声纹档案。')
        profile=dict(p)
        if request.get('confirmed_name')!=profile['name']:raise ValueError('人员姓名已变更，请重新选择确认。')
        count=c.execute('SELECT COUNT(*) FROM meeting_voice_learning m JOIN profile_calibrations r ON m.revision=r.id WHERE m.profile_id=? AND r.restored=0',(profile['id'],)).fetchone()[0] if c.execute("SELECT 1 FROM sqlite_master WHERE name='profile_calibrations'").fetchone() else 0
        if c.execute('SELECT 1 FROM meeting_voice_learning WHERE profile_id=? AND meeting_id=?',(profile['id'],identifier)).fetchone():raise ValueError('此人员在这场会议已有学习记录，不能重复加入；撤回后也不重复学习同一场。')
        if count>=MAX_PER_PERSON:raise ValueError('已达到5场会议补充上限，请先核对效果或撤回已有记录。')
    expected=stamp(profile['embedding'])
    vector,_=(extractor or __import__('voiceprint_core').extract_samples)(samples);vector=unit(vector)
    aux=aux_unit((aux_extractor or embedding)(samples))
    previous_raw=registry.read_bytes() if registry.exists() else None
    old_registry=json.loads(previous_raw.decode('utf-8')) if previous_raw else dict(version=1,model_sha256=AUX_MODEL,profiles={})
    if old_registry.get('version')!=1 or old_registry.get('model_sha256')!=AUX_MODEL:raise ValueError('短句参考版本已变更。')
    old_aux=old_registry['profiles'].get(profile['id']);new_registry=json.loads(json.dumps(old_registry))
    revision=uuid4().hex;aux_written=False
    try:
        with connect(db) as c:
            _table(c);c.execute('CREATE TABLE IF NOT EXISTS profile_calibrations (id TEXT PRIMARY KEY,profile_id TEXT,previous_embedding TEXT,updated_embedding TEXT,source_sha TEXT,created TEXT,restored INTEGER DEFAULT 0,UNIQUE(profile_id,source_sha))');c.execute('BEGIN IMMEDIATE')
            current=c.execute('SELECT * FROM profiles WHERE id=?',(profile['id'],)).fetchone()
            if current is None or current['name']!=profile['name'] or stamp(current['embedding'])!=expected:raise ValueError('声纹档案已变更，请重新筛选和确认。')
            active=c.execute('SELECT m.*,r.updated_embedding FROM meeting_voice_learning m JOIN profile_calibrations r ON r.id=m.revision WHERE m.profile_id=? AND r.restored=0 ORDER BY m.rowid',(profile['id'],)).fetchall()
            if active and active[-1]['updated_embedding']!=current['embedding']:raise ValueError('该人员声纹在会议学习后另有修改，请先撤回相关补充再试。')
            if len(active)>=MAX_PER_PERSON:raise ValueError('已达到5场会议补充上限。')
            base=active[0]['base_embedding'] if active else current['embedding']
            learned=unit(np.mean([json.loads(r['vector']) for r in active]+[vector.tolist()],axis=0))
            updated=json.dumps(unit(.8*unit(json.loads(base))+.2*learned).tolist())
            base_aux=json.loads(active[0]['previous_aux']) if active else old_aux
            all_aux=[json.loads(r['provenance'])['aux_vector'] for r in active]+[aux.tolist()]
            learned_aux=aux_unit(np.mean(all_aux,axis=0))
            if base_aux and base_aux.get('name')==profile['name']:
                new_aux=aux_unit(.85*aux_unit(base_aux['embedding'])+.15*learned_aux)
            else:new_aux=learned_aux
            aux_entry=dict(name=profile['name'],primary_sha256=stamp(updated),embedding=new_aux.tolist(),source_sha256=manifest['source_audio_sha256'],source=POLICY)
            provenance=dict(record_id=identifier,candidate_id=entry['id'],intervals=entry['intervals'],source_indices=entry['source_indices'],confirmed_name=profile['name'],confirmed_by_user=True,aux_vector=aux.tolist(),source_audio_sha256=manifest['source_audio_sha256'])
            created=time.strftime('%Y-%m-%d %H:%M:%S');source_key=stamp(POLICY+identifier+profile['id'])
            c.execute('INSERT INTO profile_calibrations VALUES (?,?,?,?,?,?,0)',(revision,profile['id'],current['embedding'],updated,source_key,created))
            c.execute('INSERT INTO meeting_voice_learning VALUES (?,?,?,?,?,?,?,?,?,?)',(revision,profile['id'],identifier,manifest['source_audio_sha256'],json.dumps(vector.tolist()),base,json.dumps(old_aux),json.dumps(aux_entry),json.dumps(provenance,ensure_ascii=False),created))
            c.execute('UPDATE profiles SET embedding=? WHERE id=?',(updated,profile['id']))
            new_registry['profiles'][profile['id']]=aux_entry
            if (registry.read_bytes() if registry.exists() else None)!=previous_raw:raise ValueError('短句参考已变更，请重新确认。')
            _aux_write(registry,new_registry);aux_written=True
    except BaseException:
        if aux_written:
            if previous_raw is None:registry.unlink(missing_ok=True)
            else:registry.write_bytes(previous_raw)
        raise
    return dict(name=profile['name'],profile_id=profile['id'],calibration_revision=revision,meeting_id=identifier,confirmed_by_user=True,meeting_learning_count=len(active)+1,reason='已根据人工确认补充声纹；原始声纹占至少80%，可在人员档案中撤回。',**metrics)

def restore(revision,db=DB,registry=None):
    """Return False for ordinary enrollment revisions; restore both models here."""
    from short_speaker import REGISTRY
    registry=Path(registry or REGISTRY)
    with connect(db) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='meeting_voice_learning'").fetchone():return False
        row=c.execute('SELECT * FROM meeting_voice_learning WHERE revision=?',(revision,)).fetchone()
        if row is None:return False
        calibration=c.execute('SELECT * FROM profile_calibrations WHERE id=?',(revision,)).fetchone()
        current=c.execute('SELECT * FROM profiles WHERE id=?',(row['profile_id'],)).fetchone()
        if not calibration or calibration['restored'] or current is None or current['embedding']!=calibration['updated_embedding']:raise ValueError('此版本已撤回或档案另有修改，请刷新。')
        raw=registry.read_bytes() if registry.exists() else None;value=json.loads(raw.decode('utf-8')) if raw else {}
        if value.get('profiles',{}).get(row['profile_id'])!=json.loads(row['updated_aux']):raise ValueError('短句声纹已有修改，不能覆盖，请核对。')
        old=json.loads(row['previous_aux'])
        if old is None:value['profiles'].pop(row['profile_id'],None)
        else:value['profiles'][row['profile_id']]=old
    written=False
    try:
        with connect(db) as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT embedding FROM profiles WHERE id=?',(row['profile_id'],)).fetchone()['embedding']!=calibration['updated_embedding']:raise ValueError('声纹已变更。')
            c.execute('UPDATE profiles SET embedding=? WHERE id=?',(calibration['previous_embedding'],row['profile_id']))
            c.execute('UPDATE profile_calibrations SET restored=1 WHERE id=?',(revision,))
            if (registry.read_bytes() if registry.exists() else None)!=raw:raise ValueError('短句声纹已变更。')
            _aux_write(registry,value);written=True
    except BaseException:
        if written:
            if raw is None:registry.unlink(missing_ok=True)
            else:registry.write_bytes(raw)
        raise
    return True
