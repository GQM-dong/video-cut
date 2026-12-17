# 群舞直拍 · Windows 与 Mac 本地工具

从群舞全景中为每位舞者导出全身或近景直拍，也可以直接增强一条已有的个人视频。适合固定机位、一镜到底、站位变化不大的群舞。视频始终在本机处理，无需 API Key。安装时下载依赖和模型，之后可断网使用。

## Windows 快速开始

面向 64 位 Windows 10/11 和 NVIDIA 显卡，默认按 RTX 5060 Ti 16 GB 显存、16 GB 系统内存设计。Windows 和这张显卡尚未实机验证。

1. 更新 NVIDIA 驱动。安装 64 位 Python 3.12 或 3.13、FFmpeg 7 及以上版本（含 ffprobe、libx264）和 curl。若已安装这些工具，直接进行下一步。使用 WinGet 的电脑可在 PowerShell 中运行下列命令，再打开一个新窗口。

   ```powershell
   winget install --id Python.Python.3.12 --exact
   winget install --id Gyan.FFmpeg --exact
   ```

2. [下载代码压缩包](https://github.com/GQM-dong/video-cut/archive/refs/heads/main.zip)，完整解压到本地文件夹。双击 `setup-windows.cmd`。首次设置需要联网，下载量较大。脚本会创建独立环境，安装 [PyTorch 2.8.0 的 CUDA 12.8 版本](https://pytorch.org/get-started/previous-versions/)，校验所有模型，并让显卡实际运行两种增强模式的小样本。
3. 确认窗口中显示显卡名称、CUDA 版本、`fast 通过` 和 `detail 通过`。双击 `start-windows.cmd`，在自动打开的浏览器中处理视频。处理期间保持命令窗口打开。下次只需双击启动脚本。

### 选择增强方式

| 你手上的视频 | 导出方式 | 操作 |
| --- | --- | --- |
| 已经裁好的个人直拍，如 `01.mp4` | 增强已有个人直拍 | 选择精细或快速，再拖入视频。保留完整构图 |
| 一段群舞，只要某一人 | 手动调整后导出 | 导入前选好 AI 模式。导入后选编号和画幅，点「只选当前镜头」再导出 |
| 一段群舞，需要所有人 | 仅全身、仅近景或全身 + 近景 | 导入前选好 AI 模式。程序从原片直接裁剪和增强，按人依次导出 |

建议先用几秒钟的片段测试。自动模式无需预览，完成后页面会显示文件夹路径。已有直拍的输出在新文件夹的 `增强/01.mp4`。群舞按构图在 `全身` 或 `近景`。默认目录为用户主目录下的 `Desktop`。

- **关闭**保留原来的批量裁剪流程，默认选中。
- **快速**使用 Real-ESRGAN general-x4v3 逐帧增强，适合先看效果或批量处理。
- **精细**使用 NAFNet-GoPro 去模糊、RealBasicVSR 对齐前后帧、Real-ESRGAN x4plus 补充上身纹理。RTMO 定位眼睛和手腕。眼部可靠时用 CodeFormer 低强度修复，避开口罩。手部优先保留本帧细节，仅融合双向光流匹配的邻帧。遮挡、出画或严重拖影时无法还原真实手指，细节也可能随帧变化。
- AI 模式输入为 SDR，输出 H.264。已有直拍宽高各放大 2 倍，例如 540×720 → 1080×1440。群舞从原片裁剪，输出尺寸为常规直拍的 2 倍。逐帧保留时间戳，保留第一条音轨，AAC 直接复制。HDR 素材请关闭增强或先转成 SDR。
- 精细模式在 CUDA 上每段输出 8 帧，两侧各取最多 3 帧作为参考。默认 320 像素分块，按镜头逐条处理，显存占用仍随输入尺寸变化。AI 模式使用软件编码，`--encoder`、`--batch` 只控制常规导出。

### Windows 可选命令行

在仓库目录打开 PowerShell。路径替换为你的本地视频。

```powershell
# 已有的全身 01，保留画面、原帧率和声音
.\start-windows.cmd "D:\Videos\全身\01.mp4" --mode single --enhance detail

# 从群舞原片直接取第 1 人的全身画面
.\start-windows.cmd "D:\Videos\group.mp4" --mode full --only 1 --enhance detail

# 显存紧张时使用较小分块打开网页，输出到指定目录
.\start-windows.cmd --edit --tile 160 -o "D:\Videos\output"

# 在不下载任何文件的情况下重新测试 GPU 和模型
py -3.12 ai_setup.py --check
```

使用 Python 3.13 时将最后一条的 `-3.12` 改为 `-3.13`。Windows 默认要求可用的 CUDA 显卡。若自检失败，先运行 `nvidia-smi` 检查驱动，重开命令窗口后再运行安装。若提示 DLL 加载失败，请检查微软 Visual C++ x64 运行库。姿态估计优先使用 [ONNX Runtime CUDA](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html)，回退 CPU 时会提示。超分模型不会自动改用 CPU。

模型保存在用户主目录的 `.cache/dance-fancam` 下。网络中断可重跑安装，已通过校验的文件会复用。也可按 [模型清单](enhance/weights.py) 中的地址和文件名放入本地缓存，再运行安装验证。RTMO 的 ZIP 包需取出 `end2end.onnx` 并重命名为 `rtmo-m.onnx`。AI 环境在 `.venv/video-cut-ai`。

## Mac 使用

**使用桌面应用**　双击桌面的「群舞直拍.app」，在浏览器里点「选择视频」或将一个 MP4、MOV、M4V 视频拖入页面。默认自动导出每个人的全身和近景，完成后显示数量和保存位置，不播放视频。只需要一种画幅时，先切换「导出方式」。处理完成后可继续选片或拖入下一段，不用重启应用。首次写入桌面时，macOS 可能会请求访问权限。

**手动调整**　选片前选择「手动调整后导出」。切换全身或近景，点编号分别调整大小与水平、垂直偏移。每个镜头的调整作用于整段。可按人勾选、只选当前画幅或只选当前镜头。换片成功后会清除上一个视频未导出的调整。

**重新打开与退出**　关闭浏览器标签页后，点程序坞里的「群舞直拍」可再次进入当前页面。用程序坞菜单退出应用后，本机服务会在任务结束后关闭。下次双击应用会生成新地址。直接打开 `editor.html` 只能看到启动说明。

### 首次安装

准备 Python 3.13、带 libx264 的 FFmpeg（含 ffprobe）、curl 和 unzip。构建桌面应用还需要 Xcode 命令行工具。在仓库根目录执行以下命令。

```sh
./run --setup
./install-app
```

Apple Silicon 如需 AI 超分，用 `./run --setup --ai` 替换 `./run --setup`，然后执行 `./install-app`。默认在支持的机器上使用 MPS。完成后双击桌面的「群舞直拍.app」即可使用。修改代码后退出应用并重新运行安装脚本即可更新。应用内包含页面和处理代码，依赖和模型继续使用本机独立目录。

### Mac 可选命令行入口

```sh
# 已安装 AI 环境时增强一条个人视频
./run "/路径/01.mp4" --mode single --enhance detail

# 直接导出两套成片
./run "/路径/群舞.mp4"

# 空白选片页
./run --edit

# 预先指定视频，手动调整
./run "/路径/群舞.mp4" --edit

# 指定总人数，只导出 1 号和 3 号全身，使用 Mac 硬件编码
./run "/路径/群舞.mp4" --people 8 --only 1 3 --mode full --encoder vt

# 指定每秒 30 次分析，输出近景到所选父目录
./run "/路径/群舞.mp4" --rate 30 --mode close -o "$HOME/Movies"
```

## 边界与数据

- 默认在桌面新建 `群舞直拍-随机后缀`。同片重跑不覆盖原片或已有成片。按分析选定的清晰参考帧从左到右编号，终端显示参考时刻。每个目录含所选的 `全身/01.mp4`、`近景/01.mp4` 等文件，以及记录原片摘要、尺寸、缺失采样点和取景路径的 `镜头.json`。分享时只需发送所选 MP4。
- 依赖在 `~/.venv/dance-fancam`，模型在 `~/.cache/dance-fancam/rtmo-m.onnx`。独立缓存目录 `~/.cache/dance-fancam/analysis` 以原片 SHA-256、分析版本和采样率区分记录，仅保存检测数据。删除缓存后需重新分析，不影响已导出的视频。
- 默认每秒分析 8 帧，优先复用相同原片更高采样率的已有缓存。指定 `--rate` 按指定密度分析或复用，最高为原帧率或 60。加 `--refresh` 强制重算。只改构图不会重新推理。所有批次成功后才显示成片目录。常规导出失败会清理本次临时文件，并在页面提示具体原因。
- 默认全身 3:4、近景 9:16。裁剪框大小在同一条直拍中固定，中心平滑移动。最低输出尺寸分别为 540×720、360×640，小裁剪框会放大，无法恢复缺失细节。周围的人可能入镜。原片出画、多人频繁交叉、长时间遮挡或突然切镜时可能漏人或跟错。人数估计不对时可用 `--people`，至少要有一帧同时检测到这些人。无法手绘漏掉的人或逐段重新指定身份。
- 页面将选中的视频流式传到本机回环地址的临时服务。自动处理完成或失败后清理临时副本，手动调整时保留至换片成功或正常退出。需预留原片副本和导出空间。外网断开仍可处理。仅手动查看视频时需要浏览器支持原片编码，建议使用 H.264 MP4。

## 接口与系统能力

[analysis.py](analysis.py) 用 FFmpeg 解码并用 ONNX Runtime 执行 [OpenMMLab RTMO-m](https://github.com/Tau-J/rtmlib#model-zoo) 多人姿态估计。模型来源和 SHA-256 固定在 [run](run)。[camera.py](camera.py) 在参考帧前后分别做一对一匹配，使用躯干位置、速度、身高及站位先验，插值补齐缺口，按关键点与平滑约束规划镜头。全程不做人脸识别。

[fancam.py](fancam.py) 提供生成取景计划和导出的入口。[Launcher.swift](Launcher.swift) 随应用启动和关闭本机服务。[editor.py](editor.py) 和 [editor.html](editor.html) 处理本机选片、进度和可选的手动取景。[export.py](export.py) 通过 FFmpeg split、sendcmd 和 crop 按批共享解码。默认每批 5 路，可用 `--batch 1` 至 `--batch 10` 调整。视频采用 H.264，默认 libx264，可选 VideoToolbox。复制第一条 AAC 音轨，其他音频编码转 AAC，原片无音轨则不添加。使用滤镜时间基保留视频时间戳，避免手机视频因按标称帧率取整而产生重复时间戳。优先使用方形像素素材。极端变帧率、复杂旋转和多音轨未全面验证。

更多设计依据见[群舞视频转个人直拍调研](docs/dance-fancam-research.md)。

### 模型与许可

- [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN)、[NAFNet](https://github.com/megvii-research/NAFNet)、[CodeFormer](https://github.com/sczhou/CodeFormer) 通过 [Spandrel](https://github.com/chaiNNer-org/spandrel) 加载。[NAFNet 权重镜像](https://huggingface.co/mikestealth/nafnet-models/blob/9526c38b626f6e8ca0c02e4a282859ac84d240a2/NAFNet-GoPro-width32.pth) 使用固定版本。安装和推理时均检查增强权重的 SHA-256。
- [多帧推理实现](enhance/temporal.py) 参考 [OpenMMLab MMagic 的 RealBasicVSR](https://github.com/open-mmlab/mmagic/tree/main/configs/real_basicvsr)，改为纯 PyTorch 分段计算，附 [OpenMMLab 许可](docs/licenses/OpenMMLab.txt)。模型权重不随仓库分发。使用和再分发时请分别核对上游代码与模型条款，包括 [CodeFormer 的许可](https://github.com/sczhou/CodeFormer/blob/master/LICENSE)。
- 当前实现包含快速和精细两条流程。未集成 SeedVR2 或 RVRT。

## 验证记录

2026-12-17，Apple M1 Pro、16 GB、macOS 27.2.1、Python 3.13.3、FFmpeg 7.1.1。

- 真实 3 人原片，1280×720、30 fps、29.6 秒。禁止联网逐帧分析约 242.5 秒。用缓存重新规划并导出 6 条用时 10.1 秒。逐条完整解码通过，均为 888 帧、29.6 秒，保留 BT.2020 / HLG 标记和 AAC 音频包摘要，原文件 SHA-256 不变。抽检开场、横移、伸手、抬腿、收尾，未逐帧人工检查。最后 20–21 帧原镜头向上移，已无清晰人物，保留原时长。
- 用同一原片拼成 1 秒的 6 人及 12 人无声测试片，禁网自动计数后用 VideoToolbox 分批导出对应数量的全身视频，均为 30 帧且无音轨。仅检验批量流程，真实大队形和频繁换位待验证。
- 早期手动取景页实测切换构图、调整第 2 人近景至 90% 并单独导出，批量选中后导出数为 1、3、6。
- 桌面应用已通过签名校验和无界面的 `--check` 启停检查。通过安装包内的服务在同一会话接连导入原片 MP4 及 1 秒无声 MOV 测试片。分别导出 6 条带 AAC 的 888 帧视频和 3 条无声的 30 帧全身视频，原片摘要未改变。另在禁网环境从头分析 MOV 并导出 3 条近景。这轮未打开浏览器或触发桌面权限提示。
- 在本目录执行 `~/.venv/dance-fancam/bin/python -B -m unittest -v` 和 `node --test test_editor.mjs`。11 项 Python 测试涵盖跟踪、取景、导入限制、重复处理、旧会话失效、不等帧间隔和失败清理，5 项页面脚本测试涵盖启动、选片、拖放和失败恢复。
- 变帧率回归。1920×1080 真实 3 人视频在第 20 秒附近复现重复解码时间戳。修复后通过桌面应用内的导入服务复用缓存，输出全身和近景共 6 条。全部完整解码，每条均为 1772 帧、29.575 秒，逐帧播放时间戳、BT.709 标记及 AAC 数据摘要与原片一致。用检测结果核对首、中、末次有效采样时躯干位置均在取景框内，原片 SHA-256 未变。另用 1.07 秒 HLG 短片禁网重新分析并导出 6 条，每条 32 帧且保留 AAC 和 BT.2020 / HLG 标记。

### AI 集成验证

2026-12-17，在 M1 Pro 16 GB、macOS、Python 3.13、PyTorch 2.8.0 MPS 上完成。以下为短片功能验证，未测 Windows、CUDA、长片持续性能或 RTX 5060 Ti 的显存峰值。

- 实拍素材截取的 19 帧群舞片段在禁网状态下重新分析，导出 3 人的全身和近景共 6 条。复用检测缓存，直接从原片快速增强两个人的全身，另用 8 帧个人抬手片段执行精细增强。3 条增强输出均为 1080×1440。全部 9 条完整解码通过，逐帧时间戳、视频时长、BT.709 标记和 AAC 数据摘要一致，原片摘要未变。群舞首、中、末采样点的躯干中心均在对应取景框内。
- 在临时目录构建 Mac 应用，签名及服务自检通过。通过应用内服务导入个人片段并完成快速增强。模型离线自检覆盖快速、精细、姿态估计、上身和眼部模型。
- 在 AI 环境执行 `python -B -m unittest -v`，19 项通过。用 `node --test test_editor.mjs` 验证页面，6 项通过。合成测试用替代推理器单独验证 60 帧变帧率、旋转、无声视频、PCM 转 AAC 和失败清理。
