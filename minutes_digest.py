"""Readable deterministic prose from final facts; no free generation of facts."""
import copy,re

def summarize_verified(sections,source=''):
    result=copy.deepcopy(sections);decisions=result.get('decisions',[]);actions=result.get('actions',[]);pending=result.get('pending',[])
    pieces=[]
    if decisions:
        texts=[]
        for item in decisions:
            text=re.sub(r'^(?:今天|本次|现在|最后)?(?:明确决定|决定|确认)[：:]?','',item['text']).strip('。；， ')
            text=re.sub(r'^(?:这个|那个|这项|该项)(?=.{2,20}取消$)','',text)
            if text and text not in texts:texts.append(text)
        if texts:pieces.append('会议确定：'+'；'.join(texts)+'。')
    if actions:
        tasks=[]
        for a in actions:
            text=(a['owner']+'负责'+a['task']) if a['owner']!='未明确' else (a['task']+'（负责人未明确）')
            if text not in tasks:tasks.append(text)
        pieces.append('任务安排：'+'；'.join(tasks)+'。')
    if pending:pieces.append(f'另有{len(pending)}项事项待确认。')
    if decisions or actions:
        summary=''.join(pieces)
        if len(summary)>420:summary=f'本次提取到{len(decisions)}项已确定事项、{len(actions)}项待办任务和{len(pending)}项待确认事项，具体内容见下文。'
        result['summary']=summary
    elif source and not result.get('change_audit'):
        from minutes_discussion import discussion_digest
        summary,ids=discussion_digest(source)
        if summary:
            result['summary']=summary+((' '+pieces[-1]) if pending else '')
            result['summary_method']='source_discussion_digest_v1'
            result['summary_source_ids']=ids
            return result
    elif pending:
        prior=result.get('summary','')
        result['summary']=(prior+' ' if prior.startswith('原文讨论摘录') else '')+pieces[-1]
    # When nothing is established, retain only explicitly labelled source
    # excerpts supplied upstream; never revive a removed task's old abstract.
    elif result.get('change_audit'):result['summary']=''
    result['summary_method']='verified_fact_template_v2'
    result['summary_source_ids']=sorted({i for key in ['decisions','actions','pending'] for item in result.get(key,[]) for i in item.get('source_ids',[])})
    return result
