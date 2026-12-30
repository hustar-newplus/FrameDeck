# 画格 FrameDeck · 出图任务台

> ### ⬇️ 下载
> **[点这里下载最新版 FrameDeck.exe](https://github.com/hustar-newplus/FrameDeck/releases/latest)** · 约 50.7 MB · Windows 10 / 11 64 位 · 单文件免安装　｜　GitHub 上的 Release 目前是 **v1.8.1**（见 [RELEASE_v1.8.1.md](RELEASE_v1.8.1.md)），源码与 Release 同步
>
> 全部版本与更新说明在 [Releases 页面](https://github.com/hustar-newplus/FrameDeck/releases)；本版直达：[v1.8.1](https://github.com/hustar-newplus/FrameDeck/releases/tag/v1.8.1)。旧版：[v1.7.1](https://github.com/hustar-newplus/FrameDeck/releases/tag/v1.7.1) · [v1.7.0](https://github.com/hustar-newplus/FrameDeck/releases/tag/v1.7.0) · [v1.5.1](https://github.com/hustar-newplus/FrameDeck/releases/tag/v1.5.1) · [v1.3.0](https://github.com/hustar-newplus/FrameDeck/releases/tag/v1.3.0)。下载后先核对 SHA256（见发布说明）。

一个给 ComfyUI 用的**不写 JSON 的批量出图台**：左边把提示词一行行贴进去 → 变成一张张任务卡 → 点「开始生成」→ 右边实时看结果，还能 A/B 对比、从生成图里读回提示词。

从 1.1 起内置了一个**统一的 AI 接口**（OpenAI 兼容）：不会写提示词让它写（「✨ AI 写词」），不会搭 LoRA / 高清修复工作流让它搭（「✨ AI 搭工作流」）；另外可以把卡片上的英文提示词一键翻成中文、在弹窗里对照查看（只显示，不改原文、不提交）——三个功能共用「设置 → AI 接口」里的一套地址 / Key / 模型，填一次就行。

> 翻译是**给你看**的：英文原文不动，点卡片上的「翻译成中文」后译文在**弹窗**里显示；发给 ComfyUI 的永远是你写的英文原文，不会被替换成中文（CLIP 只认英文 tag，中文发过去只会把画面弄坏）。**默认只用离线词典，不联网**；勾了保险开关才走统一 AI 接口；三个免费在线引擎默认全关，勾了才会联网。

> 单机小工具：**无账号、无遥测、不联网也能出图**。只有你亲手开启的在线翻译引擎、或你自填的 AI 接口，才会联网发送文字。前端 PySide6（Qt），打包后是单个 `FrameDeck.exe`。

![界面流程演示（截图轮播，数据来自内置模拟 ComfyUI）](docs/demo.gif)

从 1.2 起：
- **默认模板按机器自动分档**（轻量 / 标准 / 高配）：默认是 768×768 · 20 步 · CFG 6 的轻量档，6 GB 显存 / 8 GB 内存的机器也能跑；第一次连上某台机器时按它的显存 / 内存自动选一档，之后记住。
- **没元数据的图也能导入**：截图、普通图片放进去会变成「图片导入」卡，并明确提示没能提取到提示词——手写一条就能用来生成。
- **进度页**：生成时结果区右上角点「显示进度」，右边从结果预览切成整批进度页（总进度、百分比、各状态张数、当前这张的采样步数），再点「显示结果」切回去。
- **绿色版数据目录**：设置、草稿、缓存、默认出图都在程序（exe）旁边的 `FrameDeck_Data` 里，不再写 C 盘用户目录。

> **1.3 起改名**：BatchDeck → **画格 FrameDeck**。exe 名变为 `FrameDeck.exe`，数据目录变为 exe 旁边的 `FrameDeck_Data`。首次启动新 exe 时，若旁边还有旧的 `BatchDeck_Data`，会自动把里面所有东西（设置、草稿、翻译缓存、results 里的图）整个搬进 `FrameDeck_Data`，然后删掉旧目录；若 `FrameDeck_Data` 里已经有自己的设置或草稿，则以新目录为准、旧目录原样保留。更早的 `%APPDATA%\BatchDeck` 同样照旧自动搬入。原来的任务界面和用法没有任何变化。

![出图完成](docs/screenshots/04_done.png)

## 它能干什么

- **批量输入，三种入口**
  1. 多条提示词粘贴（一行一张卡，可设「每行张数」自动拆成多张）；
  2. 拖入 / 选择图片 → 从 PNG 元数据里读回提示词、负面词 → 变成「图片导入」卡（可在此基础上改词重出）；没有元数据的图（截图、普通图片、被平台抹掉信息的图）也能放进去，卡片上会明确写「没能从这张图里提取到提示词」，并保留缩略图——手写一条提示词就能用它来生成； 注意：没有元数据的图只是**缩略图占位、不参与生成**（不是图生图/参考图）；补写提示词后它按当前模板做普通文生图。
  3. 单张卡随时「复制」成新卡。
- **任务卡**：每条提示词一张卡，张数 1–99、种子随机/固定、负面词三选一（**继承全局负面** / **不用负面** / **自定义负面**）。
- **每张卡自定义尺寸（1.4 新增）**：任务卡上多了一行「尺寸」——默认「跟随模板」（用当前工作流里的宽高）；选「自定义」后可填宽 × 高（64–8192，自动向下取整到 8 的倍数），**只改这一张卡**。同一批里可以混用不同分辨率（例如 1536×640 的宽幅 + 1024×1024 的方图 + 832×1216 的竖图）。复制卡时会连尺寸一起复制，尺寸随草稿保存。原理：提交时把工作流里带 `width / height / batch_size` 的 latent 节点（如 `EmptyLatentImage`）改成这张卡的宽高（多个这样的节点会一起改）；如果模板把尺寸写在别的自定义节点里（如放大节点的缩放比例），那部分不会变，仍按模板原样。整批仍共用**同一个工作流模板**。
- **多窗口 / 副窗口（1.5 新增）**：右上角「＋ 新窗口」再开一个独立的副窗口（独立进程，`FrameDeck.exe --slot N`）——它有**自己的任务台、工作流模板、草稿和进度**，草稿 / 设置分别存在 `drafts_N.json` / `settings_N.json`（第一次打开副窗口时**只沿用主窗口的设置**——AI 接口、输出目录、启动脚本这些不用重配；**任务台和模板不继承**，副窗口是一张空台 + 默认内置模板，自己载入要跑的工作流；之后各存各的、互不覆盖）。于是可以：主窗口用 Animagine 那套跑一批，副窗口载入 Krea2 / 2K 链再排一批，**不用来回切模板等前一批出完**。两个窗口都提交给同一个 ComfyUI——它只有一个 GPU 队列，所以先点「开始生成」的那一整批先跑，另一批在后面排队（副窗口进度页会显示「排队中」）。直接再双击一次 exe 也会自动变成副窗口（主窗口还开着的话）；最多同时 8 个窗口（1 主 + 7 副）。副窗口的标题栏和标题左侧会标「副窗口 N」。
- **模型清单（1.6 新增）**：右上角「模型清单」——从这台 ComfyUI 的节点定义里检索出全部可用的 Checkpoint、UNET / GGUF、LoRA，以及 CLIP 文本编码器、CLIPLoader 支持的类型、VAE，按模型家族列成清单；**LoRA 按模型家族自动分类**（`ANIMA` 文件夹 → ANIMA、`K2` 文件夹 → Krea 2（K2）、根目录的按文件名关键词认），点左边某个家族，右边只列这一家族的 LoRA。带搜索框，可一键「复制清单」或双击复制单个 LoRA 名。只读，不下载、不加载模型。
- **全局负面**：一次写好，默认拼在所有卡的负面词前面；卡片也可以单独追加额外负面。
- **自动探测 ComfyUI**：填了地址就探这个地址；留空就依次试 `127.0.0.1` 的 `8188 / 8000 / 8189 / 8080 / 8001 / 8888 / 8190 / 3000`，再不行从本机进程命令行里找 `--port`。**低显存版和标准版不用区分**——它们是同一个 HTTP 服务，只是启动参数不同；连上后标题栏会显示 `ComfyUI 版本 · 显存 · 低显存模式`。
- **一键启动（可选）**：在设置里填你平时用的「标准版」「低显存版」启动脚本，右上角「启动 ComfyUI」直接选一个拉起，之后自动等它就绪。
- **内置零 LoRA 模板**：没有现成工作流也能用——只用 `CheckpointLoaderSimple + CLIPTextEncode ×2 + KSampler + VAEDecode + SaveImage` 这条标准链路；模型可换、宽高/步数/CFG/采样器/调度器可调。模板内置三档省显存套餐（轻量 768×768 · 20 步 · CFG 6 ／ 标准 1024×1024 · 24 步 · CFG 7 ／ 高配 1024×1024 · 28 步 · CFG 7），默认轻量档；第一次连上某台机器时按它的显存 / 内存自动选一档（见下面「默认值与自动分档」）。
- **载入自己的工作流**：API 格式 JSON（「导出(API)」）和界面格式 JSON（Save 出来的）都认；需要是文生图类（采样器带 positive / negative / seed），自动识别提示词节点、种子目标、LoRA 节点、宽高/步数/CFG、保存节点。对不上当前 ComfyUI 时会在模板栏标红提示并拒绝开始。
- **统一 AI 接口（填一次，三处共用）**：设置 → AI 接口填一组 OpenAI 兼容的地址 / Key / 模型（DeepSeek、OpenAI 官方，或本机 Ollama / LM Studio 免 Key），AI 写词、AI 搭工作流都用它；翻译在勾了「保险开关」时才用它（不勾就只用词典 + 免费在线引擎，不花额度）。没配也完全能用：翻译退到词典 + 免费在线引擎，写词 / 搭工作流按钮会引导你去配置。
- **✨ AI 写词**：输入框上方点「✨ AI 写词」→ 用一句中文说想画什么（可加补充要求、选条数 1–12）→ AI 写成英文 tag / 短语，一行一条 → 看一眼、随手改 → 「填入输入框」→ 照常「＋ 添加到任务台」批量出图。
- **✨ AI 搭工作流（1.7：支持 UNET / GGUF）**：模板栏点「✨ AI 搭工作流…」→ 用中文描述需求（如"竖构图写实人像，加细节 LoRA 强度 0.6，再做 1.5 倍高清修复"或"用 Krea2 的 GGUF 搭一套雨夜少女"）→ AI 只从**这台 ComfyUI 实际可用的** Checkpoint、UNET / GGUF、文本编码器（CLIPLoader）、CLIPLoader type、VAE、LoRA、采样器、调度器里挑，拼成 API 工作流：Checkpoint 链 `CheckpointLoaderSimple →（LoraLoader 链）→ CLIPTextEncode ×2 / KSampler → … → VAEDecode → SaveImage`；UNET / GGUF 链 `UnetLoaderGGUF / UNETLoader →（LoraLoaderModelOnly 链）→ KSampler`，`CLIPLoader(clip_name, type) → CLIPTextEncode ×2`、`VAELoader(vae_name) → VAEDecode`；两条都可选 `LatentUpscaleBy + 第二次 KSampler` 高清修复。本机没有的模型 / LoRA 会被忽略并提示，越界数值自动夹回安全范围；确认「应用为工作流模板」后直接开生成。
- **「翻译成中文」按钮 → 译文弹窗**：每张卡提示词左边有「翻译成中文」按钮。点了才翻（不会自动翻、也不会改你的英文原文），译好的中文显示在弹窗的只读框里，可一键复制；默认只用离线词典（约 230 个常用 tag），词典覆盖不到的片段弹窗会如实说明“没有可显示的中文译文”并告诉你怎么开更强的引擎，绝不会把大段英文冒充成译文。若开了在线引擎或 AI 保险开关，译文质量更好。
- **批量导入任务卡（v1.8.0 新增）**：任务台标题行有「导入表格 / JSON…」按钮，可一次导入很多卡：
  - **CSV / TSV**：一行一张卡，列为 `提示词, 负面, 张数, seed, 宽, 高`（中英文表头都认、顺序随意；没表头就按这个顺序；支持带引号的逗号和换行；Tab 分隔自动识别为 TSV）。
  - **JSON / JSONL**：对象数组或 `{"cards":[...]}`，或每行一个对象；键同名（`prompt / negative / count / seed / width / height`，也认 positive、提示词 等别名）。
  - **投递文件夹**：把 `.json` / `.jsonl` 丢进 `FrameDeck_Data\inbox\`，程序约 1.6 秒内自动读成卡片（刚写入不到 1.2 秒的文件会等写完再读）；处理完的移到 `inbox\done`，有坏行的移到 `inbox\failed`。
  - 字段规则：张数 1–99、seed 非负整数（留空=随机）、宽高必须一起填或都留空（64–8192，向下取整到 8 的倍数）；坏行跳过并汇总提示，不影响其余行。不含 LoRA 列。
- **可视化**：大图预览（缩放保持比例）、◀ ▶ 逐张翻看、缩略条、**A/B 并排对比**（各带下拉任选两张）。
- **生成轨迹**：每出一张就追加一条（卡号 · 张序号 · 种子 · 文件名），点轨迹即切预览，可打开图片 / 所在文件夹 / 输出目录。
- **失败隔离**：某张卡出错（例如 CUDA OOM）只标红这一张，其余继续；可以随时「停止」。
- **进度页（显示进度）**：结果区右上角有个「显示进度」开关（没在生成时也能点开看）。点开后右边从「④ 生成结果 · 可视化」切换成「④ 生成进度」：整批总进度条 + 百分比、已完成 / 生成中 / 排队 / 失败张数、已用时间、每张卡的状态与提示词，以及当前这张卡采样到第几步（如 `采样 2 / 8 步（25%）`，来自 ComfyUI 的 WebSocket `/ws` 实时推送）。此时不再显示结果界面；再点一次（按钮变「显示结果」）切回结果预览，之后出的图照常进结果页。
- **草稿自动保存**：任务卡、全局负面、当前模板自动存到程序目录下的 `FrameDeck_Data`（跟着 exe 走，绿色版），下次打开还在。

## 快速开始

### 方式一：直接用打包好的 exe

双击 `dist\FrameDeck.exe`。用起来后会在 exe 旁边出现一个 `FrameDeck_Data` 文件夹——设置、草稿、翻译缓存、默认出图都在里面，整个文件夹和 exe 一起拷走就是一个完整的绿色版。

### 方式二：源码运行

```bash
cd comfyui
pip install -r requirements.txt     # PySide6-Essentials / requests / Pillow
python main.py
```

### 自己打包 exe

```bash
cd comfyui
pip install pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name FrameDeck --paths . main.py
icacls dist\FrameDeck.exe /setintegritylevel M     # 工作目录带低完整性标签时必须做，否则 onefile 解包报 "Could not create temporary directory!"
```

## 使用步骤

1. **启动 ComfyUI**（标准版或低显存版都行，先开着；没开的话可以在 FrameDeck 设置里配好启动脚本，点右上角「启动 ComfyUI」）。
2. 打开 FrameDeck，标题栏的圆点变绿 = 已连上；模板栏会自动出现「模板 · 内置零 LoRA 文生图」。想用自己工作流就点「载入工作流…」。
3. 左上下方粘贴提示词（一行一条），选「每行张数」，点 **＋ 添加到任务台**；或者切到「图片导入」把图拖进去。不会写提示词就点「✨ AI 写词」，用中文说一句让它写。
   想要 LoRA / 高清修复又不想手搭工作流，点模板栏「✨ AI 搭工作流…」，看一眼方案再「应用为工作流模板」。
4. 写好 **全局负面**；单张卡按需要改「张数 / 种子 / 负面」。
   卡片右上角的「复制」是**复制整张卡**（提示词、负面、张数、种子一起）；文本框左边的小按钮「复制提示词」只复制这张卡的正向提示词全文，点一下变「已复制 ✓」，1.2 秒后恢复。文本框里的右键菜单（撤销 / 重做 / 剪切 / 复制 / 粘贴 / 删除 / 全选）已中文化。
5. 点右下 **开始生成（N 张）**：卡片依次变 `翻译中…（若出图前已经翻好则直接进下一步）→ 排队中 → 生成中 x/y → 已完成 / 失败`。
6. 在右边看大图、翻页、开 **A/B 对比**；在「生成轨迹」里点任意一条跳回那张图。
5. 点右下 **开始生成（N 张）**：卡片依次变 `翻译中…（若之前已点过「翻译成中文」则直接进下一步；没点过也会在提交前自动补翻一次）→ 排队中 → 生成中 x/y → 已完成 / 失败`。

8. （可选）要同时排另一条工作流：点右上角 **＋ 新窗口** → 在副窗口里「载入工作流…」选另一条链、加卡片、点开始（副窗口打开时是空任务台，设置沿用主窗口）。两批按点击顺序在 ComfyUI 里排队，各自在自己的窗口看进度和结果；关掉副窗口不影响主窗口。

### 设置（右上角「设置」）

| 页签 | 内容 |
|---|---|
| 连接与启动 | ComfyUI 地址（留空=自动）、「探测一下」、标准版/低显存版启动脚本 |
| AI 接口 | **一套配置三处共用**：服务商预设（DeepSeek / OpenAI / 本机 Ollama / 自定义）、接口地址、API Key（DPAPI 加密保存，「清除 Key」按钮）、模型、温度、「测试连接」；下面是「提示词中文对照（英文 → 中文，只给你看）」的开关、**保险开关**「允许用上面的 AI 接口来翻译（会消耗 API 额度）」和三个免费在线引擎（MyMemory / Google / 有道，**默认全部关闭**）。写词、搭工作流总是读这一页；翻译只在保险开关勾上时才用 AI 接口 |
| 内置模板 | Checkpoint、宽×高、步数、CFG、采样器、调度器（连上后自动填入本机可用列表）；默认是轻量档（768×768 · 20 步 · CFG 6），第一次连上某台机器时会按它的显存 / 内存自动换成合适的一档 |
| 输出 | 出图保存目录。填了就直接存进该文件夹；留空 = 程序目录下的 `FrameDeck_Data\results`（跟着 exe 走，不写 C 盘；和 ComfyUI 自己的 `output` 目录不是同一个地方） |

### 输出目录与开生成前的提醒

- **填了自己的输出目录**（设置 → 输出 → 浏览… → 保存）：图片直接存进这个文件夹，文件名形如 `01_01_<原文件名>.png`（卡号_张号_文件名）。
- **留空没填**：图片默认存到程序目录下的 `FrameDeck_Data\results`（exe 旁边；源码运行时是 `comfyui\FrameDeck_Data\results`）。它和 ComfyUI 自己的 `output` 目录**不是同一个位置**——ComfyUI 出的图留在它那边，FrameDeck 会把图下载一份到自己的目录。
- 所以每次在「输出目录」留空的情况下点 **开始生成**，会先弹一个提醒：


  - **返回填写**：打开「设置 → 输出」让你选目录；选好并保存后会自动接着开始生成，没填就取消这次开始。
  - **继续生成**：这次就按默认位置（程序目录下的 `FrameDeck_Data\results`）生成，之后可点右下角「打开输出目录」找到图片。

## 数据目录（绿色版，不写 C 盘）

所有由程序自己产生的文件，都放在**程序所在目录**下的 `FrameDeck_Data` 里，第一次用到时才创建：

```
<FrameDeck.exe 所在目录>/
└─ FrameDeck_Data/
   ├─ settings.json          主窗口的设置（AI 接口地址 / Key、启动脚本、输出目录、自动分档记录……）
   ├─ drafts.json            主窗口的草稿（任务卡、全局负面、当前模板）
   ├─ settings_2.json …      副窗口 N 自己的设置（N = 2..8；第一次开副窗口时从 settings.json 复制一份，之后各写各的）
   ├─ drafts_2.json …        副窗口 N 自己的草稿（第一次打开时没有这个文件 → 空任务台 + 默认模板；保存过才会生成）
   ├─ slot_1.lock … slot_8.lock   窗口槽位锁：窗口开着时占着，关掉 / 崩溃后自动释放
   ├─ translate_cache.json   翻译缓存
   └─ results/               没填输出目录时的默认出图位置
```

- 打包成 exe：就在 `FrameDeck.exe` 旁边。源码运行：就在 `comfyui/` 目录下。整个文件夹跟 exe 一起挪走，设置和草稿都还在（绿色版）。
- 旧版本（1.1 及以前）把数据放在 `%APPDATA%\BatchDeck`。1.2 第一次启动时会把它里面的 `settings.json` / `drafts.json` / `translate_cache.json`（以及 `results` 里若还有图）搬到程序目录下，搬完删掉旧目录——不用重配。
- **1.3 改名（BatchDeck → FrameDeck）**：exe 旁边旧名字的 `BatchDeck_Data` 会在第一次启动时自动整个搬成 `FrameDeck_Data`（含 `results` 里已有的图），旧的删掉；如果 `FrameDeck_Data` 里已经有设置或草稿，则不搬、不覆盖，旧目录原样保留。环境变量也改了名：`FRAMEDECK_DATA_DIR`（旧名 `BATCHDECK_DATA_DIR` 仍然认）。
- 如果 exe 被放到没有写入权限的位置（例如 `C:\Program Files`），启动时会弹窗说明哪个路径写不进去，并提示把 exe 换到桌面或自己的目录；不会偷偷改回写 C 盘用户目录。
- 唯一仍会出现在系统临时目录的是 PyInstaller 单文件 exe 的运行时解包目录（`%TEMP%\_MEI…`，程序退出后自动清理），那是打包器的机制。

## 默认值与自动分档

内置模板从 1.2 起不再固定写死一组尺寸 / 步数，而是三档省显存套餐：

| 档位 | 适合的机器 | 尺寸 | 步数 | CFG | 采样器 / 调度器 |
|---|---|---|---|---|---|
| 轻量档（默认） | 6 GB 级显存 / 8 GB 内存也能跑 | 768×768 | 20 | 6.0 | dpmpp_2m / karras |
| 标准档 | 8–11 GB 显存，且内存大于 8.5 GB | 1024×1024 | 24 | 7.0 | dpmpp_2m / karras |
| 高配档 | 12 GB 显存及以上 | 1024×1024 | 28 | 7.0 | dpmpp_2m / karras |

- 全新安装的默认值：内置模板用**轻量档**，Checkpoint 留空（不再是某个特定模型，连上后从本机列表里选）。
- **自动分档**：第一次连上某台机器时，读它 `/system_stats` 里的显存（`vram_total`）和内存（`ram_total`，老版本 ComfyUI 可能不报）：
  - 读不到显存（没有 CUDA / 没有设备信息）→ 轻量档；
  - 显存不到 7.5 GB → 轻量档；内存只有 8 GB 左右（≤ 8.5 GB）→ 不管显存多大都走轻量档；
  - 显存 8–11 GB → 标准档；12 GB 及以上 → 高配档。
- 自动分档只改**内置模板**的宽 / 高 / 步数 / CFG（采样器、调度器、你选的 Checkpoint 都不动），**不会碰你载入的自定义工作流或 AI 搭的方案**。每台机器只自动分一次（指纹 = 显卡名 + 显存 + 内存，记在设置里），之后你手动改过的参数不会被再次覆盖；换了显卡 / 内存会重新分一次。
- 分档发生时有提示：底部状态栏会说一句「已按本机自动分档：… → 标准档（1024×1024 · 24 步 · CFG 7）（可在 设置 → 内置模板 里改）」，内置模板的名字后面也会带上档位（如「模板 · 内置零 LoRA 文生图 · 标准档」）。想自己定就直接改「设置 → 内置模板」。
- 分档只是让默认参数适合机器，并不会改变一张 1024×1024 SDXL 图的显存上限；显存吃紧的机器如果仍觉得慢，手动把内置模板的尺寸调回 768×768 或 832×832 最稳。

## 自动探测是怎么做的

- FrameDeck 只通过 HTTP 和 ComfyUI 说话，**不关心它是哪个版本、哪个整合包、标准还是低显存**——探测就是 `GET /system_stats` 看有没有合法 JSON（带 `comfyui_version` / `system`）。
- 顺序：`设置里的地址` → 若为空则试 `8188 / 8000 / 8189 / 8080 / 8001 / 8888 / 8190 / 3000`（各 0.3s 超时）→ 仍没有则读本机进程命令行里的 `--port`（最多每 4 轮一次）。
- 连上后再拉 `/object_info` 填充模型/LoRA/采样器/调度器候选；`/system_stats` 的 `argv` 用来显示「低显存模式 / 标准模式」和显存档位。
- 如果 ComfyUI 监听在别的端口：要么在设置里填地址，要么用进程扫描兜底（脚本启动它时会带上 `--port`）。

## 工作流要求（载入自己的 JSON）

- 首选 **API 格式**（ComfyUI 界面：⚙ → 导出(API)）；界面格式（`Save` 保存的、`user\default\workflows\*.json` 那种带 `nodes`/`links` 的）**连上 ComfyUI 后会自动用它的 `/object_info` 节点定义转成 API**。1.2.1 修了一个 bug：之前载入时漏传了节点定义，界面版工作流不管连没连上都报「需要先连上 ComfyUI 拿到节点定义才能自动转换」。没连上时现在会明说「等标题栏圆点变绿后再载入一次」。
- 已实测：`UnetLoaderGGUF`（GGUF 模型）+ `CLIPLoader`（qwen3vl / krea2 类型）+ 多个 `LoraLoaderModelOnly` + `KSampler` → `VAEDecode` → `SaveImage` 这种 Krea2 链路能正确转换，4 个 LoRA 与强度都会被列出；这种链路没有 CheckpointLoader，摘要里「模型」一栏显示 `—` 属正常。
- 需要是**文生图类**：采样器节点（`KSampler` / `SamplerCustom` 等）要有 `positive`、`negative` 和 `seed`/`noise_seed`，且正面/负面都能顺着连线找到带 `text` 的编码节点（支持 `text_g`/`text_l`）。
- **AI 搭工作流的两条链路（1.7 新增 UNET / GGUF 分支）**：
  - 候选来源：`extract_choices()` 现在从 `/object_info` 收集 `checkpoints`（已剔除 depth_anything / gmflow 这类 .pth 辅助权重）、`unets`（UnetLoader / UnetLoaderGGUF 等，记录各自的加载器类与输入名）、`clip_models`（CLIPLoader 的 clip_name）、`clip_types`（CLIPLoader 的 type）、`vaes`（VAELoader 的 vae_name，已过滤 taesd 别名）、`loras`、`samplers`、`schedulers`，与「模型清单」同一套识别规则。
  - Checkpoint 链：和以前一样 `CheckpointLoaderSimple → LoraLoader 链 → CLIPTextEncode ×2 / KSampler → … → VAEDecode(vae 用 Checkpoint 自带) → SaveImage`。
  - UNET / GGUF 链：`UnetLoaderGGUF`（或 `UNETLoader` 等，按模型实际所在加载器）`→ LoraLoaderModelOnly 链（只有 strength_model）→ KSampler`；`CLIPLoader(clip_name, type) → CLIPTextEncode ×2`；`VAELoader(vae_name) → VAEDecode`。高清修复的 `LatentUpscaleBy + 第二次 KSampler` 同样适用。
  - AI 方案 JSON 多了 `kind`（"checkpoint" | "unet"）、`unet`、`clip_name`、`clip_type`、`vae_name`；不带 `kind` 的旧方案照常可用（谁的名字在清单里就按谁算）。AI 给的 `clip_type` 不在本机列表里 / 为空时，会按模型名与文本编码器名就近猜：krea / k2 → `krea2`；Anima（Qwen 文本编码器）→ `anima`（若本机有该 type）否则 `qwen_image`；moss → `moss_image`；minimax → `minimax` … 猜不到才用列表第一个。本机只有 UNET 时，写了 checkpoint 的方案会自动改走 UNET；本机没有 UNET 时 `kind: unet` 会退回 Checkpoint 链（有 Checkpoint 的话）。
  - 只支持「单文本编码器（CLIPLoader） + 单 VAE」的 UNET 链（如 Krea2、Anima）；需要 DualCLIPLoader / TripleCLIPLoader 的 Flux、SD3 等模型不在 AI 搭建范围（手动载入工作流不受影响）；`CLIPLoaderGGUF` 等其它编码器加载器也不会被列入候选。
  - 顺手修了：`extract_choices` 的 `checkpoints` 不再把 `checkpoints` 目录下的 `.pth/.pt/.bin` 辅助权重当成生图模型列给 AI。
- 会自动填写：正面、负面、种子（**每个节点的 seed / noise_seed 都会同步**，固定种子时第 k 张 = 种子+k）；保存节点（`SaveImage*` / `PreviewImage` 等）的 `filename_prefix` 改成 `FrameDeck/<run>/<卡号>-<张号>`；`batch_size` 强制为 1（一张一张出，才能逐张显示进度）。
- 现有 LoRA 节点（`lora_name` + 强度）会被记录，预览里能看到；当前版本的批量矩阵只做「提示词 × 张数」，LoRA 矩阵没做。
- 不支持自动填词的工作流（如纯图生图）：载入时会明确报错，不会乱写。


## 翻译说明（英文 → 中文译文弹窗，只给你看）

- 时机：**手动**。卡片提示词左边点「**翻译成中文**」→ 后台线程翻译 → 弹窗显示：上面只读框是英文原文（不会被改动），下面只读框是中文译文，可点「复制译文」。程序不会在你打字时自动翻译。
- 方向：把**英文提示词翻成中文**给你核对。**译文不会被提交**；提交给 ComfyUI（以及写进 PNG 元数据）的永远是你写的原文，负面提示词同理。纯中文提示词点翻译会提示“不需要翻译”。
- 翻译结果回来时如果你的原文已经改过，这次结果作废并提示重新点；同一张卡在翻译中重复点只会提示稍等。
- `<lora:xxx:1>`、`<…>`、`embedding:xxx`、`hypernet:` 以及 `[: … :]` 权重写法等原样保留；只翻译含拉丁字母的普通片段，且只接受确实含中文的译文。
- 默认引擎：离线词典（约 230 个常用 tag，整段都在词典里才有译文，不联网、不花钱）。**离线词典覆盖面很小**——长句子或冷门 tag 大概率没有译文，这时弹窗会显示“这段提示词没有能显示的中文译文”和开启方法，不会把英文原文当译文。
- 想要更完整的译文：到「设置 → AI 接口 → 翻译」勾选「保险开关：允许用上面的 AI 接口来翻译」（走你配置的 DeepSeek / OpenAI / 本机 Ollama 等，低温、只输出译文），或亲手勾选免费在线引擎（MyMemory → Google 有道，联网把未命中的英文片段发给对应第三方）。三者都关时不会联网。
- 长句子也能翻：单个英文片段超过 180 字符会按词边界切块逐块翻译（全部成功才采用）；不再有以前“超过 80 字符直接跳过”的限制。
- 失败处理：在线引擎偶发一次异常只算这一段没译出，不会把引擎拉黑；连续 2 次失败才冷却 90 秒并尝试下一个引擎。整体超过 45 秒会停下并如实显示「未能翻译 N 段」，常见原因是免费引擎限流 / 当日额度用尽或译文不合格，可改用「设置 → AI 接口」的 AI 接口再点一次。
- 自动化兜底：点「开始生成」时，如果某张卡你还没点过翻译，`tasks` 仍会在提交前自动补翻一次并存进 `prompt_zh`（状态短暂显示“翻译中…”）；已经手动点过的卡不再翻。
- 写词是让模型写英文 tag，本来就是英文，中文译文只是把英文再译回中文给你检查。

## 统一 AI 接口说明

- 位置：设置 → **AI 接口**。预设四种：DeepSeek 官方（`https://api.deepseek.com/v1`）、OpenAI（`https://api.openai.com/v1`）、本机 Ollama（`http://127.0.0.1:11434/v1`，免 Key，如 `qwen3:8b`）、自定义 / 其他 OpenAI 兼容中转（硅基流动、OneAPI 等填自己的地址和模型名即可）。
- 地址只填到域名 / 端口的（`https://api.deepseek.com`、`http://127.0.0.1:11434`）会自动补 `/v1`；自己填了路径的原样使用；末尾多粘了 `/chat/completions` 也会自动去掉。远程地址必须有 Key，本机地址可以留空。
- 「测试连接」会真发一次很短的 chat 请求；401 = Key 不对或没权限，402 = 余额不足，404 = 地址一般应以 `/v1` 结尾、模型名也要对，429 = 限流或额度用完。
- 三个功能都走非流式 `/chat/completions`（`stream:false`）；思考型模型（如 qwen3）输出里的 `<think>…</think>` 会自动剥掉。
- 写词：一次最多 12 条，模型爱加的编号、引号、"Here are…"、纯中文解释行会自动清掉并去重。
- 搭工作流：提示词里会带上本机可用的 Checkpoint / LoRA / 采样器 / 调度器清单；AI 返回的 JSON 不合法会自动带着错误重问一次；规整时对本机没有的模型 / LoRA 直接丢弃并标注，宽高对齐到 8 的倍数，步数 / CFG / 强度 / 放大倍数 / 重绘幅度都夹到安全范围，LoRA 最多叠 4 个。AI 方案就是一套普通模板（`模板 · AI 搭建 · <标题>`），之后照常生成、A/B、读元数据；想回内置模板点「恢复内置」。
- 从 1.0 升级：旧版存在「翻译 → 自定义引擎」里的 OpenAI 兼容地址 / Key / 模型会自动搬进新的 AI 接口，不用重填。
- 1.1 修订：翻译方向改为英文 → 中文且只用于显示；翻译是否调用 AI 接口由「保险开关」控制（默认关）。
- 1.2.1 修订：修复界面版（UI）工作流导入总是报「需要先连上 ComfyUI」的问题；修复消息框标准按钮（确定 / 取消 等）文字不显示的问题（翻译器对没有译文的内容返回了空串，Qt 当成「译成了空」——现在返回无译文，并顺带把 Qt 标准按钮译成中文）。
- 1.2.2 修订：本机模型（Ollama 等）会先“思考”再写，原来写死的 75 / 90 秒超时会把「AI 写提示词」「AI 搭工作流」误判成超时（qwen3:8b 实测：写 4 条提示词约 76 秒，搭一套带 LoRA + 高清修复的 10 节点工作流约 3.8 分钟）。现在本机地址（127.0.0.1 / localhost 等）写词最多等 420 秒、搭工作流最多等 700 秒；云端模型当时仍保持 75 / 90 秒（1.2.3 起也改为 300 秒）。
- 1.2.3 修订：云端（非本机地址）的「AI 写提示词」「AI 搭工作流」超时从 75 / 90 秒统一放宽到 **300 秒**——一次生成很多条提示词或高峰期排队时更不容易被误判超时。本机地址仍是写词 420 秒、搭工作流 700 秒；短请求（测试连接等）不变。
- **API Key 的保护（1.7.1 起）**：Key 用 **Windows DPAPI 加密**后保存在本机 `FrameDeck_Data\settings.json`（`"dpapi:v1:…"`），密文绑定当前 Windows 用户，拷到别的电脑 / 别的账户解不开；老版本留下的明文 Key 读入时能用，并会在下一次保存时自动加密写回；解不开的密文当空 Key 处理，绝不把密文当明文发出去。
- Key 只会放进 `Authorization: Bearer …` 请求头，发给你在上面填的那个接口地址；**远程地址强制 `https://`**（明文 `http://` 的远程地址直接拒绝发送），**不跟随任何重定向**（3xx 直接报错）；错误信息里若出现 Key 会替换成 `***`；Key 不写日志、不写草稿、不进翻译缓存、不进模型清单。设置页有「清除 Key」按钮：分享 `FrameDeck_Data` 之前点它再保存即可。
- 写词 / 搭方案时，你输入的文字会发往你填的 AI 接口；翻译只在勾了保险开关时才发往 AI 接口（否则只在离线词典 / 你勾选的在线引擎里处理；本机 Ollama 则不出本机）。

## 模型清单（检索可用模型与 LoRA）

点主界面右上角「**模型清单**」：FrameDeck 现场向 ComfyUI 要一次 `/object_info`（节点定义），从各加载器节点的下拉选项里把「这台机器上实际可用」的东西整理成清单给你看。只读，不下载、不加载、不改任何模型文件。

- **检索哪些节点**：`ckpt_name`（Checkpoint 类，如 CheckpointLoaderSimple）→ **Checkpoint**；`unet_name / model_name`（UnetLoader、UnetLoaderGGUF 等）→ **UNET / GGUF**；`lora_name`（LoraLoader、LoraLoaderModelOnly 等）→ **LoRA**；`clip_name*`（CLIPLoader 等）→ 文本编码器；`vae_name`（VAELoader）→ VAE；`CLIPLoader` 的 `type` 下拉 → CLIPLoader 可用类型。
- **辅助权重单独放**：`checkpoints` 目录里的 `.pth / .pt / .bin`（例如 depth_anything、gmflow）不是生图 Checkpoint，归到「其他权重（非生图 Checkpoint）」，不算进模型数。VAE 里的 `taesd / taef1 / taesdxl / pixel_space` 这类内置别名会被过滤，只列真正的 VAE 文件（过滤后为空才保留原样）。
- **LoRA 怎么分类**：
  1. 先看名字里的**子文件夹**：`ANIMA\xxx.safetensors` → **ANIMA**；`K2\xxx.safetensors` → **Krea 2（K2）**；其它子文件夹（如 `Styles\`）→ 单独成族，标签就是文件夹名；
  2. 根目录没有文件夹的，按**文件名关键词**认：`illust / illustrious` → Illustrious / NoobAI，`flux` → FLUX，`krea / k2` → Krea 2，`qwen` → Qwen-Image，`pony` → Pony，以及 sdxl / sd15 / sd3 / wan / hunyuan 等（完整表见 `framedeck/catalog.py` 的 `_FAMILIES`）；
  3. 都认不出的归「其他 / 未分类 LoRA」。
  - 注意 **ANIMA 与 Animagine XL 是两族**：ANIMA 的 UNET（如 `anima-base-v1.0.safetensors`）和 `ANIMA` 文件夹的 LoRA 归 ANIMA；`animagine-xl-4.0.safetensors` 归 Animagine XL。名字里只有 `anime` 的不会被认成 ANIMA。
- **模型怎么分族**：按模型名里的品牌词归族——animagine / anima / illustrious / noobai / krea / k2 / flux / qwen / wan / hunyuan / sd15 / sdxl / sd3 / moss / minimax / hidream / chroma / lumina / kolors / z-image / seedream / ernie …（`_FAMILIES`）。**不在表里的新模型也不会被丢掉**：按名字第一个词自动成族（如 `somebrand-x.safetensors` → Somebrand；`moss-*` → MOSS；`minimax-*` → MiniMax）。若某个未登记子文件夹的名字正好等于这个自动族（如 `MOSS\style.safetensors`），会并进同一族。
- **界面**：左边是按家族分组的树（每个家族后面写着「模型 n · LoRA m」，展开能看到这一族的模型和 `[Checkpoint]` / `[UNET / GGUF]` / `[其他权重]` 标记）；右边是 LoRA 列表——**点左边哪个家族，右边就只显示那一类的 LoRA**，选「全部类别」则全部显示。顶部搜索框按名字片段筛选（同时筛家族名、模型名、LoRA 名；只影响清单显示，不改设置）。底部显示总数；「复制清单」把当前视图（受类别 / 搜索筛选影响）复制成纯文本，双击某个 LoRA 只复制它的名字。
- **没连上 ComfyUI**：会提示先连上（清单来自节点定义；也可以在弹窗里等它现场重连一次）。

## 隐私与安全

一句话：**无账号、无遥测、不联网也能出图；联网只发生在你亲手开启的地方，API Key 加密保存、只发给你填的接口。**

| 项目 | 行为 |
|---|---|
| 遥测 / 统计 / 自动更新检查 | 没有。程序不内嵌任何分析 SDK，不向作者或任何第三方上报使用数据 |
| 出图（连 ComfyUI） | 只连你填的 / 本机探测到的 ComfyUI 地址；提示词、模型、工作流都只在你的电脑和 ComfyUI 之间 |
| 翻译（译文弹窗） | 卡片上点「翻译成中文」→ 弹窗看译文；**不发请求、不改原文**。**默认只用离线词典**（约 230 个常用 tag，不联网），覆盖不到就如实提示没有译文；三个免费在线引擎（MyMemory / Google / 有道）**默认全关**，勾选时界面会写明未命中词典的英文片段会发给对应第三方；勾了保险开关才用你配置的统一 AI 接口。 |
| AI 写词 / AI 搭工作流 | 只在你点按钮时，把你输入的文字（以及本机模型 / LoRA 列表的名字）发给你自己配置的 AI 接口；本机 Ollama 则不出本机 |
| API Key 存在哪 | 用 **Windows DPAPI** 加密后存在 `FrameDeck_Data\settings.json`（`"dpapi:v1:…"`）。密文绑定当前 Windows 用户与机器：拷到别的电脑 / 别的账户解不开（解不开时当空 Key，不会当明文发） |
| 旧版明文 Key | 仍能读入，并在下一次保存设置时**自动加密写回**；设置页有「清除 Key」按钮，分享 `FrameDeck_Data` 之前点它并保存即可 |
| Key 会发给谁 | 只放进 `Authorization: Bearer …` 请求头，发给设置里那个接口地址。**远程地址强制 `https://`**（远程 `http://` 直接拒绝发送）；**不跟随重定向**（3xx 直接报错）；错误信息中如出现 Key 会自动替换为 `***` |
| Key 会写进别处吗 | 不会写进日志、草稿（`drafts*.json`）、翻译缓存、模型清单、截图或任何遥测；`drafts` / 缓存里只有提示词文本、译文和模板 |
| 分享数据目录前 | 建议：设置里「清除 Key」并保存；`FrameDeck_Data` 里还可能有你的提示词草稿、生成图（`results`）和翻译缓存，是否一起分享由你决定 |

不在本程序控制范围内的：你的系统代理 / 安全软件、浏览器、ComfyUI 自身及其自定义节点的联网行为、以及你在第三方 AI 服务处的数据政策。

## 适合谁、不适合什么（能做什么 / 不能做什么）

**适合**

- 有一台能跑 ComfyUI 的电脑，想用「一行一条提示词 → 任务卡 → 一次出几十张」的批量方式，但不想天天抄工作流 JSON、改 batch / seed 的人。
- 用 Animagine / Illustrious / ANIMA / Krea 2（GGUF）这类文生图 / LoRA 链路，需要「整批进度、逐张预览、A/B 对比、从图里读回提示词」的人。
- 想用中文写想法、让 AI 帮你写 tag 或搭一套文生图工作流（可接 DeepSeek、OpenAI 或本机 Ollama）、又希望**默认不联网**的人。

**不适合 / 暂时做不到**

- 同一批里每张卡单独选 LoRA / 要做 LoRA 矩阵或参数扫描的——同一批仍是**整批共用一个模板**，每张卡只能单独改提示词、负面、张数、种子、宽高。**不同 LoRA 组合 / 画风分批判**可以用「＋新窗口」：每个窗口载入自己的模板（带自己的 LoRA 链）各排一批，在 ComfyUI 里排队跑。真正的矩阵 / 扫描请直接用 ComfyUI 批量节点、SwarmUI 或脚本。
- Flux / SD3 等要 DualCLIPLoader 双编码器的链路、图生图批量、ControlNet / IPAdapter / 视频模型：AI 搭工作流不会自动搭这些（手动载入你们自己写好的 API 工作流可以出图，但批量替换只覆盖提示词 / 种子 / 宽高）。
- 完全不想碰 ComfyUI、双击就要出图的：那更适合直接用 Fooocus / Forge / 在线站点；FrameDeck 是「给 ComfyUI 加一层批量台」，不是替代品。
- 手机 / 云端使用：只有 Windows x64 桌面版。

**和 ComfyUI 原生比**：原生什么都能做，但每次批量要手动改节点或写 JSON；FrameDeck 只做「批量文生图」这一条线，把它做成中文任务卡 + 进度 + 预览 + 存档草稿。
**和 SwarmUI / A1111 比**：它们功能更全、社区更大；FrameDeck 的不同点只在「中文、轻量、绿色单文件、统一 AI 接口、默认离线」，适合小规模自用。

## 目录结构

```
comfyui/
├─ main.py                 入口（--version / --selftest）
├─ requirements.txt
├─ README.md
├─ framedeck/
│  ├─ config.py            设置/草稿/路径、密钥加密存取
│  ├─ secrets.py           API Key 的 Windows DPAPI 加密、错误信息脱敏
│  ├─ ai.py                统一 AI 接口：chat、写提示词、搭工作流方案
│  ├─ comfy_client.py      ComfyUI HTTP 客户端、自动探测
│  ├─ workflow.py          工作流解析（UI/API）、内置模板、校验
│  ├─ workflow.py 里的方案拼装：normalize_plan / build_plan_workflow / plan_text
│  ├─ translate.py         词典 + 统一 AI 接口 / 免费在线翻译
│  ├─ catalog.py           模型清单：按 object_info 收集模型 / LoRA / CLIP / VAE 并按家族分类
│  ├─ meta.py              从 PNG 读提示词（ComfyUI/NovelAI/A1111）
│  ├─ tasks.py             卡片数据 + 批量引擎（翻译→提交→轮询→保存）
│  ├─ progress.py          ComfyUI /ws 进度监听与事件解析（连不上就退化成没有步数，不影响出图）
│  └─ ui/
│     ├─ theme.py          配色与 QSS
│     ├─ widgets.py        图片缩放、缩略图、拖放区
│     ├─ card_widget.py    任务卡
│     ├─ dialogs.py        设置对话框（连接 / AI 接口 / 内置模板 / 输出）、文本查看
│     ├─ ai_dialogs.py     「AI 写词」「AI 搭工作流」对话框
│     ├─ catalog_dialog.py 「模型清单」对话框
│     └─ main_window.py    主窗口
├─ tests/
│  ├─ mock_comfy.py        假 ComfyUI（stdlib http.server，可单独跑）
│  ├─ test_core.py         55 个单元/集成测试（客户端 / 探测 / 工作流 / 翻译 / 引擎 / 自动分档 / 进度事件 / 绿色目录 / 多窗口槽位）
│  ├─ test_ai.py           48 个：统一 AI 接口 / 写词 / 搭工作流 / 翻译只供查看 / 端到端（内置假 OpenAI + 假 ComfyUI）
│  ├─ test_catalog.py      20 个：模型清单（收集 / 家族归类 / ANIMA 与 Animagine 分族 / 辅助权重与 VAE 过滤 / 搜索与筛选 / 文本清单）
│  └─ test_privacy.py      11 个：隐私默认值 / DPAPI 加密存取 / 旧明文迁移 / 草稿不含 Key / https 守卫 / 不跟随重定向 / 脱敏
├─ .github/                Actions（windows-latest 跑测试）、Issue 模板
├─ _smoke_gui.py           离屏 GUI 冒烟（截图到 docs/screenshots）
├─ FrameDeck_Data/         运行时自动生成的数据目录（settings / drafts / results）
└─ docs/screenshots/       界面截图
```

## 测试

```bash
cd comfyui
python -m unittest tests.test_core          # 62 个测试：客户端/探测/工作流/翻译（长句切块、引擎容错）/引擎/自动分档/进度事件/绿色目录/多窗口/隐私默认值/批量导入（CSV、TSV、JSON、JSONL、inbox）（假 ComfyUI，不联网）
python -m unittest tests.test_ai            # 48 个测试：统一 AI 接口/写词/搭工作流/译文只供查看/端到端（假 OpenAI，不联网、不花钱）
python -m unittest tests.test_catalog       # 20 个测试：模型清单（只用构造的 object_info，不连 ComfyUI、不读磁盘）
python -m unittest tests.test_privacy       # 11 个测试：DPAPI 加密存取 / 旧明文迁移 / 草稿不含 Key / https 守卫 / 不跟随重定向 / 脱敏
# 合计 141 个测试，全部不联网、不花钱
python main.py --selftest                   # 无界面自检（带 GUI 主流程，离屏）
python _smoke_gui.py                         # 离屏走完整界面流程并截图（需要能听 8188 端口；被真 ComfyUI 占着就 FRAMEDECK_SMOKE_PORT=8189，并带 QT_QPA_FONTDIR=C:/Windows/Fonts 才有中文字体）
python tests/mock_comfy.py 8188              # 想手动体验：先起假 ComfyUI，再开 FrameDeck
```

> 想不接真 ComfyUI 体验界面：先 `python tests/mock_comfy.py 8188`，再启动 FrameDeck，它会自动连上；假服务器会出写着 `mock xxxxx` 的占位图，提示词里带「失败测试」的卡会模拟一次 CUDA OOM 失败。

## 版本说明与发布节奏

- 已发 GitHub Release / tag 的版本：**v1.3.0、v1.5.1、v1.7.0、v1.7.1、v1.8.1**。当前最新 Release 是 **v1.8.1**（2026-12-30 发布，含 v1.8.0 的手动翻译/批量导入、v1.7.2 的出图前对照思路整理与 v1.8.1 的在线翻译漏段修复）。
- **v1.7.2、v1.8.0** 是 v1.8.1 之前的两次本地迭代，没有单独发 Release 或 tag；v1.7.2 的「停笔自动显示中文对照」在 v1.8.0 已改为「翻译成中文」按钮 + 译文弹窗，其发布说明仅作历史记录保留。
- **v1.4.0、v1.5.0、v1.6.0** 是两三天快速迭代里的中间版本，只有仓库里的发布说明（`RELEASE_v1.4.0.md` / `RELEASE_v1.5.0.md` / `RELEASE_v1.6.0.md`），**没有单独发 Release 或 tag**；它们的内容分别包含在后来的 v1.4.0（当前版已有）与 v1.5.1 / v1.7.x 里。
- 之后会放慢节奏、攒够一批改动再发版；版本号与 `RELEASE_v*.md`、Release 页、`--version` 输出保持一致。

## 后续方向（记下、还没做）

- 每张卡单独选择 LoRA / 画风预设、LoRA 矩阵与参数扫描（目前只能用多窗口按不同模板分批判）。
- 英文版 README 与程序内中英文切换：暂不做——目标用户是中文使用者，双语维护会让文档和界面文案容易不同步；如确有需要再评估。
- 通过 HTTP API 提交任务（目前只支持投递文件夹，程序内不开监听端口，减少暴露面）。


## 反馈、参与和复现

- 遇到问题请到 [Issues](https://github.com/hustar-newplus/FrameDeck/issues) 反馈；点「新建 Issue」时会看到一个表单，请尽量填上 **Windows 版本、显卡 / 显存、ComfyUI 版本、是否低显存启动、复现步骤与截图**（见 `.github/ISSUE_TEMPLATE/`）。
- **任何人都可以复现测试**：`.github/workflows/tests.yml` 会在 GitHub Actions 的 `windows-latest` 上安装依赖、跑全部 141 个单元 / 集成测试（全部使用内置假 ComfyUI / 假 AI 接口，不联网、不花钱）以及 `python main.py --selftest`。你也可以在本地 `Actions` 标签页看到每次提交的结果。
- 只有作者自测过（这台 8 GB 显存笔记本 + ComfyUI 0.43.0 + Ollama qwen3:8b）；**欢迎在不同显卡 / ComfyUI 版本上试跑并报告结果**——独立复现和踩坑记录是对这个项目最有帮助的东西。

## 已知限制 / 说明

- 自动化测试用的是**内置的 MockComfy + 假 OpenAI 接口**；也在本机真实 ComfyUI 0.43.0 上实测过载入 Krea2 界面版工作流，并用本机 Ollama（qwen3:8b）实测过 AI 写词与 AI 搭工作流。若你的整合包节点名不同，载入时会提示不匹配。AI 写词 / 搭方案的实际质量取决于你填的模型。
- AI 搭出来的工作流只用 ComfyUI 核心节点 + `UnetLoaderGGUF`（GGUF 模型加载器，属常见自定义节点）；支持两条文生图链路：Checkpoint 链（CheckpointLoaderSimple / LoraLoader / …）与单编码器 UNET 链（UnetLoaderGGUF / UNETLoader → LoraLoaderModelOnly → KSampler，CLIPLoader → CLIPTextEncode ×2，VAELoader → VAEDecode），都可带 LatentUpscaleBy + 第二次 KSampler 高清修复。需要 DualCLIPLoader / TripleCLIPLoader 等其它结构的模型（Flux、SD3 等）、ControlNet、IPAdapter 等玩法不在 AI 搭建范围（手动载入工作流不受影响）。AI 选 CLIP type / 文本编码器 / VAE 靠提示词里的配套规则，选错了可以在生成的方案里看到并重新生成或手动改。
- 翻译的免费在线引擎默认全部关闭（保护隐私）；想要中文译文：先在卡片上点「翻译成中文」，只有离线词典覆盖不到时弹窗才会建议你去「设置 → AI 接口」亲手勾选在线引擎或保险开关。
- 批量矩阵只做「提示词 × 张数」；AI 方案里的 LoRA 与高清修复是模板级设置（所有卡共用），每张卡单独换 LoRA 的矩阵、图生图参数批量未做（留作后续）。1.4 起每张卡可以单独覆盖输出宽高（见上），但整批仍只能共用同一个工作流模板；同一批里跑两套不同结构的链路不支持。
- 多窗口是「多个独立进程排队」而不是 GPU 并行：ComfyUI 单队列，先点开始的那一整批先跑完，再轮到下一批；窗口之间不共享任务卡 / 模板（各存各的草稿）。关掉窗口再打开，副窗口的草稿会恢复；副窗口第一次打开时只沿用当时主窗口的 `settings.json`（AI 接口、输出目录、启动脚本等），**不复制** `drafts.json`：任务台和模板从空的开始。
- 「显示进度」里的采样步数（`采样 x / y 步`）依赖 ComfyUI 的 WebSocket（`/ws`）推送和 `websocket-client` 包；连不上 ws、没装这个包、或你的 ComfyUI 版本不推 progress 时，进度页照样显示总进度、张数统计、阶段与每张卡的状态，只是没有 x/y 步数——不影响出图。
- 从 1.2 起程序不往 C 盘用户目录（`%APPDATA%`）写数据；但若旧版本已经建过 `%APPDATA%\BatchDeck`，第一次启动时会把它搬进程序目录并删除（见「数据目录」）。 1.3 改名后，程序目录里旧的 `BatchDeck_Data` 同样会自动搬成 `FrameDeck_Data`。
- API Key 加密依赖 Windows DPAPI：只在 Windows 上生效；源码在非 Windows 上运行时 `secrets.protect` 退回明文保存（仅用于开发，不建议）。DPAPI 保护的是「静态保存」：同一 Windows 用户下运行的程序（含本程序自己的 ai.py）在需要发请求时可以解密 Key——这是正常工作的前提。
- 面向 Windows（打包 exe）；源码在 macOS/Linux 上理论上可跑但未验证。
