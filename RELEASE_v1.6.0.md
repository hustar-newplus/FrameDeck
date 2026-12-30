# 画格 FrameDeck v1.6.0 · 发布说明

> ComfyUI 批量出图工作台 · Windows 64 位 · 单文件绿色版
> 发布日期：2026-12-30

## 下载文件

| 文件 | 平台 | 大小 | 说明 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,194,773 字节（约 50.7 MB） | 发布包**只有这一个文件**，下载即用 |

- **SHA256**：`75a861ddf32939f9696725fca08e2b6c7166c8e15534b18bfc1b88e0d89b6094`
- 绿色版：第一次运行会在 `FrameDeck.exe` 旁边自动建 `FrameDeck_Data` 文件夹（设置、草稿、缓存、默认输出）。不写 C 盘用户目录；拷走时把 `FrameDeck.exe` 和 `FrameDeck_Data` 一起带走即可。
- 校验：`Get-FileHash .\FrameDeck.exe -Algorithm SHA256`（或 `certutil -hashfile FrameDeck.exe SHA256`）；未数字签名，SmartScreen 提示「未知发布者」时点「更多信息 → 仍要运行」。细节同 1.3.0 说明。

## 本版内容（v1.6.0）

**模型清单（新）：检索这台 ComfyUI 上可用的模型与 LoRA，并列出清单；LoRA 按模型分类**

- 右上角新增「**模型清单**」按钮：现场向 ComfyUI 要一次节点定义（`/object_info`），把加载器下拉里实际可用的东西整理成清单：
  - **Checkpoint**（`ckpt_name`）、**UNET / GGUF**（`unet_name` / `model_name`，如 UnetLoaderGGUF、UnetLoader）——统一算作模型，各带类型标记；
  - **LoRA**（`lora_name`，LoraLoader 与 LoraLoaderModelOnly 都收）；
  - **文本编码器（CLIP）**、**CLIPLoader 可用类型**、**VAE**（过滤 taesd 等内置别名）；
  - `checkpoints` 目录里混着的 depth_anything / gmflow 之类 `.pth` 辅助权重单独放到「其他权重（非生图 Checkpoint）」，不算进模型数。
- **LoRA 按模型家族分类**（重点）：
  - 先看子文件夹：`ANIMA\xxx.safetensors` → **ANIMA**；`K2\xxx.safetensors` → **Krea 2（K2）**；其它未登记的子文件夹（如 `Styles\`）自己成一族；
  - 根目录的文件按文件名关键词认：illust / illustrious → Illustrious / NoobAI，flux → FLUX，krea → Krea 2，qwen → Qwen-Image，pony → Pony，以及 sdxl / sd15 / sd3 / wan / hunyuan 等；
  - 都认不出的归「其他 / 未分类 LoRA」。
  - **ANIMA 和 Animagine XL 分成两族**（它们不是同一个模型）：`anima-base-v1.0.safetensors`（UNET）与 `ANIMA` 文件夹里的 23 个 LoRA 属于 **ANIMA**；`animagine-xl-4.0.safetensors`（SDXL Checkpoint）属于 **Animagine XL**（它没有登记到对应 LoRA）。只带 `anime` 字样的文件名不会被误认成 ANIMA。
- **模型家族**：从模型名里的品牌词认族（animagine / anima / illustrious / noobai / krea / k2 / flux / qwen / wan / hunyuan / sd15 / sdxl / sd3 / moss / minimax / hidream / chroma / lumina / kolors / z-image …）。**不在表里的新模型也会被包揽**：按名字第一个词自动成族（如 `moss-*` → MOSS，`minimax-*` → MiniMax，`somebrand-*` → Somebrand）；未登记子文件夹名与自动族同名时（如 `MOSS\style.safetensors`）会并入同一族。
- **界面**：左侧家族树（每个家族标「模型 n · LoRA m」，展开有每个模型和 `[Checkpoint]` / `[UNET / GGUF]` / `[其他权重]` 标签）；**点左边哪个家族，右边就只列那一类的 LoRA**（例如选 ANIMA 只出现 ANIMA 的 23 个 LoRA，选 Krea 2 只出现 K2 的 28 个）；「全部类别」显示全部。顶部搜索框按名字片段筛（同时筛家族名 / 模型名 / LoRA 名；只影响清单视图）。底部总数；「复制清单」复制当前筛选后的纯文本清单，双击某个 LoRA 只复制它的名字。
- 只读：不下载、不加载、不改动任何模型文件；未连上 ComfyUI 时会提示先连接（并现场重试一次）。
- **说明**：本次**没有改**「AI 搭工作流」的选择范围——它仍然只会在 Checkpoint 里挑（所以像 Krea2 GGUF 这类 UNET+CLIP+VAE 链，AI 暂时还是搭不出来，手动载入工作流不受影响）。后续版本再处理。

**其它**

- 测试从 88 个增加到 **108 个**（新增 `tests/test_catalog.py` 20 个）。
- 其余功能同 1.5.1：多窗口/副窗口（只沿用设置、空任务台）、每张卡自定义尺寸、Krea2 界面版工作流自动转 API、无元数据图片导入提示、进度页、自动分档、统一 AI 接口、绿色数据目录、图标与版本信息。

## 验证

- 108 个单元 / 集成测试通过（`tests.test_core` 52、`tests.test_ai` 36、`tests.test_catalog` 20）。
- 离屏 GUI 冒烟 SMOKE_OK；「模型清单」对话框用真实 `object_info`（ComfyUI 0.43.0，带用户本机模型）离屏渲染截图验证。
- 在本机真实 ComfyUI 上跑出的清单：模型 14 个（Checkpoint 2：animagine-xl-4.0、waiNSFWIllustrious_v140；UNET/GGUF 2：anima-base-v1.0、Krea-2-Turbo-Q3_K_M.gguf；其他权重 10）、LoRA 56 个 → 分为 Animagine XL 0 个、ANIMA 23 个、Illustrious / NoobAI 2 个、Krea 2（K2）28 个、其他 / 未分类 LoRA 3 个；CLIP 2 个、VAE 1 个（qwen_image_vae.safetensors）。
- 说明：以上为离线/离屏验证，未在真实桌面窗口里实际点过「模型清单」按钮（代码路径：取已缓存的 object_info，没有就现场探测一次，再打开对话框）。

## 系统要求

- Windows 10 / 11 64 位；一个能连上的 ComfyUI（默认自动探测 `127.0.0.1:8188` 等常见端口；可在设置里填地址或标准版 / 低显存版启动脚本）。
- 「AI 写提示词 / AI 搭工作流 / AI 接口翻译」需要自备 OpenAI 兼容接口；不配也能用其它全部功能。

## 已知限制

- 未签名：首次运行可能被 SmartScreen 拦一次（见上）。
- 模型 / LoRA 列表来自 ComfyUI 节点的下拉选项，所以只反映「ComfyUI 认为可用」的东西；不会去扫磁盘，也不会显示没有对应加载器节点的文件。模型家族靠名字与文件夹关键词判断，个别命名特别的 LoRA 会落到「其他 / 未分类 LoRA」。
- AI 搭工作流目前仍只走 Checkpoint 链（见上）。
- 其余同 1.5.1：本机 Ollama qwen3:8b 上生成 4 条提示词约 75 秒、搭工作流约 4 分钟（超时上限本机 420 / 700 秒，云端 300 秒）；采样步数依赖 `/ws`；整批共用同一模板（每卡只能单独覆盖宽高、提示词、张数、种子、负面）；多窗口为排队而非并行。

## 构建信息

- 运行环境：Python 3.12.7 · PySide6-Essentials 6.12.1 · PyInstaller 6.22.3（未使用 UPX）
- 依赖：`PySide6-Essentials`、`Pillow`、`requests`、`websocket-client`
- 构建：`python -m PyInstaller --noconfirm --clean FrameDeck.spec`
- 自检：`FrameDeck.exe --version`、`FrameDeck.exe --selftest`

## 反馈

Issues：<https://github.com/hustar-newplus/FrameDeck/issues>（附 Windows 版本、显卡 / 显存、ComfyUI 版本、问题现象与截图）。
