"""Within-chunk voice evidence pooling; diarization labels are not identity proof."""
import copy
import numpy as np


def match_speaker_groups(rows,samples,match_audio):
    updated=copy.deepcopy(rows);decisions={};groups={}
    for i,row in enumerate(rows):
        if row['speaker'] in ['', '未标注']:continue
        if row['eligible'] or row['reason']=='片段太短，不填写姓名':
            start=max(0,int((row['start']+.1)*16000))
            end=min(len(samples),int((row['end']-.1)*16000))
            if abs(row['end']-row['start']-3.2)<1e-6:
                start=max(0,round((row['start']+.1)*16000));end=min(len(samples),round((row['end']-.1)*16000))
            if end-start>=int(.6*16000):groups.setdefault(row['speaker'],[]).append((i,samples[start:end]))
    def safe_match(audio):
        try:return match_audio(audio)
        except ValueError as exc:return dict(accepted=False,reason=str(exc),scores=[])
    def identity(match):
        scores=match.get('scores') or []
        return scores[0].get('id') if match.get('accepted') and scores else None
    for members in groups.values():
        pooled=np.concatenate([audio for _,audio in members])[:30*16000]
        if len(members)<2 or len(pooled)<int(3.2*16000):
            for i,audio in members:
                if rows[i]['eligible']:decisions[i]=safe_match(audio)
            continue
        result=safe_match(pooled)
        # Retain independent evidence from every sufficiently long turn.
        # A high pooled score must not conceal an inconsistent long turn.
        checks=[dict(index=i,match=safe_match(audio)) for i,audio in members if rows[i]['eligible']]
        if identity(result) and any(identity(c['match'])!=identity(result) for c in checks):
            confirmed={identity(c['match']) for c in checks if identity(c['match'])}
            if any(person!=identity(result) for person in confirmed):
                result=dict(result,accepted=False,name='',reason='同标签内存在已通过阈值的不同身份，保留匿名')
            else:
                for check in checks:
                    i=check['index'];decision=copy.deepcopy(check['match'])
                    decision['method']='independent_turn_after_uncertain_pool_v2'
                    if decision.get('accepted'):decision['reason']='本句独立通过姓名匹配；同组其他句证据不足，未传播姓名'
                    decisions[i]=decision
                continue
        elif result.get('accepted'):
            result=dict(result,reason='同一分段同标签声音汇总匹配；身份仍需核对')
        result.update(method='within_chunk_speaker_pool_v1',source_indices=[i for i,_ in members],
                      pooled_audio_seconds=len(pooled)/16000,individual_checks=checks)
        for i,_ in members:
            updated[i]['eligible']=True;updated[i]['reason']=''
            decisions[i]=copy.deepcopy(result)
    return updated,decisions
