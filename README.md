# 会记 Huiji-AI｜本地语音转写与会议纪要助手

会记是一款 Windows 桌面应用，支持本地转写、说话人匹配和长录音断点续做。整理纪要时，可以沿着待办事项的原文编号回查发言，核对谁负责、何时完成，以及哪些问题还没定。

**[下载源码](https://github.com/202310686/Huiji-AI/archive/refs/heads/main.zip) · [查看离线示例](demo.py) · [下载演示视频](docs/huiji-demo.mp4?raw=1)**

![在会记中搜索产品周会，查看待办并展开会议原文](docs/huiji-preview.gif)

> 界面演示使用虚构会议和模拟的本地服务响应。画面来自项目的[启动页与会议阅读器](startup_white.py)，纪要由下方示例生成。演示未运行语音识别或大模型推理。

## 用三句对话试一试

下载并解压源码，在包含 `demo.py` 的目录中执行以下命令。示例和测试仅使用 Python 3.11 标准库，无需录音、GPU 或网络。完整桌面应用需要另行准备模型和运行环境。

~~~sh
python demo.py
python -m unittest -v test_public
~~~

示例用虚构对话和预设的模型分类，调用项目实际的原文核验与排版代码。为了观察系统如何处理错误，示例故意把一个问题标记成决议，并漏掉最后一句。

| 原文 | 核验后 |
| --- | --- |
| 小陈：我负责整理测试报告，周五前完成。 | 待办归到小陈，保留“周五前”和原文编号 |
| 小林：是否需要增加导出功能？ | 从决议移到待确认事项 |
| 小陈：预算下周再讨论。 | 列入未覆盖原文，提示人工核对 |

修改 `demo.py` 中的 SOURCE 和 LABELS 可以观察不同输入的处理结果。示例没有执行语音识别或大模型推理。

## 从录音到纪要

~~~mermaid
flowchart LR
  A[录音或导入] --> B[按停顿分段]
  B --> C[识别与说话人匹配]
  C --> D[转写校对]
  D --> E[纪要生成]
  E --> F[核验原句与任务归属]
  F --> G[人工复核与导出]
~~~

| 想了解的问题 | 代码入口 |
| --- | --- |
| 分段会漏掉音频吗？ | [分段连续性检查](meeting_boundaries.py)和[长录音任务](long_meeting.py) |
| 如何处理短发言和身份不确定的片段？ | [说话人策略](speaker_policy.py)和[声纹注册](voiceprint_enrollment.py) |
| 怎样追溯纪要依据？ | [原文编号](minutes_source_catalog.py)、[条目核验](minutes_core.py)和[任务字段](minutes_task_fields.py) |
| 何时预加载模型，哪些结果可以复用？ | [预加载](minutes_preload.py)和[检查点](minutes_checkpoint.py) |
| 桌面窗口怎样启动本地服务？ | [Windows 主程序](desktop/DesktopHost.cs)和[Python 服务](desktop_server.py) |

## Windows 桌面外壳

在安装了 .NET Framework 4.x 的 Windows x64 开发环境中，从仓库根目录运行以下 PowerShell 命令。第一步联网下载 Microsoft WebView2 SDK，按 desktop/sdk-source.json 核对 SHA-256 后提取三个 DLL。构建脚本使用系统 csc.exe 编译。

~~~powershell
python desktop/restore_sdk.py
.\desktop\Build.ps1
.\desktop\HostChecks.exe
~~~

HostChecks 仅检查本机回环连接的响应头和响应体超时。启动桌面程序还需 WebView2 Runtime、env-qwen/Scripts/python.exe 及下述配套环境。

## 运行边界

这是源码快照。完整应用依赖多个推理环境，尚未在干净机器上复现全流程。请先运行上面的离线示例。

- 界面与服务使用 Gradio、FastAPI、Uvicorn。音频处理涉及 NumPy、SoundFile、PyAV 等。
- 本地语音路径涉及 SenseVoice、sherpa-onnx、ONNX Runtime。其他路径还涉及 MOSS、Qwen ASR、SpeakerLab、PyTorch 和 Transformers。模型实现、权重和运行时需要另行准备。
- 纪要模块有 Ollama 本地服务路径，默认本机端口为 11435。GPU 后端可另行配置，使用真实录音前应核对处理位置和访问权限。
- 仓库不附带会议记录、声纹库、个人纠错词典、运行缓存、私有配置或开发工作目录。使用者应自行取得录音和声纹处理授权。
- 公开示例的 10 项单元测试覆盖纪要证据、音频分段边界与预加载条件。它们不衡量识别准确率，也不验证完整客户端。

## 开发与许可

郑浩男在研发部实习期间使用 Codex 辅助开发，主要负责提出功能需求、复现问题、反馈修改意见和测试验收。

本项目原创部分采用 [MIT 许可证](LICENSE)，版权归郑浩男所有。随附的第三方材料保留各自的许可。

## 第三方材料

中文模板参考 [Meetily](https://github.com/Zackriya-Solutions/meetily)，随附[来源及版本](third_party/meetily/UPSTREAM.json)与[原始许可](third_party/meetily/LICENSE.md)。WebView2 见 [Microsoft 许可](desktop/WebView2-LICENSE.txt)。外部模型和运行环境遵循各自许可。
