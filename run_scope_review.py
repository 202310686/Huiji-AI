"""Verify an anchored audio clip with the local MOSS model."""
import argparse
import json
import msvcrt
import os
from pathlib import Path
import wave

ROOT = Path(os.environ.get('ASR_APP_ROOT', Path(__file__).resolve().parent))
RATE = 16000
PCM_FORMAT = (1, 2, RATE)


def clip_pcm(source, destination, start, end):
    with wave.open(str(source), 'rb') as reader:
        if reader.getparams()[:3] != PCM_FORMAT or not 0 <= start < end <= reader.getnframes():
            raise ValueError('复听裁剪范围与原音频参数不符。')
        reader.setpos(start)
        samples = reader.readframes(end - start)
    if len(samples) != PCM_FORMAT[1] * (end - start):
        raise ValueError('复听音频读取不完整。')
    with wave.open(str(destination), 'wb') as writer:
        writer.setparams((*PCM_FORMAT, 0, 'NONE', 'not compressed'))
        writer.writeframes(samples)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--audio', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--parent-pid', type=int, required=True)
    parser.add_argument('--start-frame', type=int, required=True)
    parser.add_argument('--end-frame', type=int, required=True)
    parser.add_argument('--scope-key', required=True)
    args = parser.parse_args()

    from fast_local_audit import short_reversal
    from long_meeting import file_hash, write_json
    from trial_core import watch_parent
    watch_parent(args.parent_pid)
    scope_key = json.loads(args.scope_key)
    original = args.audio.resolve()
    if file_hash(original) != args.sha256:
        raise ValueError('原分段快照不符。')
    if not 3 * RATE <= args.end_frame - args.start_frame <= 12 * RATE:
        raise ValueError('局部复听裁剪时长不符。')
    if args.output.resolve().parent != original.parent:
        raise ValueError('复听输出路径不符。')
    crop = args.output.with_suffix('.clip.wav')
    clip_pcm(original, crop, args.start_frame, args.end_frame)
    crop_sha = file_hash(crop)

    with (ROOT / 'work/inference.lock').open('a+b') as lock:
        lock.seek(0, 2)
        if not lock.tell():
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            from minutes_runtime import release_for_speech
            from moss_session import MossSession
            release_for_speech(force=True)
            print('正在加载本机 MOSS 以复核短音频。', flush=True)
            engine = MossSession()
            short = engine.transcribe(crop, crop_sha)
            if short_reversal(short, scope_key):
                selected, method = short, 'cropped'
            else:
                print('短音频未提供明确的否定词证据，复用已加载模型核对完整分段。', flush=True)
                selected, method = engine.transcribe(original, args.sha256), 'whole_fallback'
            if file_hash(original) != args.sha256 or file_hash(crop) != crop_sha:
                raise ValueError('复听期间音频快照发生变化。')

            review = dict(method=method, source_sha256=args.sha256, clip_sha256=crop_sha,
                          clip=str(crop.resolve()), start_frame=args.start_frame, end_frame=args.end_frame,
                          short_load_seconds=short['load_seconds'],
                          short_inference_seconds=short['inference_seconds'])
            if method == 'whole_fallback':
                review['short_response'] = short
            write_json(args.output, dict(selected, scope_review=review))
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == '__main__':
    main()
