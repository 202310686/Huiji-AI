"""Enrollment quality policy and explicit, reversible voice supplementation."""
import hashlib,json
import numpy as np
from voiceprint_core import DB,connect,extract_samples,save_profile,identify_embedding
from voiceprint_calibration import supplement,restore,recover_supplement

READING='大家好，我是{姓名}。今天我们测试会议记录系统。请先检查麦克风位置和录音音量，再测试背景噪声和多人轮流讲话。测试结束后，我们一起核对转写文字、说话人姓名和会议纪要，记录问题，并确定下一步的改进计划。'
SECOND_READING='接下来我介绍一下今天的工作安排。上午先整理需要测试的材料，下午检查系统的运行情况。如果遇到问题，请记录发生的时间和具体表现，方便后面查找原因。大家可以提出不同的意见，我们逐项讨论，确认之后再安排下一步工作。'

def reading_example(name=''):
    name=str(name or '').strip()
    if not name or len(name)>40 or any(ord(ch)<32 for ch in name):name='你的姓名'
    return READING.replace('{姓名}',name)

def enrollment_quality(samples):
    samples=np.asarray(samples,dtype=np.float32)
    if samples.ndim!=1 or not np.isfinite(samples).all():raise ValueError('录音数据无效。')
    seconds=len(samples)/16000
    if not 20<=seconds<=30:raise ValueError(f'录入或补充声纹需要20~30秒录音，当前为{seconds:.2f}秒或更长；请自然朗读例句后重试。测试姓名仍可使用3~30秒录音。')
    frames=samples[:len(samples)//320*320].reshape(-1,320)
    rms=np.sqrt(np.mean(frames**2,axis=1))
    # A single microphone pop must not set the activity threshold for all speech.
    reference=float(np.percentile(rms,95));active=float(np.count_nonzero(rms>max(.003,reference*.08))*.02)
    if active<10 or np.sqrt(np.mean(samples**2))<.003:raise ValueError(f'有效声音约{active:.1f}秒，不足10秒或音量过低；请减少静音、靠近麦克风重录。此处仅按音量筛查。')
    clipped=float(np.mean(np.abs(samples)>=.999))
    if clipped>.03:raise ValueError('录音削波失真较多，请降低麦克风音量后重录。')
    return dict(recorded_seconds=seconds,active_seconds=active,clipped_fraction=clipped,quality_note='音量筛查不等于VAD或多人检测；需要人工确认是清晰单人讲话。')

def restorable_revisions(db=DB):
    with connect(db) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='profile_calibrations'").fetchone():return []
        rows=c.execute('SELECT r.id,r.created,p.name FROM profile_calibrations r JOIN profiles p ON p.id=r.profile_id WHERE r.restored=0 AND r.updated_embedding=p.embedding ORDER BY r.created DESC,r.id').fetchall()
        return [dict(r) for r in rows]

def execute(request,db=DB,extractor=None):
    action=request.get('action')
    if action=='meeting_candidates':
        from meeting_learning import prepare
        return prepare(request.get('record_id'))
    if action=='meeting_learn':
        from meeting_learning import confirm
        return confirm(request,db=db,extractor=extractor)
    if action=='restore':
        if request.get('revision') not in [r['id'] for r in restorable_revisions(db)]:raise ValueError('此补充记录已变更或不可撤回，请刷新可撤回记录。')
        from meeting_learning import restore as restore_meeting
        if not restore_meeting(request.get('revision'),db):restore(request.get('revision'),db)
        return dict(restored_revision=request['revision'],reason='已撤回此补充版本，之后的识别使用恢复后的声纹。')
    if action not in ['enroll','supplement','identify']:raise ValueError('不支持的操作。')
    if action in ['enroll','supplement'] and request.get('consent') is not True:raise ValueError('请确认声音本人同意，且录音是所选人员本人单独讲话。')
    profile=None
    if action=='supplement':
        with connect(db) as c:
            row=c.execute('SELECT * FROM profiles WHERE id=?',(request.get('profile_id'),)).fetchone()
            if row is None:raise ValueError('请选择仍然存在的人员档案，不能根据猜测姓名学习。')
            profile=dict(row)
    if action=='enroll' and not str(request.get('name') or '').strip():raise ValueError('请填写姓名。')
    from trial_core import decode_audio
    samples=decode_audio(request.get('audio'),31)
    quality=enrollment_quality(samples) if action in ['enroll','supplement'] else {}
    source_sha=hashlib.sha256(samples.astype('<f4',copy=False).tobytes()).hexdigest() if action=='supplement' else None
    if action=='supplement':
        recovered=recover_supplement(profile['id'],profile['name'],source_sha,db)
        if recovered:return dict(name=profile['name'],profile_id=profile['id'],calibration_revision=recovered,source_sha256=source_sha,already_applied=True,**quality)
    vector,metrics=(extractor or extract_samples)(samples)
    if action=='enroll':result=dict(enrolled_id=save_profile(request['name'],vector,db),name=request['name'].strip())
    elif action=='identify':result=identify_embedding(vector,request['selected'],request['threshold'],request['margin'],db)
    else:
        revision=supplement(profile['id'],profile['name'],vector,source_sha,hashlib.sha256(profile['embedding'].encode()).hexdigest(),db)
        result=dict(name=profile['name'],profile_id=profile['id'],calibration_revision=revision,source_sha256=source_sha,
                    reason='已按人工确认补充声纹，旧版本可撤回；请换一段新录音验证，不会自动学习预测结果。')
    if action in ['enroll','supplement']:
        try:
            from short_speaker import update_reference
            update_reference(result.get('enrolled_id') or result.get('profile_id'),samples,db)
            result['short_reference_updated']=True
        except Exception as exc:result['short_reference_warning']='主声纹已保存，短句参考未更新：'+str(exc)
    result.update(metrics);result.update(quality)
    return result
