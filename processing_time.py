"""User-facing wall time, including worker startup and model loading."""
import time

def duration(seconds):
    if seconds is None:return '未记录'
    seconds=max(0,int(seconds))
    hours,seconds=divmod(seconds,3600);minutes,seconds=divmod(seconds,60)
    return (f'{hours}小时' if hours else '')+(f'{minutes}分' if minutes or hours else '')+f'{seconds}秒'

def timing_text(timing):
    if not timing:return ''
    if timing.get('transcription_reused'):
        speech='复用已保存的文字，无需重新转换'
    else:speech=duration(timing.get('transcription_seconds'))
    minutes=duration(timing.get('minutes_seconds')) if timing.get('minutes_seconds') is not None else '尚未开始'
    return f'本次耗时｜语音转文字：{speech}；生成纪要：{minutes}；合计：{duration(timing.get("total_seconds"))}'

class ProcessingClock:
    def __init__(self,clock=None):
        self.clock=clock or time.monotonic;self.started=self.clock();self.speech_end=None;self.minutes_start=None;self.finished=None;self.reused=False
    def speech_done(self,reused=False):
        self.speech_end=self.clock();self.reused=reused
    def start_minutes(self):self.minutes_start=self.clock()
    def finish(self):self.finished=self.clock()
    def snapshot(self):
        now=self.finished if self.finished is not None else self.clock()
        return dict(transcription_seconds=max(0,(self.speech_end if self.speech_end is not None else now)-self.started),
                    transcription_reused=self.reused,
                    minutes_seconds=max(0,now-self.minutes_start) if self.minutes_start is not None else None,
                    total_seconds=max(0,now-self.started),basis='current_run_wall_time')


def timing_panel(metrics):
    """Always visible phase times; do not expose internal JSON to users."""
    timing=metrics.get('timing') if isinstance(metrics,dict) else None
    if not isinstance(timing,dict):
        return '语音转文字耗时：等待录音\n生成纪要耗时：尚未开始\n总耗时：0秒'
    speech='复用已保存的会议文字' if timing.get('transcription_reused') else duration(timing.get('transcription_seconds'))
    minutes=duration(timing.get('minutes_seconds')) if timing.get('minutes_seconds') is not None else '尚未开始'
    return f'语音转文字耗时：{speech}\n生成纪要耗时：{minutes}\n总耗时：{duration(timing.get("total_seconds"))}'
