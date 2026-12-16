"""Local-only Gradio entry point. Models run in separate short-lived processes."""
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
os.environ["GRADIO_TEMP_DIR"] = str(ROOT/"temp"/"gradio")
os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
os.environ["HF_HOME"] = str(ROOT/"cache"/"huggingface")
os.environ["TEMP"] = os.environ["TMP"] = str(ROOT/"temp")

def trial(audio, model, seconds, recording=None, source="file", reference_text=""):
    from trial_core import validate_request, stop_process_tree, select_audio
    try:
        audio = select_audio(audio,recording,source)
        if source == "recording" and not audio:
            raise ValueError("请先点击录音按钮，说话后停止录音，再点击开始识别。")
        validate_request(model, audio, seconds)
        if model == "aligner" and not str(reference_text or "").strip():
            raise ValueError("请填写与这段音频对应的文字，再开始对齐。")
    except ValueError as exc:
        yield str(exc), "", [], {}, None, ""
        return
    job = datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid4().hex[:6]
    output = ROOT/"results"/(job+"-"+model+".json")
    logfile = ROOT/"results"/(job+"-"+model+".log")
    interpreter = ROOT/("env-"+("qwen" if model=="aligner" else model))/"Scripts"/"python.exe"
    command = [str(interpreter), "-u", str(ROOT/"run_model.py"),
               "--model",model,"--audio",str(audio),"--seconds",str(seconds),
               "--output",str(output),"--parent-pid",str(os.getpid())]
    if model == "aligner":
        reference_file=ROOT/"results"/(job+"-aligner-input.txt")
        reference_file.write_text(reference_text.strip(),encoding="utf-8")
        command += ["--text-file",str(reference_file)]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    started = time.monotonic()
    process = None
    try:
        with logfile.open("w",encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log,
                stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            while process.poll() is None:
                if time.monotonic()-started > 600:
                    stop_process_tree(process)
                    process.wait(timeout=30)
                    raise RuntimeError("本次运行超过 10 分钟，已停止；请缩短音频后重试。")
                logs=logfile.read_text(encoding="utf-8",errors="replace")[-12000:]
                yield f"正在运行 {model}，已等待 {int(time.monotonic()-started)} 秒。首次加载较慢。", "", [], {}, None, logs
                time.sleep(2)
        logs=logfile.read_text(encoding="utf-8",errors="replace")[-16000:]
        if process.returncode != 0 or not output.exists():
            yield "运行失败，原因见下方日志。", "", [], {}, None, logs
            return
        result=json.loads(output.read_text(encoding="utf-8"))
        rows=[[s["start"],s["end"],s["speaker"],s["text"]] for s in result["segments"]]
        metrics={k:result[k] for k in ["processed_seconds","load_seconds","inference_seconds",
                    "inference_rtf","total_seconds","peak_process_memory_gib","device","dtype","generated_tokens","possibly_truncated"]}
        status = ("输出已达到长度上限，可能未识别完整；请缩短音频后重试。"
                  if result.get("possibly_truncated") else "已完成；模型进程已退出，内存已释放。")
        yield status,result["text"],rows,metrics,str(output),logs
    except Exception as exc:
        yield f"运行失败：{exc}", "", [], {}, None, str(exc)
    finally:
        if process is not None and process.poll() is None:
            stop_process_tree(process)
            process.wait(timeout=30)

def serve():
    import gradio as gr
    import psutil
    (ROOT/"work"/"server.json").write_text(json.dumps({
        "pid":os.getpid(),"created":psutil.Process().create_time()
    }),encoding="utf-8")
    with gr.Blocks(title="本地中文语音识别试用") as demo:
        gr.Markdown("# 本地中文语音识别与对齐\n录音或上传音频，选择模型后开始。ForcedAligner 还需要填写音频对应的文字。")
        gr.Markdown("CPU 模式 · 每次只运行一个模型 · 默认识别前 15 秒，最多 30 秒 · 原始文件不会修改")
        source=gr.Radio(choices=[("麦克风录音","recording"),("文件／预置样例","file")],
            value="recording",label="音频来源")
        recording=gr.Audio(sources=["microphone"],type="filepath",format=None,
            label="直接录音（建议先说 5～10 秒）",interactive=True)
        with gr.Accordion("上传文件或使用预置样例（需选择上方的文件来源）",open=False):
            audio=gr.File(label="音频或视频文件",value=None,
                file_types=[".wav",".mp3",".m4a",".flac",".ogg",".aac",".mp4",".webm"])
        with gr.Row():
            model=gr.Dropdown(choices=[("Qwen3-ASR-0.6B","qwen"),("MOSS-0.9B（含说话人和时间戳）","moss"),
                ("Qwen3-ForcedAligner-0.6B（文字与音频对齐）","aligner")],
                value="qwen",label="模型")
            seconds=gr.Slider(minimum=1,maximum=30,value=15,step=1,label="只识别开头多少秒")
        reference=gr.Textbox(label="对应文字（仅 ForcedAligner 需要，中文）",lines=3,
            placeholder="预置中文样例的原文：甚至出现交易几乎停滞的情况。",
            info="文字须对应实际处理的前 N 秒音频。可先用 Qwen 识别，再将文字粘贴到这里；请去除 MOSS 的说话人和时间标签。")
        gr.Markdown("ForcedAligner 只为给定文字估计字词时间，不纠正错字、不识别说话人；重叠讲话时需谨慎核对。")
        button=gr.Button("开始识别／对齐",variant="primary")
        status=gr.Textbox(label="状态",interactive=False)
        text=gr.Textbox(label="识别文本／对齐原文／MOSS 原始标注",lines=5,interactive=False)
        segments=gr.Dataframe(headers=["开始（秒）","结束（秒）","说话人","文字"],
            datatype=["number","number","str","str"],label="时间标注（MOSS 为说话片段，ForcedAligner 为字词）",interactive=False)
        metrics=gr.JSON(label="运行指标（时间单位：秒；内存单位：GiB；RTF 越小越快）")
        output=gr.File(label="下载本次 JSON 结果",interactive=False)
        with gr.Accordion("运行日志",open=False):
            logs=gr.Textbox(lines=12,interactive=False)
        gr.Markdown("结果也会保存在 results。Qwen ASR 单独识别时不输出说话人或时间戳；选择 ForcedAligner 可对给定文字生成时间戳。RTF 为识别／对齐调用耗时（含特征处理）÷ 实际处理音频时长；总耗时含首次加载。")
        button.click(trial,[audio,model,seconds,recording,source,reference],[status,text,segments,metrics,output,logs],
            concurrency_limit=1,concurrency_id="local-inference",api_name="transcribe")
        from minutes_ui import generate_minutes
        gr.Markdown("## 生成会议纪要\n粘贴文字或使用上方识别结果，最多1500字，全部在本机 CPU 运行。\n4B为结构化纪要试验版，可能遗漏信息或错误分配任务，不能直接用于正式分工；1.7B为较保守的原文依据版。两种模式都需要核对，不能只按输出质量判断模型大小。")
        minutes_model=gr.Dropdown(choices=[('4B Instruct 量化版（试验，需审核）','qwen3:4b-instruct-2507-q4_K_M'),('1.7B 原文依据版（需核对）','qwen3:1.7b')],
            value='qwen3:4b-instruct-2507-q4_K_M',label='纪要模型与处理方式')
        copy_text=gr.Button("使用上方识别结果")
        minutes_source=gr.Textbox(label="会议转写原文（可修改）",lines=6,
            placeholder="先完成语音识别再点上面的按钮，或在这里粘贴会议文字。")
        copy_text.click(lambda value:value,inputs=text,outputs=minutes_source,queue=False,api_name="copy_transcript")
        minutes_button=gr.Button("生成会议纪要",variant="primary")
        minutes_status=gr.Textbox(label="纪要生成状态",interactive=False)
        minutes_text=gr.Textbox(label="会议纪要（需人工核对）",lines=12,interactive=False)
        minutes_metrics=gr.JSON(label="纪要运行指标")
        minutes_files=gr.File(label="下载纪要 TXT 和原文及指标 JSON",file_count="multiple",interactive=False)
        gr.Markdown("纪要模型整理文字，不重新识别录音。说话人标签不等于真实姓名；未明确的责任人和日期不应补写。全部处理在本机完成。")
        minutes_button.click(generate_minutes,inputs=[minutes_source,minutes_model],
            outputs=[minutes_status,minutes_text,minutes_metrics,minutes_files],
            concurrency_limit=1,concurrency_id="local-inference",api_name="minutes")
    demo.queue(default_concurrency_limit=1,max_size=2).launch(
        server_name="127.0.0.1",server_port=7868,inbrowser="--open" in __import__("sys").argv,share=False,
        allowed_paths=[str(ROOT/"audio"),str(ROOT/"results")],
        show_error=True)

def launch():
    import msvcrt
    import psutil
    marker=ROOT/"work"/"server.json"
    try:
        record=json.loads(marker.read_text(encoding="utf-8"))
        previous=psutil.Process(record["pid"])
        same_time=abs(previous.create_time()-record["created"]) < 0.1
        same_script=any(Path(arg).resolve()==ROOT/"app.py" for arg in previous.cmdline() if arg.endswith("app.py"))
        if same_time and same_script:
            print("Local ASR server is already running: http://127.0.0.1:7868",flush=True)
            if "--open" in __import__("sys").argv:
                import webbrowser
                webbrowser.open("http://127.0.0.1:7868")
            return
    except (OSError,ValueError,KeyError,psutil.Error):
        pass
    with open(ROOT/"work"/"server.lock","a+b") as lock:
        lock.seek(0,2)
        if lock.tell()==0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print("Local ASR server is already starting or running: http://127.0.0.1:7868",flush=True)
            if "--open" in __import__("sys").argv:
                import webbrowser
                webbrowser.open("http://127.0.0.1:7868")
            return
        try:
            serve()
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

if __name__=="__main__":
    launch()
