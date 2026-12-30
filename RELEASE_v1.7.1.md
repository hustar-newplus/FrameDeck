# 画格 FrameDeck v1.7.1 · 发布说明

> ComfyUI 批量出图工作台 · Windows 64 位 · 单文件绿色版
> 发布日期：2026-12-30

## 下载文件

| 文件 | 平台 | 大小 | 说明 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,210,142 字节（约 50.7 MB） | 发布包**只有这一个文件**，下载即用 |

- **SHA256**：`95f164893c3dc989038425eb965d3b37362eda30c32fbfc00e263a78050cf5db`
- 绿色版：第一次运行会在 `FrameDeck.exe` 旁边自动建 `FrameDeck_Data`（设置、草稿、缓存、默认输出）。不写 C 盘用户目录；已存 API Key 用 Windows DPAPI 加密（见下）。

## 校验值（先核对，再运行）

```powershell
Get-FileHash .\FrameDeck.exe -Algorithm SHA256     # PowerShell
certutil -hashfile FrameDeck.exe SHA256            # cmd
```

输出应为（小写、无空格）：

```
95f164893c3dc989038425eb965d3b37362eda30c32fbfc00e263a78050cf5db
```

## 关于「未知发布者」与杀毒软件提示

- exe **没有数字签名**，UAC / 文件属性显示「未知发布者」是未签名程序的正常表现。SmartScreen 蓝色提示 →「更多信息」→「仍要运行」；杀软误报请先核对上面 SHA256，再向厂商提交误报样本。
- 源码、打包配置（`FrameDeck.spec`）都在仓库里，可自行用 PyInstaller 复现构建；`.github/workflows/tests.yml` 会在 GitHub Actions 的 Windows runner 上跑全部测试。

## 本版内容（v1.7.1）——隐私与安全

**翻译默认彻底离线**

- 三个免费在线翻译引擎（MyMemory / Google / 有道）默认**全部关闭**；默认只用内置离线词典（约 230 个常用 tag），不联网、不调用任何接口。要在卡片上看更完整的「英文 → 中文对照」，需要你在「设置 → AI 接口」亲手勾选引擎（界面会写明：未命中词典的英文片段会发给对应第三方，仅用于翻译显示），或勾上保险开关走你自己的 AI 接口。
- 老版本设置里没有「亲手勾选」记录（缺 `engines_ack`）的，读入新版本时也会被默认关掉（旧版的 True 是默认值，不代表你选过）；之后你亲手勾选并保存的不会被重置。
- 页脚文案从「纯本地 · 无遥测」改为「无遥测 · 翻译联网可选」：不出图时不联网；出图只连你的 ComfyUI。

**API Key 加密保存、不外泄**

- API Key 用 **Windows DPAPI**（`CryptProtectData`）加密后保存在本机 `FrameDeck_Data\settings.json`（格式 `"dpapi:v1:…"`，附加熵）。密文绑定当前 Windows 用户与机器：把 `FrameDeck_Data` / `settings.json` 拷给别人、传网盘或换一台电脑都解不开；解不开时当空 Key 处理，绝不把密文当明文发出去。
- 旧版留下的明文 Key 仍能读入并在下一次保存 / 启动加载时**自动加密重写**；1.0 遗留在「翻译」里的 `openai_key / deepl_key / libre_key` 也一并加密。
- 设置页「AI 接口」新增 **「清除 Key」** 按钮；点它再点保存，磁盘上的密文也会被清掉。分享 `FrameDeck_Data` 前建议先清。
- Key **只会**放进 `Authorization: Bearer …` 请求头发给你在设置里填的那个接口地址：
  - 远程地址强制 `https://`——远程 `http://` 直接拒绝发送（本机 `127.0.0.1 / localhost` 可用 http，不出本机）；
  - 带 Key 的请求**不跟随任何重定向**（3xx 直接报错，要求填最终地址）；
  - 请求异常文本、HTTP 错误详情里若出现 Key，一律替换成 `***`；错误信息里的接口地址去掉可能的 `user:pass@` 与查询串；
  - Key 不写日志、不写草稿 `drafts*.json`、不进翻译缓存、不进模型清单；设置对话框里密码框掩码显示。
- 程序没有任何遥测 / 统计 / 自动更新检查。

**文档与社区协作**

- README 新增「隐私与安全」「适合谁、不适合什么（能做什么 / 不能做什么）」「版本说明与发布节奏」「反馈、参与和复现」章节；顶部加入界面流程演示 GIF（截图轮播，数据来自内置模拟 ComfyUI）。
- 新增 `.github/ISSUE_TEMPLATE/`：Bug 报告表单（要求填 Windows 版本 / 显卡显存 / ComfyUI 版本与启动方式 / 复现步骤 / 日志截图，并提醒不要贴 Key 与 settings.json）；建议表单。
- 新增 `.github/workflows/tests.yml`：`windows-latest` 上安装依赖、跑全部 134 个单元 / 集成测试（全离线 mock）以及 `python main.py --selftest`——任何人可以复现。
- 已知限制里写明后续方向：**每张卡单独选 LoRA / 预设**（目前整批共用模板，每卡可单独改宽高、提示词、张数、种子、负面）。

**其余与 v1.7.0 相同**

- 模型清单（检索 Checkpoint / UNET-GGUF / LoRA / CLIP / CLIPLoader type / VAE，LoRA 按模型家族分类）；AI 搭工作流支持 UNET/GGUF 链（Krea2、Anima 等）；Krea2 界面版工作流自动转 API；每卡自定义尺寸；多窗口（副窗口不继承任务台）；无元数据图片导入提示；进度页与采样步数；统一 AI 接口；自动分档；绿色数据目录。

## 验证

- 单元 / 集成测试 **134 个全过**：`test_core` 55、`test_ai` 48、`test_catalog` 20、`test_privacy` 11（新增：DPAPI 往返与密文格式、设置保存不含明文 Key、旧明文自动升级、解不开的密文当空、草稿/其它文件不含 Key、远程 http 带 Key 拒发、本地 http 允许、https 请求不跟随重定向、重定向报错、401 回显与异常文本脱敏；另有隐私默认值与旧设置迁移用例）。
- 离屏 GUI 冒烟 SMOKE_OK；`FrameDeck.exe --version` → `FrameDeck 1.7.1`，`--selftest` OK。
- 真机实测：前序版本在本机 ComfyUI 0.43.0 上真跑 AI 拼出的 Krea2 UNET/GGUF 链成功（832×1216、12 步、CFG 1.0、er_sde、配 LoRA，约 260 秒）；Ollama `qwen3:8b` 实测 AI 写词、AI 搭工作流。

## 系统要求与已知限制

- Windows 10 / 11 x64；需能连上的 ComfyUI（默认自动探测本机 8188 等端口）；AI 功能需自备 OpenAI 兼容接口。
- 未签名 exe 首次运行可能被 SmartScreen 拦一次。
- 本地模型较慢：qwen3:8b 写 4 条提示词约 75 秒、搭一套工作流约 4 分钟；本机等待上限 写词 420 秒 / 工作流 700 秒，云端 300 秒。
- DPAPI 加密只在 Windows 上生效；源码在非 Windows 运行时会退回明文（仅开发用）。DPAPI 防的是「文件被拷走 / 被别的账户读」，同一 Windows 用户下运行的本程序在发请求时仍会解密 Key——这是能调用接口的前提。
- 其余同 v1.7.0：整批共用同一模板、每卡仅可覆盖宽高 / 提示词 / 张数 / 种子 / 负面；AI 搭工作流只含核心节点 + UnetLoaderGGUF；Flux / SD3 双编码器等不支持；多窗口排队不并行；采样步数依赖 `/ws`。

## 从旧版升级

- 用新的 `FrameDeck.exe` 覆盖 / 放到任意目录运行即可；`FrameDeck_Data` 保留。
- 首次启动时：明文 Key 自动加密写回；旧设置里默认开启的免费在线翻译引擎会被关闭（之前显示的中文对照可能变少——需要的话到「设置 → AI 接口」亲手勾选即可）。
- 桌面快捷方式仍指向 `FrameDeck.exe` 的不用改。

## 构建信息

- 运行环境：Python 3.12.7 · PySide6-Essentials 6.12.1 · PyInstaller 6.22.3（未使用 UPX）
- 依赖：`PySide6-Essentials`、`Pillow`、`requests`、`websocket-client`
- 构建：仓库根目录 `python -m PyInstaller --noconfirm --clean FrameDeck.spec`；自检：`FrameDeck.exe --version` / `--selftest`
- 测试：134 个单元 / 集成测试 + 离屏 GUI 冒烟 `_smoke_gui.py`（内置假 ComfyUI / 假 AI 接口）

## 反馈

遇到问题请到 <https://github.com/hustar-newplus/FrameDeck/issues> 反馈，附上：Windows 版本、显卡 / 显存、ComfyUI 版本与启动方式、问题现象与截图（**不要附 API Key 或 settings.json**）。**欢迎在不同显卡 / ComfyUI 版本上试跑并报告结果**——独立复现和踩坑记录最有用。
