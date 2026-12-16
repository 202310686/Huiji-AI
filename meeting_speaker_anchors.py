"""Ephemeral within-meeting acoustic references, never voiceprint training."""
import copy,json,hashlib,math

POLICY='corroborated_same_meeting_anchors_v16'

def signature(rows):
    value=[{k:r.get(k) for k in ['start','end','speaker','text','name','match']} for r in rows]
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def safe_interval(row,rows):
    a,b=row.get('start'),row.get('end')
    if any(not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in [r.get('start'),r.get('end')]) for r in rows):return False
    return all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in [a,b]) and 0<=a<b and not any(other is not row and min(b,other['end'])-max(a,other['start'])>.04 for other in rows)

def refine(rows,samples,selected,audio_sha256,extractor=None):
    import numpy as np
    from short_speaker import embedding,quality,unit,decide,MODEL_SHA
    extractor=extractor or embedding
    report=dict(policy=POLICY,source_signature=signature(rows),audio_sha256=audio_sha256,model_sha256=MODEL_SHA,anchors=[],updates=[])
    known={};targets=[]
    for index,r in enumerate(rows):
        if not safe_interval(r,rows):continue
        seconds=r['end']-r['start'];match=r.get('match') or {};scores=match.get('scores') or []
        if r.get('name') and match.get('accepted') and not match.get('manual_confirmation') and scores and scores[0].get('id') in selected and scores[0].get('name')==r['name'] and 4<=seconds<=30:
            gap=scores[0]['similarity']-scores[1]['similarity'] if len(scores)>1 else 0
            strong=scores[0]['similarity']>=.75 and gap>=.20
            corroboratable=scores[0]['similarity']>=max(.5,match.get('threshold',.5)) and gap>=max(.1,match.get('margin',.1)) and r.get('chunk') is not None
            if strong or corroboratable:known.setdefault(r['name'],[]).append((index,r))
        elif not r.get('name') and 1.5<=seconds<=4 and not any(word in r.get('reason','') for word in ['重叠','冲突','无效']):targets.append((index,r))
    if len(known)<2 or not targets:return report
    profiles=[]
    for name,members in known.items():
        members=sorted(members,key=lambda p:p[1]['match']['scores'][0]['similarity'],reverse=True)[:3];vectors=[];indices=[]
        strong=any(r['match']['scores'][0]['similarity']>=.75 and r['match']['scores'][0]['similarity']-r['match']['scores'][1]['similarity']>=.20 for _,r in members)
        if not strong and len({r.get('chunk') for _,r in members})<2:continue
        for index,r in members:
            audio=samples[round((r['start']+.1)*16000):round((r['end']-.1)*16000)]
            try:vectors.append(unit(extractor(audio)));indices.append(index)
            except (OSError,ValueError,RuntimeError,KeyError,TypeError):continue
        if not vectors:continue
        if not strong and len(vectors)<2:continue
        if any(np.dot(vectors[x],vectors[y])<(.50 if strong else .75) for x in range(len(vectors)) for y in range(x)):continue
        profile=dict(id=members[0][1]['match']['scores'][0]['id'],name=name,embedding=unit(np.mean(vectors,axis=0)))
        profiles.append(profile);report['anchors'].append(dict(name=name,profile_id=profile['id'],source_indices=indices))
    if len(profiles)<2:return report
    for index,r in targets:
        views=[];extra=max(0.,(r['end']-r['start']-3.2)/2)
        try:
            for trim in [extra+.02,extra+.05]:
                audio=samples[round((r['start']+trim)*16000):round((r['end']-trim)*16000)];quality(audio)
                views.append(decide(extractor(audio),profiles,threshold=.70,margin=.20))
        except (OSError,ValueError,RuntimeError,KeyError,TypeError):continue
        if not all(v['accepted'] for v in views) or len({v['scores'][0]['id'] for v in views})!=1:continue
        if any(other.get('name') and other['speaker']==r['speaker'] and other['name']!=views[0]['name'] for other in rows):continue
        match=copy.deepcopy(min(views,key=lambda v:v['scores'][0]['similarity']))
        match.update(method=POLICY,views_checked=2,reference_source='verified_long_turns_in_current_audio',reason='本场清晰长发言作为临时声音参考，两种裁剪短句复核一致通过；未修改人员声纹')
        report['updates'].append(dict(index=index,name=match['name'],match=match))
    return report

def apply(rows,report,audio_sha256):
    from short_speaker import MODEL_SHA
    if report.get('policy')!=POLICY or report.get('model_sha256')!=MODEL_SHA or report.get('source_signature')!=signature(rows) or report.get('audio_sha256')!=audio_sha256:raise ValueError('本场声音复核来源不匹配，未采用。')
    result=copy.deepcopy(rows);names={a['name'] for a in report.get('anchors',[])}
    for update in report.get('updates',[]):
        index=update.get('index');match=update.get('match',{})
        if type(index) is not int or not 0<=index<len(rows) or rows[index].get('name') or update.get('name') not in names or not match.get('accepted') or match.get('views_checked')!=2:raise ValueError('本场声音复核结果无效。')
        result[index].update(name=update['name'],match=match,reason=match['reason'])
    return result


def pipeline_hash():
    from pathlib import Path
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

def load_report(job,rows,audio_sha256):
    from pathlib import Path
    from voiceprint_core import DB
    from meeting_name_sync import library_token
    path=Path(job)/'meeting-speaker-refinement.json'
    if not path.is_file():return {}
    try:
        d=json.loads(path.read_text(encoding='utf-8'))
        if d.get('pipeline_hash')!=pipeline_hash() or d.get('library_token')!=library_token(DB):return {}
        apply(rows,d,audio_sha256)
        return d
    except (OSError,ValueError,KeyError,TypeError):return {}

def finish(job,task,results,stop=lambda:None):
    from long_meeting import merge,write_json
    from voiceprint_core import DB
    from meeting_name_sync import library_token
    import soundfile as sf
    stop();token=library_token(DB);rows=merge(task,results,job/'audio.wav',refinement=False)['segments']
    if load_report(job,rows,task['sha256']):return
    samples,_=sf.read(job/'audio.wav',dtype='float32')
    report=refine(rows,samples,task['selected'],task['sha256']);stop()
    if library_token(DB)!=token:raise ValueError('本场声音复核期间声纹档案发生变化，请重试。')
    report.update(library_token=token,pipeline_hash=pipeline_hash())
    write_json(job/'meeting-speaker-refinement.json',report)
