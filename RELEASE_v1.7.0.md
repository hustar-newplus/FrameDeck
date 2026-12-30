# 画格 FrameDeck v1.7.0 · 发布说明

> ComfyUI 批量出图工作台 · Windows 64 位 · 单文件绿色版
> 发布日期：2026-12-30

## 下载文件

| 文件 | 平台 | 大小 | 说明 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,203,215 字节（约 50.7 MB） | 发布包**只有这一个文件**，下载即用 |

- **SHA256**：`c9d1342c12095b268ee0180fa0f5d330da175f46d332c2d56dcd42080a757bcd`
- 绿色版：第一次运行会在 `FrameDeck.exe` 旁边自动建 `FrameDeck_Data` 文件夹（设置、草稿、缓存、默认输出）。不写 C 盘用户目录；拷走时把 `FrameDeck.exe` 和 `FrameDeck_Data` 一起带走即可。
- 校验：`Get-FileHash .\FrameDeck.exe -Algorithm SHA256`（或 `certutil -hashfile FrameDeck.exe SHA256`）；未数字签名，SmartScreen 提示「未知发布者」时点「更多信息 → 仍要运行」。

## 本版内容（v1.7.0）

**「AI 搭工作流」现在能搭 UNET / GGUF 链了（Krea2、Anima 这类模型）**

1.6.0 的「模型清单」已经能读到 UNET / GGUF、文本编码器（CLIPLoader 的 clip_name）、CLIPLoader 的 type、VAE，但那只是展示；这一版把它们接进了 AI 搭工作流。

- **AI 可选范围扩大**：`extract_choices()` 除原有的 Checkpoint / LoRA / 采样器 / 调度器外，新增 `unets`（UnetLoader、UnetLoaderGGUF、UNETLoader 等加载器的 unet_name / model_name）、`unet_loaders`（每个 UNET 来自哪个加载器类、哪个输入名）、`clip_models`（CLIPLoader 的 clip_name）、`clip_types`（CLIPLoader 的 type）、`vaes`（VAELoader 的 vae_name，已过滤 taesd 等别名）。与「模型清单」用同一套识别规则。
- **顺手修了一个隐患**：以前 `checkpoints` 是直接把 `ckpt_name` 的下拉全收进来，`checkpoints` 目录下的 `depth_anything*.pth`、`gmflow*.pth` 这类辅助权重也会被当成生图模型列给 AI；现在只保留真正的 Checkpoint 模型（本机从 12 个降到 2 个：animagine-xl-4.0、waiNSFWIllustrious_v140）。
- **两条 AI 链路**：
  - Checkpoint 链（和以前一样）：`CheckpointLoaderSimple →（LoraLoader 链）→ CLIPTextEncode ×2 / KSampler → [LatentUpscaleBy → 第二次 KSampler] → VAEDecode(vae 用 Checkpoint 自带) → SaveImage`。
  - **UNET / GGUF 链（新）**：`UnetLoaderGGUF`（或模型实际所在的 `UNETLoader` 等）→ `LoraLoaderModelOnly` 链（只有 strength_model，没有 strength_clip）→ `KSampler`；`CLIPLoader(clip_name, type) → CLIPTextEncode ×2`；`VAELoader(vae_name) → VAEDecode`；高清修复的 `LatentUpscaleBy + 第二次 KSampler` 同样可用；最后 `SaveImage`。生成的模板和普通模板一样可批量出图、每卡改尺寸/种子/张数、可保存草稿、可查看结构。
- **AI 方案 JSON 新字段**：`kind`（"checkpoint" 或 "unet"）、`unet`、`clip_name`、`clip_type`、`vae_name`。不带 `kind` 的旧方案照常可用。
- **配套与兜底**：
  - 文本编码器 / CLIP type / VAE 由 AI 从本机候选里选；AI 没给或给错且 type 不在本机列表时，会按模型名 + 文本编码器名就近猜：krea / k2 → `krea2`；Anima（配 Qwen 文本编码器）→ 本机有 `anima` 就 `anima`，否则 `qwen_image`；moss → `moss_image`；minimax → `minimax`；wan / chroma / hidream / sd3 … 同理，猜不到才退到列表第一个。
  - 本机只有 UNET 没有 Checkpoint 时，AI 写了 checkpoint 的方案自动改走 UNET；本机没有 UNET 时 `kind:"unet"` 会退回 Checkpoint 链（前提是有 Checkpoint）；两者都没有时直接给出明确错误（不再误报「先连上 ComfyUI」）。
  - 缺文本编码器 / CLIPLoader / type / VAE 时会说清楚缺哪一样，而不是给出跑不了的图。
- **界限（没做的）**：仍然只支持「单文本编码器（CLIPLoader）+ 单 VAE」的链路——Krea2、Anima 这种合适；需要 DualCLIPLoader / TripleCLIPLoader / CLIPLoaderGGUF 的模型（Flux、SD3 等）不在 AI 搭建范围（手动载入工作流不受影响）。AI 提示词里特意交代了配对这些规则（含 Krea2 常用低 CFG ≈ 1.0、8~16 步的提醒），并提醒只选同系列的 LoRA。
- 界面上：「AI 搭工作流」对话框的本机可用统计增加了「UNET/GGUF n 个 · 文本编码器 n 个 · VAE n 个」；说明文字同步；`ai_dialogs.py` / `main_window.py` 两处「没有 Checkpoint 不让用」的门槛改为「有 Checkpoint 或 UNET 即可」。

**验证**

- 测试从 108 个增加到 **120 个**：`test_ai.py` 36 → 48（新增 12 个 UNET 分支用例：extract_choices 新字段、normalize 选 kind / 猜 type / 缺 CLIP·VAE 报错 / 回退规则、纯 UNET 图结构与连线、LoRA 链 + 高清修复、validate_api 无问题、analyze / set_seed / get_prompt 兼容、plan_workflow 端到端与提示词包含 UNET/CLIP/VAE 候选、无模型时不发请求、plan_text）。`mock_comfy.OBJECT_INFO` 增加 UnetLoaderGGUF、CLIPLoader、VAELoader、LoraLoaderModelOnly 假节点。
- 120 个测试全过；离屏 GUI 冒烟 SMOKE_OK。
- **真实 object_info 验证**（本机 ComfyUI 0.43.0）：`unets` = ['anima-base-v1.0.safetensors', 'Krea-2-Turbo-Q3_K_M.gguf']，加载器分别为 `UNETLoader` / `UnetLoaderGGUF`；`clip_models` = ['qwen3vl_4b_fp8_scaled.safetensors', 'qwen_3_06b_base.safetensors']；`vaes` = ['qwen_image_vae.safetensors']；`clip_types` 32 个（含 krea2、qwen_image、moss_image、minimax…）。用真 object_info 搭出的 Krea2 方案（832×1216 · 12 步 · CFG 1.0 · er_sde / simple · LoRA K2\krea2-charrefine-v10 @0.5）与 Anima 方案（UNETLoader + ANIMA\Anima_Lumen @0.8，type 自动猜为 qwen_image）经 `validate_api` 均为 0 个问题；旧 Checkpoint 方案不受影响。
- - **真机实跑（不是 mock）**：把程序按 AI 方案拼出的 Krea2 链路（UnetLoaderGGUF → LoraLoaderModelOnly(K2\\krea2-charrefine-v10 @0.5) → KSampler(832×1216 · 12 步 · CFG 1.0 · er_sde / simple) ← CLIPLoader(qwen3vl_4b_fp8_scaled, type=krea2) / VAELoader(qwen_image_vae)）原样提交给本机 ComfyUI 0.43.0（低显存版、8 GB 显存）→ **260.2 秒后成功出图**（832×1216）：实际输出存于 `docs/screenshots/28_ai_unet_krea2_real.png`。这说明新分支拼出来的图是可提交、可生成的真工作流。

**其它**：其余功能同 1.6.0（模型清单、多窗口、每卡自定义尺寸、绿色数据目录、自动分档、进度页、统一 AI 接口、图标等）。

## 系统要求

- Windows 10 / 11 64 位；一个能连上的 ComfyUI（默认自动探测 `127.0.0.1:8188` 等常见端口；可在设置里填地址或启动脚本）。
- 「AI 写提示词 / AI 搭工作流 / AI 接口翻译」需要自备 OpenAI 兼容接口；不配也能用其它全部功能。

## 已知限制

- 未签名：首次运行可能被 SmartScreen 拦一次。
- AI 搭 UNET / GGUF 链依赖本机装有 `UnetLoaderGGUF`（或 `UNETLoader` 等）、`CLIPLoader`、`VAELoader`、`LoraLoaderModelOnly`；缺哪样会在报错里说清。UNET 链只支持单文本编码器 + 单 VAE，不支持 DualCLIPLoader / TripleCLIPLoader 的模型；不会自动去 `CLIPLoaderGGUF` 等其它编码器加载器里找文本编码器。
- CLIP type / 文本编码器 / VAE 的配套靠提示词规则 + 名字启发式；遇到命名不相干的模型可能配错，方案预览里会列出所选链，能看出来并重新生成。
- 其余同 1.6.0：AI 搭工作流为纯文本模型推断（不读模型卡）；本机 Ollama qwen3:8b 上生成 4 条提示词约 75 秒、搭工作流约 4 分钟；采样步数依赖 `/ws`；整批共用同一模板（每卡可单独覆盖宽高、提示词、张数、种子、负面）；多窗口排队而非并行。

## 构建信息

- 运行环境：Python 3.12.7 · PySide6-Essentials 6.12.1 · PyInstaller 6.22.3（未使用 UPX）
- 依赖：`PySide6-Essentials`、`Pillow`、`requests`、`websocket-client`
- 构建：`python -m PyInstaller --noconfirm --clean FrameDeck.spec`
- 自检：`FrameDeck.exe --version`、`FrameDeck.exe --selftest`
