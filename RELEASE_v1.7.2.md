# 画格 FrameDeck v1.7.2 · 发布说明

> ComfyUI 批量出图工作台 · Windows 64 位 · 单文件绿色版
> 发布日期：2026-12-30

## 下载文件

| 文件 | 平台 | 大小 | 说明 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,211,905 字节（约 50.7 MB） | 发布包**只有这一个文件**，下载即用 |

- **SHA256**：`8cc9de829e1c50227ee7bcbcea0c152b51eb81ffe72fbbe728c630994b391a4a`
- 绿色版：第一次运行会在 `FrameDeck.exe` 旁边自动建 `FrameDeck_Data`（设置、草稿、缓存、默认输出）。不写 C 盘用户目录；已存 API Key 用 Windows DPAPI 加密（见下）。

## 校验值（先核对，再运行）

```powershell
Get-FileHash .\FrameDeck.exe -Algorithm SHA256     # PowerShell
certutil -hashfile FrameDeck.exe SHA256            # cmd
```

输出应为（小写、无空格）：

```
8cc9de829e1c50227ee7bcbcea0c152b51eb81ffe72fbbe728c630994b391a4a
```

## 关于「未知发布者」与杀毒软件提示

- exe **没有数字签名**，UAC / 文件属性显示「未知发布者」是未签名程序的正常表现。SmartScreen 蓝色提示 →「更多信息」→「仍要运行」；杀软误报请先核对上面 SHA256，再向厂商提交误报样本。
- 源码、打包配置（`FrameDeck.spec`）都在仓库里，可自行用 PyInstaller 复现构建；`.github/workflows/tests.yml` 会在 GitHub Actions 的 Windows runner 上跑全部测试。

## 本版内容（v1.7.2）

**修正：提示词中文对照改为「出图前」自动翻译，不再是点了开始才翻**

- 起因：设置里原来的文案是「出图时把英文提示词翻成中文……」，而程序确实是点「开始生成」之后才在提交前翻译——想先核对译文再出图的人（比如用 AI 写英文 tag、担心模型写偏的）就看不到。现在改成：
  - 你在卡片文本框里写完 / 改完提示词，**停笔约 0.65 秒**，程序就在后台把它翻成中文，以「中文对照（仅供查看，不会提交给 ComfyUI）：…」显示在卡片原文下面——**不用点开始，出图前就能核对**。
  - 每次改动会重新计时；改原文时旧译文立刻隐藏，停笔后自动重翻；纯中文、空提示词不翻；翻译开关关闭时不翻并清掉已有对照；在设置里改翻译选项后会按新设置重翻。
  - 翻译完全在后台线程进行，不卡界面；只更新显示字段 `prompt_zh`，**永不改动你的英文原文，也不会把中文发给 ComfyUI**。
  - 点「开始生成」时，如果某张卡还没翻到（比如刚粘贴完就点开始），`tasks` 在提交前仍会补翻一次（卡片状态短暂显示「翻译中…」然后进「排队中」）；出图前已经翻好的卡直接跳过这一步。
  - 引擎顺序不变：默认只用离线词典（不联网）；勾了保险开关才走统一 AI 接口；勾了免费在线引擎才会联网。
- 文案同步：设置里的复选框改为「输入停顿约半秒后自动把英文提示词翻成中文显示在卡片上，出图前就能核对（默认只用离线词典，不联网）」，并加了悬停说明；下方说明、输入框占位提示、README 的「提示词中文对照」「翻译说明」「和别的工具比」都已改准。
- 版本 / exe 文件信息 1.7.2（1.7.2.0）。

**其余与 1.7.1 相同**：默认全离线翻译、API Key 用 Windows DPAPI 加密存储并在发送时强制 https / 不跟随重定向 / 错误脱敏、可一键清除 Key；多窗口（主窗口 + 副窗口 N，各自草稿）、每张卡自定义宽高、模型清单、AI 写提示词 / 搭工作流（含 Krea2 UNET + GGUF + LoRA）、进度页、A/B 对比、绿色数据目录。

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
