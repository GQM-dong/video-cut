# 群舞视频转个人直拍调研

一条固定机位、一镜到底的全景，通常 5–10 人，偶尔更多。舞者站位基本固定，少有遮挡。希望每个人都能拿到自己从头到尾的直拍，可以选择保全身或拉近。平台不限，优先画面效果和处理速度。

**推荐先做稳定取景，再按需要跟拍。** 例如 8 人同框，先在全景上确认 8 个编号。每人独立计算取景范围，允许取景框重叠。能用固定框拍完整支舞的人，镜头就不动。最后得到 8 条等长、同起点、带原声的视频。首版允许邻近舞者入镜，原片里被遮住或拍出画面的部分无法靠裁剪恢复。

想先看成片效果，可以用 [舞咔咔的 App Store 页面](https://apps.apple.com/us/app/%E8%88%9E%E5%92%94%E5%92%94-ai%E8%88%9E%E8%B9%88%E7%9B%B4%E6%8B%8D-%E8%87%AA%E5%8A%A8%E8%B7%9F%E6%8B%8D%E5%89%AA%E8%BE%91/id6836674461)作为对照。开发者列出了全员批量 9:16 直拍、全身与半身选择、点选纠错。它是带内购的成品，未找到对应开源实现，人数上限、实际速度和画质待实测。

## 现有开源项目能做到哪一步

截至 2026-12-17，核对了下列项目的说明、源码和许可证，未运行这些应用。能借用的思路包括全员分析、取景规划和局部纠错。下表仅列代码许可，具体模型权重需另查。尚未确认有可直接运行、针对这种素材一键出全员视频的开源成品。

| 项目及代码许可 | 已实现的流程 | 使用限制 |
| --- | --- | --- |
| [wheevu/focus-lock-rs](https://github.com/wheevu/focus-lock-rs) · [MIT](https://github.com/wheevu/focus-lock-rs/blob/d0d915b9d27253964780b77a90b7969c52a3bf85/LICENSE) | [Mac 桌面端与命令行](https://github.com/wheevu/focus-lock-rs/blob/d0d915b9d27253964780b77a90b7969c52a3bf85/GUIDE.md)分开分析与渲染，支持保存取景计划和排队导出。 | [一条命令](https://github.com/wheevu/focus-lock-rs/blob/d0d915b9d27253964780b77a90b7969c52a3bf85/cli/src/main.rs#L117-L152)指定一张目标照片和一个输出。能排队处理多个任务，仍需改造才能让同场所有人共用一次分析。 |
| [一键直拍](https://github.com/successfullly888/onetake-fancam) · [MIT](https://github.com/successfullly888/onetake-fancam/blob/4e579ce1e6864010d5f08f3c2f9dbbe7439d2af8/LICENSE) | 中文本地网页，选代表帧、点选人物、[检查疑似跟错的时刻](https://github.com/successfullly888/onetake-fancam/blob/4e579ce1e6864010d5f08f3c2f9dbbe7439d2af8/server.py#L1157-L1186)、预览后导出。 | [单人原型](https://github.com/successfullly888/onetake-fancam/blob/4e579ce1e6864010d5f08f3c2f9dbbe7439d2af8/README.md)，适合参考选人和纠错流程。 |
| [Bimde/fancam-generator](https://github.com/Bimde/fancam-generator) · [MIT](https://github.com/Bimde/fancam-generator/blob/b401e8f9ed3492c795f3b48edbe60dc03af02f88/LICENSE) | 从[同一次跟踪结果](https://github.com/Bimde/fancam-generator/blob/b401e8f9ed3492c795f3b48edbe60dc03af02f88/trackingconverter/tracking_converter.go#L49-L101)按人物编号分组，给每个编号建一个 OpenShot 项目并[批量导出](https://github.com/Bimde/fancam-generator/blob/b401e8f9ed3492c795f3b48edbe60dc03af02f88/trackingconverter/openshot_service.go#L42-L73)。 | 各片按[轨迹首尾截取](https://github.com/Bimde/fancam-generator/blob/b401e8f9ed3492c795f3b48edbe60dc03af02f88/trackingconverter/openshot_service.go#L171-L182)，长度可能不同。所用 [AWS People Pathing](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_GetPersonTracking.html) 已于 2025-10-31 停用，原流程无法直接运行。 |
| [ChinmoyBD/fancam](https://github.com/ChinmoyBD/fancam) · [MIT](https://github.com/ChinmoyBD/fancam/blob/05d1fecba29be48e2d995f73af017a2c43f9a446/LICENSE) | iOS 端[一次分析得到多条人物轨迹](https://github.com/ChinmoyBD/fancam/blob/05d1fecba29be48e2d995f73af017a2c43f9a446/Sources/FanCamCore/VideoAnalyzer.swift#L197-L264)，用户[选一人生成镜头路径并导出](https://github.com/ChinmoyBD/fancam/blob/05d1fecba29be48e2d995f73af017a2c43f9a446/App/FanCam/EditorModel.swift#L201-L251)。 | 作者在[双人 30 秒交叉遮挡测试](https://github.com/ChinmoyBD/fancam/blob/05d1fecba29be48e2d995f73af017a2c43f9a446/README.md#L125-L140)中，表现最好的配置仍有 8 次[身份切换](https://github.com/ChinmoyBD/fancam/blob/05d1fecba29be48e2d995f73af017a2c43f9a446/Sources/fancam-eval/main.swift#L179-L193)。该数字仅描述这个测试片段。 |
| [cassie19-jpg/zhipai](https://github.com/cassie19-jpg/zhipai) · [MIT](https://github.com/cassie19-jpg/zhipai/blob/22aa28869fd3758d19f1bab9fc79c37d2491cdca/LICENSE) | iPhone 浏览器点选一人，[跳到可疑时刻重新点选](https://github.com/cassie19-jpg/zhipai/blob/22aa28869fd3758d19f1bab9fc79c37d2491cdca/js/app.js#L332-L361)，[导出一条竖屏视频](https://github.com/cassie19-jpg/zhipai/blob/22aa28869fd3758d19f1bab9fc79c37d2491cdca/js/app.js#L479-L507)。 | 作者[建议素材在 1 分钟内](https://github.com/cassie19-jpg/zhipai/blob/22aa28869fd3758d19f1bab9fc79c37d2491cdca/README.md#L23-L30)，只针对 iPhone Safari 测试过，[相似服装交叉、长时间遮挡仍可能跟错](https://github.com/cassie19-jpg/zhipai/blob/22aa28869fd3758d19f1bab9fc79c37d2491cdca/README.md#L54-L60)。 |
| [uiyoung/fancam-maker](https://github.com/uiyoung/fancam-maker) · [AGPL-3.0](https://github.com/uiyoung/fancam-maker/blob/0d2caf58412ac1f524fc815b5f87ebf00a9d77d7/LICENSE) | Mac 上[单目标跟拍导出](https://github.com/uiyoung/fancam-maker/blob/0d2caf58412ac1f524fc815b5f87ebf00a9d77d7/fancam.py#L821-L856)，改正跟错的位置后，[按段复用已有跟踪结果](https://github.com/uiyoung/fancam-maker/blob/0d2caf58412ac1f524fc815b5f87ebf00a9d77d7/fancam.py#L390-L448)。 | [作者在 M1、16 GB 上的估算](https://github.com/uiyoung/fancam-maker/blob/0d2caf58412ac1f524fc815b5f87ebf00a9d77d7/README.md#L145-L149)为默认 SAM 2 配置处理 3 分钟、30 fps 的视频约需 18 分钟，仅针对一人。 |

## 怎么做第一版

1. **选人。** 读原片尺寸、旋转信息、时间戳和音轨。全片稀疏取样，挑人多、轮廓分开的一帧标号。默认全选，允许删去镜中倒影、旁观者，补画漏掉的人，必要时框一下舞区。编号只在确认时按前后排、左右顺序分配一次。
2. **找出每个人活动的范围。** 极简模式下，在一帧上框人，再检查几处幅度最大的动作，就能直接裁切。自动模式可从 [RTMO](https://arxiv.org/abs/2312.07526) 的[单次多人姿态估计](https://github.com/Tau-J/rtmlib)开始试。第一遍试每秒 5–8 帧，在整幅舞区同时找人。用肩、髋中心和站位匹配同一人，约束每次观察只能分给一个人。手腕、脚踝和人体框用于判断出框风险。远景小人先提高分析分辨率，避免过早缩小。
3. **让镜头尽量不动。** 按人统计可靠动作的左右、上下边界，加头脚余量，先试一个固定框。个别大动作优先检查前后约半秒，按原帧率补测。两侧手臂同时伸展时，左右移动解决不了宽度不足，应提前缓慢拉远，或选更宽的画幅。持续侧移才平移，回到安全范围就保持。蹲起、挥手时不追着头顶、手腕变焦。可参考 [Google AutoFlip 的固定、平移和跟随三类镜头](https://research.google/blog/autoflip-an-open-source-framework-for-intelligent-video-reframing/)。
4. **处理例外。** 多人靠近、匹配不唯一或突然漏检时，只在相关时间段提高分析帧率，必要时用 [OC-SORT](https://github.com/noahcao/OC_SORT) 补连续轨迹。短时丢人先稳住镜头，无法分清时保留原编号并标出时间，点一次正确的人再重算相邻片段。跳到邻居身上比短暂拍宽更难接受。[DanceTrack 的关联实验](https://dancetrack.github.io/)显示，外观近似且频繁换位时，身份关联尤其困难。
5. **预览与导出。** 全景叠框和个人小窗共用播放进度，按人选择模式，直接跳到风险点。原片只读，按素材指纹、模型版本和参数缓存带时间戳的人体框与关键点。另存纠错记录、每人取景路径。改比例只重排镜头，改单人只重出该人。每批解码一次原片，用 [FFmpeg split 和 crop](https://ffmpeg.org/ffmpeg-filters.html#split_002c-asplit) 输出多路，固定大小的框可逐帧移动。需要连续变焦时按时间戳用 GPU 采样到固定输出尺寸。保留原始时间轴，[音频兼容时直接复制](https://ffmpeg.org/ffmpeg.html#Streamcopy)，无音轨则输出静音视频。

| 预设 | 建议起点 | 怎么选 |
| --- | --- | --- |
| 全身 | 3:4，典型站立高度约占画高 70%–75%，留出手脚余量 | 看舞步、踢腿、伸手时优先。也能选 9:16，动作宽时让人物小一些。 |
| 近景 | 9:16，锁定头肩和躯干，按人调近 | 想突出表情或上身动作时用，允许手脚出框。预览若明显发糊，提示降低放大倍数。 |

这里的帧率、留白和画幅都是试用起点。试拍时看**人实际有多少像素**。举例，人物占原片高度的三分之一，构图目标占成片高度的四分之三。只按身高推算，9:16 取景如下，还未计入伸臂时拉远的影响。

| 横屏原片 | 原片里的人高 | 取景框原生像素 | 放到 1080 × 1920 的线性放大倍数 |
| --- | ---: | ---: | ---: |
| 1920 × 1080 | 360 px | 270 × 480 | 4 倍 |
| 3840 × 2160 | 720 px | 540 × 960 | 2 倍 |

同一构图下，把文件导出为 1080p 无法增加真实细节。能控制拍摄时优先让舞区占满画面、保住最边上两人的动作，再选高分辨率。

## 两项小实验

### 全身直拍为什么值得提供 3:4

使用 [DanceTrack 验证集](https://huggingface.co/datasets/noahcao/dancetrack/tree/main) 的人物框和画面尺寸，[原作者 Sun 等，标注许可 CC BY 4.0](https://github.com/DanceTrack/DanceTrack)。仅做几何统计。25 段验证集中，筛出同一帧有 5–10 个有效人物框的部分，涉及 20 段、15,494 帧、114,117 个人物框。它们含复杂走位，不能代表用户素材的实际出错率。

按视频和人物编号分组，取全段框高的第 90 百分位数作为参考身高。每人取景高度固定为参考身高除以 0.75，最大为原片高度。允许每帧自由调整中心，不加额外留白，只要标注框宽或高超过取景框就计一次。

| 画幅 | 即使移动中心也放不下的人物框 | 占比 |
| --- | ---: | ---: |
| 9:16 | 8,859 | 7.76% |
| 3:4 | 960 | 0.84% |
| 4:5 | 393 | 0.34% |

实际固定镜头还会受站位、裁剪中心和安全边距影响。标注框不能逐一验证手指和脚尖。这组数字只比较相同人物尺度下的构图余量。

### 十条视频如何分批

2026-12-17 在 M1 Pro、16 GB、macOS 27.2.1、FFmpeg 7.1.1 上，用 10 秒 3840 × 2160、30 fps 的 H.264 合成测试图和 AAC 音轨，生成 10 条位置随时间变化的 720 × 1280 视频。每批一个 FFmpeg 进程，批内共用解码，各路独立用 H.264 VideoToolbox 硬件编码，目标码率 4 Mbps，复制音频。先预热一次，各方案跑三轮。

| 每批路数 | 读原片次数 | 三轮耗时（秒） | 中位数（秒） |
| ---: | ---: | --- | ---: |
| 1 | 10 | 17.228 / 18.142 / 17.657 | 17.66 |
| 2 | 5 | 13.132 / 12.797 / 12.060 | 12.80 |
| 5 | 2 | 9.788 / 10.999 / 9.690 | 9.79 |
| 10 | 1 | 10.240 / 9.684 / 9.435 | 9.68 |

每轮核对 10 个输出，视频均为 300 帧，音视频各 10 秒。5 路一批比单路依次导出耗时少约 45%，和 10 路一批相近。这里包含进程启动、读取、解码、平移裁切、编码和写盘，未计入人物识别、跟踪、缩放、人工校正或长片散热。建议先试每批 5 路，再根据实际机器和输出规格调整。5 路与 10 路的微小差异不足以判定哪个更快。

## 真实样片验收建议

选一段 30–60 秒、有伸臂、下蹲、侧移且能看见边缘人物的原片。先用固定框，检查两侧和后排，记录需要移动镜头的具体时刻。只有固定框经常过宽或漏动作，才增加自动跟随。再用完整一首歌验证。

- **人物与画面**　每个选中者一条，无重漏、无串人。全身版逐段检查原片可见的手脚，近景版检查头脸。静止段画面不漂，蹲起时镜头不突变。
- **交付与成本**　用原片开头、中段、结尾的节拍核对同步。分别记录分析耗时、人工修正次数及分钟数、每批导出耗时。改一个人的构图时验证能否复用轨迹且其余文件不变。

实际功能和验证结果见[项目说明](../README.md)。
