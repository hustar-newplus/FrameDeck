# 画格 FrameDeck · 出图任务台

![platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D4)
![python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![version](https://img.shields.io/badge/version-1.3.0-6C63FF)
![license](https://img.shields.io/badge/license-MIT-green)

**给 ComfyUI 用的「不写 JSON」批量出图台。**

把提示词一行行贴进去 → 排成一叠任务卡 → 点「开始生成」→ 进度条、预览、A/B 对比全在同一个窗口里。

单文件绿色版，纯本地：没有账号、没有遥测、不往 C 盘用户目录写东西。

![主界面 · 生成进度页](docs/screenshots/19_progress_running.png)

> 截图里的占位图案来自仓库自带的「假 ComfyUI」（`tests/mock_comfy.py`），用于离屏演示与自动化测试；实际使用时出的是你自己模型的图。更多截图见下方[界面一览](#界面一览)。

---

## 目录

- [它解决什么](#它解决什么)
- [功能特性](#功能特性)
- [界面一览](#界面一览)
- [下载与运行](#下载与运行)
- [快速上手](#快速上手)
- [配置 AI 接口（可选）](#配置-ai-接口可选)
- [使用自己的工作流](#使用自己的工作流)
- [绿色版数据目录](#绿色版数据目录)
- [常见问题](#常见问题)
- [已知限制](#已知限制)
- [从源码运行与构建](#从源码运行与构建)
- [仓库结构](#仓库结构)
- [更新日志与许可证](#更新日志与许可证)

---

## 它解决什么

ComfyUI 很强大，但「批量」和「日常出图的工作流」这两件事不太顺手：

- 想一口气试 10 条提示词、每条出 4 张，要么装一堆节点（浮动提示词列表、LoRA 组合矩阵…），要么手改队列；
- 排队之后只看得到队列里的一串数字，不知道整批出了多少、正在跑哪张、这张采样到第几步；
- 想把之前出过的图「照着重出」，得翻 PNG 元数据；截图、网图干脆没元数据；
- 换台机器 / 换版本，模型名、LoRA、采样器设置统统要重配；旧版还把配置写在 C 盘用户目录。

**画格 FrameDeck** 把这一层包成了一个小工作台：左边是「输入 → 任务卡 → 开始生成」，右边是「进度 / 结果预览」，设置里配一次 ComfyUI 和 AI 接口就行。它只通过 HTTP 调 ComfyUI 的官方接口（`/prompt`、`/history`、`/object_info`、`/queue`、`/view`、`/ws`），**不修改 ComfyUI、不安装任何自定义节点**。

## 功能特性

### 批量输入与任务卡

- **一行一条提示词**，自动变成一张张任务卡；「每行张数」可让每行再拆成多张。
- 每张卡可单独改：**提示词、张数（1–99）、种子（随机 / 固定）、负面词**。
- 负面词三选一：**继承全局负面** / **不用负面** / **自定义**；全局负面拼在最前面，卡片还能再追加「额外负面词」。
- 三种入口：粘贴文本、**拖入 / 选择图片读回元数据**、复制某张卡。
- 无元数据的图（截图、普通图片、被平台抹掉的图）**也能放进来**：保留缩略图、卡片上明确提示「没能从这张图里提取到提示词」，手写一条提示词就能用它生成。

### 工作流

- **内置零 LoRA 文生图模板**：只走标准链路 `CheckpointLoaderSimple → CLIPTextEncode ×2 / KSampler → VAEDecode → SaveImage`，不依赖任何自定义节点；模型、尺寸、步数、CFG、采样器、调度器可调。
- **自动分档**（按本机显存 / 内存，第一次连上自动选一次并记住）：

  | 档位 | 适合的机器 | 尺寸 | 步数 | CFG |
  |---|---|---|---|---|
  | 轻量档（新装默认） | 6 GB 级显存 / 8 GB 内存 | 768×768 | 20 | 6.0 |
  | 标准档 | 8–11 GB 显存 | 1024×1024 | 24 | 7.0 |
  | 高配档 | 12 GB 显存及以上 | 1024×1024 | 28 | 7.0 |

- **载入自己的工作流**：API 格式（Export (API) 的 JSON）直接可用；界面版（UI 保存的 JSON，例如 Krea2 那类 GGUF + 多 LoRA 的链路）在**连上 ComfyUI 后自动转成 API 格式**（借用本机 `/object_info` 节点定义）。支持自定义 Checkpoint / UNet、LoRA 节点（含 `LoraLoaderModelOnly`）、Reroute、Primitive 等。
- **自动探测 ComfyUI**：地址留空时依次试 `127.0.0.1` 的 `8188 / 8000 / 8189 / 8080 / 8001 / 8888 / 8190 / 3000`，还会从本机进程命令行找 `--port`。**标准版和低显存版不用区分**——它们是同一个 HTTP 服务，只是启动参数不同。
- **一键启动**（可选）：设置里填你平时用的「标准版 / 低显存版」启动脚本，主界面「启动 ComfyUI」直接拉起并等它就绪。

### 一套 AI 接口，三处共用

设置 →「AI 接口」只填一次 OpenAI 兼容的地址 / Key / 模型，就能三处共用：

- **✨ AI 写提示词**：用一句中文说想画什么，AI 写成英文 tag / 短语，一行一条，可改后填入输入框。
- **✨ AI 搭工作流**：用中文描述需求（如「竖构图写实人像，加细节 LoRA 强度 0.6，再做 1.5 倍高清修复」），AI **只从这台 ComfyUI 实际可用的** Checkpoint / LoRA / 采样器 / 调度器里挑，拼出一套只用核心节点的 API 工作流；本机没有的会被忽略并提示，越界数值自动夹回安全范围。
- **出图前翻译**（默认走免费引擎，需在设置里勾选才用 AI 接口）：
  - 中文提示词出图前翻成英文；
  - 英文提示词生成**中文对照**显示在卡片原文下面（只给你看，**不会改动提交给 ComfyUI 的英文原文**）；改了英文，旧译文自动清掉。
  - 引擎顺序：离线常用 tag 词典 →（可选）统一 AI 接口 → 免费在线引擎（MyMemory → Google → 有道）兜底；`<lora:…>`、`embedding:` 等写法原样保留；全部失败就不显示译文，照常出图。

> 不配 AI 接口也能用其余全部功能。AI 功能只在你点击对应按钮时向你配置的接口发请求，程序本身没有任何后台联网 / 遥测。

### 生成与可视化

- **进度页**：结果区右上角「显示进度」→ 整批总进度条 + 百分比、已完成 / 生成中 / 排队 / 失败张数、已用时间、预计剩余（粗估）、每张卡状态，以及**当前这张的采样步数**（`采样 2 / 8 步（25%）`，来自 ComfyUI 的 WebSocket `/ws` 实时推送）；再点「显示结果」切回预览。
- **预览**：大图自适应缩放、◀ ▶ 翻页、缩略条、**A/B 并排对比**；每出一张就追加一条「生成轨迹」（卡号 · 张序号 · 种子 · 文件名），点轨迹即切图，可打开图片 / 所在文件夹 / 输出目录。
- **失败隔离**：某张卡出错（如 OOM）只标红这一张，其余继续；可随时「停止」。

### 小细节

- **出图前提醒**：没在「设置 → 输出」选输出目录时，点开始生成会先提醒默认保存在哪（程序目录下的 `FrameDeck_Data\results`），可以「返回填写」或「继续生成」。
- **界面**：深色主题，文字框右键菜单为中文；提示词框左侧有「复制提示词」一键按钮；「显示进度」开关切换结果页 / 进度页。
- **绿色版**：所有程序数据都在 exe 旁边的 `FrameDeck_Data`，见下文。

## 界面一览

| | |
|---|---|
| ![批量输入与任务卡](docs/screenshots/02_cards.png) 批量输入 → 任务卡 | ![A/B 对比](docs/screenshots/06_ab.png) A/B 并排对比 |
| ![生成进度](docs/screenshots/19_progress_running.png) 进度页（含采样步数） | ![生成完成](docs/screenshots/16_ai_done.png) 生成完成 · 生成轨迹 |
| ![出图前翻译](docs/screenshots/18_zh_gloss.png) 英文提示词的中文对照（只显示） | ![无元数据的图](docs/screenshots/21_no_meta_import.png) 无元数据的图也能导入并提示 |
| ![AI 写词](docs/screenshots/13_ai_prompts.png) ✨ AI 写提示词 | ![AI 搭工作流](docs/screenshots/14_ai_workflow.png) ✨ AI 搭工作流 |
| ![AI 接口设置](docs/screenshots/12_settings_ai.png) 一套 AI 接口三处共用 | ![连接与启动](docs/screenshots/07_settings_conn.png) 连接与一键启动 |

## 下载与运行

在仓库的 **[Releases](../../releases/latest)** 页下载最新附件：

| 文件 | 平台 | 大小 | SHA256 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,162,033 字节（约 50.7 MB） | `120b47fb8f183c111343715d0322098016419266f64187337510fd00eae124b7` |

**发布包只有这一个 exe**，下载即用。下载后建议核对哈希（PowerShell：`Get-FileHash .\FrameDeck.exe -Algorithm SHA256`；cmd：`certutil -hashfile FrameDeck.exe SHA256`）。

### ⚠️ 关于 SmartScreen / 杀毒软件

这个 exe **没有购买商业代码签名证书**，所以 Windows 可能显示「未知发布者」或蓝色的「Windows 已保护你的电脑」。这是未签名程序的正常现象：

1. 出现 SmartScreen 时：点「**更多信息**」→「**仍要运行**」；
2. 浏览器下载后被锁：右键 exe → 属性 → 常规 → 底部勾「**解除锁定**」→ 确定；
3. 若杀毒软件报毒：先核对上面的 SHA256；一致的话属于对 PyInstaller 单文件包 / 新文件的误报，可到微软的 [WDSI 文件提交页](https://www.microsoft.com/en-us/wdsi/filesubmission) 报误报（选「软件开发者 / 误报」），一般一两天内更新病毒定义。源码与打包配置都在本仓库，可自行复现构建。

系统要求：

- Windows 10 / 11 64 位；
- 一个能连上的 **ComfyUI**（默认自动探测 `127.0.0.1:8188` 等常见端口；可在设置里填其他地址 / 端口）；
- 「AI 写词 / AI 搭工作流 / AI 接口翻译」需要自备 OpenAI 兼容接口，不配也能用其它全部功能。

## 快速上手

1. 把 `FrameDeck.exe` 放进一个**你有写入权限的文件夹**（例如 `D:\FrameDeck\`，不要放 `C:\Program Files`）。首次启动会在它旁边建 `FrameDeck_Data`。
2. 启动 ComfyUI（标准版 / 低显存版都行）。没开也没关系：也可以在「设置 → 连接与启动 → 一键启动」里填你平时用的启动脚本路径，主界面右上角「启动 ComfyUI」直接拉起。标题栏圆点变绿即已连接（会显示 ComfyUI 版本 · 显存 · 是否低显存模式）。
3. 确认工作流模板：默认是内置零 LoRA 文生图模板，首次连接会按显存 / 内存自动分档并在底部状态栏告诉你结果。到「设置 → 内置模板」选一个你本机有的 Checkpoint（其余宽高 / 步数 / CFG / 采样器 / 调度器按需改）。
4. 左边贴提示词（一行一条可加多张）→「＋ 添加到任务台」。
   - 不会写提示词：「✨ AI 写词」；
   - 想用现成工作流：模板栏「载入工作流…」，或「✨ AI 搭工作流」。
5. 点左下角「**开始生成**」。右边看结果；点右上「显示进度」看整批进度和采样步数。
6. AI 写词 / 搭工作流 / AI 翻译：到「设置 → AI 接口」填一次地址、Key、模型（见下节）。

## 配置 AI 接口（可选）

设置 →「AI 接口」→ 填「接口地址」（OpenAI 兼容的 `/v1` 地址）、「API Key」、「模型」→ 点「测试连接」。常见填法：

| 服务 | 接口地址 | 模型示例 | Key |
|---|---|---|---|
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |  DeepSeek 控制台的 API Key |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` 等 | OpenAI API Key |
| 本机 Ollama | `http://127.0.0.1:11434/v1` | `qwen3:8b`（任何已 `ollama pull` 的对话模型） | 留空 |
| LM Studio | `http://127.0.0.1:1234/v1` | 你加载的模型名 | 留空 |

- 本地模型（Ollama `qwen3:8b`，RTX 4060 8 GB 实测）：生成 4 条提示词约 **75 秒**、搭一套工作流约 **4 分钟**——能用，但慢；想要快请用云端接口（程序对本地模型的等待上限调高了：提示词 420 秒 / 工作流 700 秒；云端 300 秒）。
- 翻译是否使用 AI 接口：默认**不**（词典 + 免费在线引擎）；想用就在「出图前翻译」处勾上保险开关。
- Key 只保存在本机 `FrameDeck_Data\settings.json` 里，不会上传到任何地方（也请不要把该文件提交到 Git）。

## 使用自己的工作流

- **API 格式**：ComfyUI 里「Export (API)」导出的 JSON，或 `prompt` 嵌在别的 JSON 里的形式，直接拖进来可用。
- **界面版（UI）格式**：ComfyUI「保存(Save)」出来的工作流 JSON（带 `nodes` / `links`）。**需要先连上 ComfyUI**（程序用本机 `/object_info` 的节点定义与模型列表来转换），然后会自动转成 API 格式并识别提示词 / 负面词节点、种子、LoRA 节点（`LoraLoader`、`LoraLoaderModelOnly`）、宽高 / 步数 / CFG、保存节点。对不上本机 ComfyUI 的地方会在模板栏悬停提示里列出。
- 要求：文生图类（采样器带 `positive` / `negative` / `seed`），`SaveImage` 的输出；宽高、batch 等由程序接管（每张卡按张数逐张提交，种子自动改写）。
- 例：一套 `UnetLoaderGGUF → LoraLoaderModelOnly ×4 → KSampler(er_sde / simple, 14 步, CFG 1) → VAEDecode → SaveImage` 的 Krea2 日常链 UI 工作流，在 ComfyUI 0.43.0 上已实测可转换、可载入。

## 绿色版数据目录

所有程序数据都在 **exe 旁边的 `FrameDeck_Data`**，第一次用到时才创建；不往 C 盘用户目录写东西：

```
FrameDeck.exe
FrameDeck_Data/
├─ settings.json          设置（ComfyUI 地址、启动脚本、AI 接口、内置模板、自动分档记录…）
├─ drafts.json            任务台草稿与当前模板
├─ translate_cache.json   翻译缓存
└─ results/               没设输出目录时的默认出图位置（设了「输出目录」就存到那里）
```

- 换电脑 / 备份：把 `FrameDeck.exe` 和 `FrameDeck_Data` 一起拷走即可。
- 如果 exe 所在目录写不进去（只读盘、Program Files 等），启动会弹窗说明并让你换个位置。
- **从旧版升级**：1.3 起由 BatchDeck 改名而来；首次启动会自动把旧的 `BatchDeck_Data`（或更早的 `%APPDATA%\BatchDeck`）里的设置、草稿、缓存、results 搬进 `FrameDeck_Data` 并删掉旧目录，无需重新配置。
- **不要上传 `FrameDeck_Data`**：里面有你的路径、模型名、草稿和可能存在的 API Key。

## 常见问题

**Q：连不上 ComfyUI？**
确认 ComfyUI 正在运行；标题栏圆点灰色/红色时把鼠标放上去看提示。可在「设置 → 连接与启动」手动填地址（如 `http://127.0.0.1:8188`）后点「探测一下」。

**Q：进度页没有「采样 x / y 步」？**
步数来自 ComfyUI 的 WebSocket `/ws`。连不上 ws（或未安装 `websocket-client`）时只是不显示步数，整批进度、张数统计照常。

**Q：生成很慢 / 爆显存？**
在「设置 → 内置模板」换轻量档（768×768 · 20 步）或降张数；低显存机器请用 ComfyUI 的低显存启动脚本（「设置 → 连接与启动」可配置后一键启动）。程序本身不占显存。

**Q：导入图片提示「没能提取到提示词」？**
说明这张图里没写可读元数据（截图、网图、被平台抹掉的图）。图已经放进任务台并保留缩略图，直接在卡片上手写一条提示词即可生成。有元数据的图（ComfyUI 出的 PNG 等）会自动读回正向 / 负面 / LoRA 参数。

**Q：界面版工作流载入失败？**
先确认已连上 ComfyUI（界面版转换依赖本机 `/object_info`）；若提示缺节点，说明该工作流用了你本机 ComfyUI 没装的自定义节点；也可以改用 Export (API) 导出的 JSON。

**Q：AI 写词 / 搭工作流报超时？**
本地模型较慢，程序已为本地模型把等待上限调到 420 秒（写词）/ 700 秒（工作流）；若仍超时，可换更小的模型或使用云端接口。AI 是可选功能，失败不影响手动批量出图。

**Q：任务台里的卡能保存吗？**
会。草稿保存在 `FrameDeck_Data\drafts.json`，下次打开自动恢复。

## 已知限制

- 仅提供 Windows x64 单文件版；exe 未签名（见上文 SmartScreen 说明）。
- 「采样 x / y 步」依赖与 ComfyUI 的 WebSocket 连接。
- 界面版工作流自动转换需要先连上 ComfyUI，且只支持文生图类（采样器带 positive / negative / seed / latent_image）的结构。
- AI 功能需要自备 OpenAI 兼容接口；本机 Ollama 实测较慢（4 条提示词约 75 秒 / 搭工作流约 4 分钟）。
- 上传图片只读取元数据（不做出图风格参考 / img2img 控制）。

## 从源码运行与构建

环境：Windows，Python 3.10+（开发用 3.12.7）。

```powershell
pip install -r requirements.txt

# 直接运行（数据会放在源码目录下的 FrameDeck_Data）
python main.py

# 无界面自检（起一个进程内的假 ComfyUI，把 探测→模板→添加卡片→出图→读元数据 走一遍）
python main.py --selftest

# 单元 / 集成测试（80 个：核心 + AI 辅助 + 统一 AI 接口/翻译 等）
$env:PYTHONUTF8="1"
python -m unittest tests.test_core tests.test_ai

# 离屏 GUI 全流程冒烟（用假 ComfyUI，生成 docs/screenshots 里的界面截图）
$env:QT_QPA_PLATFORM="offscreen"; $env:QT_QPA_FONTDIR="C:/Windows/Fonts"; $env:FRAMEDECK_SMOKE_PORT="8189"
python _smoke_gui.py
#   8188 空闲时 FRAMEDECK_SMOKE_PORT 用默认 8188 即可；8189 是给本机真 ComfyUI 占着 8188 时用的。
```

打包（PyInstaller 6.22.3；`dist\FrameDeck.exe` 为单文件，`dist\FrameDeck_Data` 是运行后产生的个人数据，不要提交）：

```powershell
pip install pyinstaller
python -m PyInstaller --noconfirm --clean FrameDeck.spec
```

- 版本信息在 `version_info.txt`（exe 属性 → 详细信息）与 `framedeck/config.py` 的 `VERSION`，改版本时两处一起改。
- 图标在 `assets/`（`framedeck.ico` 打包进 exe 并作为窗口 / 任务栏图标）。
- 打包后建议把完整性级别调回中等：`icacls dist\FrameDeck.exe /setintegritylevel M`；自检：`dist\FrameDeck.exe --version`、`dist\FrameDeck.exe --selftest`。

## 仓库结构

```
FrameDeck/
├─ main.py                 入口：--version / --selftest / 正常 GUI
├─ framedeck/
│  ├─ config.py            常量、设置/草稿持久化（绿色版数据目录、旧数据搬迁）
│  ├─ comfy_client.py      ComfyUI HTTP 客户端、自动探测、/system_stats 解析
│  ├─ workflow.py          工作流解析（API / UI→API）、提示词/种子/LoRA 注入、内置模板、AI 方案校验与生成
│  ├─ tasks.py             任务卡数据模型、批量提交引擎（翻译→注入→提交→取图→保存）
│  ├─ meta.py              从 PNG / EXIF 读出提示词与参数
│  ├─ translate.py         提示词翻译（词典 + 统一 AI 接口 + 免费在线引擎兜底）与英文→中文对照
│  ├─ ai.py                统一 AI 接口（OpenAI 兼容）、AI 写词、AI 搭工作流
│  ├─ progress.py          进度事件、ComfyUI /ws 采样进度解析
│  └─ ui/                  PySide6 界面：主窗口、任务卡、设置、AI 对话框、主题、缩放预览
├─ tests/                  test_core.py / test_ai.py（80 个测试）+ mock_comfy.py（假 ComfyUI，含 /ws 进度）
├─ assets/                 应用图标（ico / 256 png）
├─ docs/
│  ├─ 使用手册.md           详细使用手册（每项功能、每个设置项的说明）
│  └─ screenshots/         界面截图（由离屏冒烟脚本生成）
├─ FrameDeck.spec          PyInstaller 打包配置
├─ version_info.txt        Windows exe 版本信息资源
├─ requirements.txt        运行依赖
├─ RELEASE_v1.3.0.md       当前版本发布说明（含 SHA256、未签名提示）
└─ _smoke_gui.py           离屏 GUI 全流程冒烟脚本
```

## 更新日志与许可证

- **v1.3.0**（2026-12-29）：改名 **画格 FrameDeck**（原名 BatchDeck）；新的应用图标与 exe 版本信息资源；窗口 / 任务栏图标；自动迁移旧数据目录。详见 [RELEASE_v1.3.0.md](RELEASE_v1.3.0.md) 与 [完整使用手册](docs/使用手册.md)。
- **v1.2.x**：绿色版数据目录；默认值与自动分档；无元数据图片导入提示；进度页；界面版工作流转换修复与 Krea2 日常链实测；统一 AI 接口；出图前中文对照。
- 更早：v1.0 批量出图工作台；v1.1 统一 AI 接口、AI 写词、AI 搭工作流。

本仓库代码以 [MIT License](LICENSE) 开源。使用中遇到问题欢迎提 Issue（请附 Windows 版本、显卡 / 显存、ComfyUI 版本、现象与截图）。
