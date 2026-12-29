# 画格 FrameDeck v1.5.1 · 发布说明

> ComfyUI 批量出图工作台 · Windows 64 位 · 单文件绿色版
> 发布日期：2026-12-29

## 下载文件

| 文件 | 平台 | 大小 | 说明 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,173,043 字节（约 50.7 MB） | 发布包**只有这一个文件**，下载即用 |

- **SHA256**：`591a9f5eeec60dc9ce34c369236916586657168d92d5b13e7131b212667f60b1`

- 绿色版：第一次运行会在 `FrameDeck.exe` 旁边自动建一个 `FrameDeck_Data` 文件夹，存放设置、草稿、翻译缓存和默认输出（`FrameDeck_Data\results`）。不会往 C 盘用户目录写东西；程序拷走时把 `FrameDeck.exe` 和 `FrameDeck_Data` 一起带走即可。

## 校验值（先核对，再运行）

在 exe 所在目录打开 PowerShell 或 cmd：

```powershell
# PowerShell
Get-FileHash .\FrameDeck.exe -Algorithm SHA256
```

```bat
:: cmd
certutil -hashfile FrameDeck.exe SHA256
```

输出应为（小写、无空格）：

```
591a9f5eeec60dc9ce34c369236916586657168d92d5b13e7131b212667f60b1
```

只要一致，你拿到的就是这次发布的原始文件。

## 关于「未知发布者」与杀毒软件提示（请先看这里）

- **这个 exe 没有数字签名**（没有购买商业代码签名证书）。所以 Windows 会在 UAC 弹窗或文件属性里显示「未知发布者」——这是未签名程序的正常表现，不代表文件有问题。
- 如果出现蓝色的「Windows 已保护你的电脑」（SmartScreen）：
  1. 点「**更多信息**」；
  2. 点「**仍要运行**」。
- 如果浏览器下载后文件被锁住（属性里底部有「解除锁定」勾选框）：右键 `FrameDeck.exe` → 属性 → 常规 → 底部勾选「**解除锁定**」→ 确定。
- 如果杀毒软件报毒：先对照上面的 SHA256；一致的话属于对 PyInstaller 单文件包 / 新文件的误报，可以这样反馈给微软，一般一两天内会更新病毒定义：
  - <https://www.microsoft.com/en-us/wdsi/filesubmission> → 选择「软件开发者 / 误报（Incorrectly detected as malware）」→ 上传 `FrameDeck.exe`。
- 本项目的源码和打包配置（`FrameDeck.spec`）都随仓库公开，你也可以自己用 PyInstaller 复现构建（见文末）。

## 本版内容（v1.5.1）

**修正：新开的副窗口不再继承主窗口的任务台和模板（1.5.0 的行为改了）**

- 1.5.0 里第一次开副窗口会把主窗口当时的 `drafts.json`（任务台卡片 + 当前工作流模板）也复制一份，导致新窗口一打开就带着主窗口的任务台——这不是想要的行为，1.5.1 改掉了。
- 现在第一次打开副窗口时，**只沿用主窗口的设置**（AI 接口、输出目录、ComfyUI 启动脚本、内置模板参数、自动分档记录这些，免得每个窗口重新配一遍）；**任务台和模板不继承**：
  - 任务台是空的（0 张卡）；
  - 模板是默认的「内置零 LoRA 文生图」，要跑别的链就在副窗口里点「载入工作流…」自己选（比如 Krea2 链）。
- 之后副窗口的草稿保存在自己的 `drafts_N.json` 里，关掉再开会恢复；主窗口的 `drafts.json` 不受影响，两边互不覆盖。
- 「＋ 新窗口」的状态栏提示、副窗口牌子悬停说明、README 数据目录 / 多窗口 / 已知限制段落都已同步改准。
- 版本号 / exe 文件信息更新为 1.5.1（1.5.1.0）。

### 从 1.5.0 升级

- 直接换成新的 `FrameDeck.exe` 即可。
- 如果你在 1.5.0 里已经开过副窗口，`FrameDeck_Data` 里会留下当时复制出来的 `drafts_2.json` / `drafts_3.json` 等继承副本；它们会让副窗口继续显示旧的任务台/模板。关掉程序后，把 `FrameDeck_Data` 里这些 `drafts_2.json`、`drafts_3.json`… 删掉即可（保留 `drafts.json` 和 `settings*.json`）；下次「＋ 新窗口」会重新从空任务台开始。**不要删 `drafts.json`（主窗口的）**。
- 桌面那份的 `drafts_2.json`、`drafts_3.json`（与主窗口 `drafts.json` 哈希完全一致、未被改过的副本）已经帮你清掉了。

**其余与 1.5.0 相同**：多窗口主/副窗口（＋新窗口、独立进程、槽位锁、最多 8 个）、每张卡自定义尺寸、Krea2 界面版工作流自动转 API、无元数据图片导入提示、进度页、自动分档、统一 AI 接口、绿色数据目录、图标与版本信息。

## 系统要求

- Windows 10 / 11 64 位。
- 需要一个能连上的 **ComfyUI**（默认自动探测本机 `127.0.0.1:8188` 等常见端口；也可在「设置 → 连接与启动」里填地址，或填标准版 / 低显存版的启动脚本路径，让主界面「启动 ComfyUI」帮你一键开）。
- 「AI 写提示词 / AI 搭工作流 / AI 接口翻译」需要自备 OpenAI 兼容接口（云端或本机 Ollama / LM Studio 等）；不配也能用其它全部功能。
- 多窗口：需要至少 2 GB 空闲内存/每窗口；多个窗口提交的任务在 ComfyUI 里排队执行，不会并行占 GPU。

## 已知限制

- 未签名：首次运行可能被 SmartScreen 拦一次（见上）。
- 本机模型（Ollama `qwen3:8b`）上实测：生成 4 条提示词约 75 秒、搭一套工作流约 4 分钟；程序对本地模型的等待上限已调高（提示词 420 秒 / 工作流 700 秒），云端接口则快得多，超时上限为 300 秒。
- 采样步数（x / y 步）依赖与 ComfyUI 的 WebSocket 连接；连不上时只显示整批进度（不影响出图）。
- 界面版（UI）工作流自动转换需要先连上 ComfyUI（要用到本机节点定义与模型列表）。
- 只提供 Windows x64 单文件版。
- 整批共用同一个工作流模板；每张卡能单独覆盖的只有宽×高（以及提示词、张数、种子、负面）。
- 多窗口里一个窗口一次只能跑同一个模板的整批；想让两批同时排队，就用「＋新窗口」再开一个窗口。
- 副窗口的草稿、设置存在同一份 `FrameDeck_Data` 里（`drafts_2.json` 等），拷走程序时请连同 `FrameDeck_Data` 一起拷走。

## 从旧版升级

- 直接下载新的 `FrameDeck.exe` 覆盖 / 放到任意目录运行即可；首次启动会自动把旧版的 `BatchDeck_Data`（或 `%APPDATA%\BatchDeck`）数据搬到旁边的 `FrameDeck_Data`。
- 如果桌面快捷方式还指向 `BatchDeck.exe`，请改为 `FrameDeck.exe`。

## 构建信息

- 运行环境：Python 3.12.7 · PySide6-Essentials 6.12.1 · PyInstaller 6.22.3（未使用 UPX）
- 依赖：`PySide6-Essentials`、`Pillow`、`requests`、`websocket-client`
- 构建：仓库根目录执行 `python -m PyInstaller --noconfirm --clean FrameDeck.spec`
- 自检：`FrameDeck.exe --version`、`FrameDeck.exe --selftest`
- 测试：88 个单元 / 集成测试通过（含「副窗口首次打开只复制 settings、不复制 drafts」断言）；另有离屏 GUI 全流程冒烟脚本 `_smoke_gui.py`（使用内置的假 ComfyUI 与假 AI 接口）
- 真机验证：ComfyUI 0.43.0 上实测 Krea2 界面版工作流载入与生成；Ollama `qwen3:8b` 上实测 AI 写词与 AI 搭工作流；真实启动过主窗口 + `--slot 2` 副窗口，确认标题、槽位锁、独立设置/草稿文件

## 反馈

遇到问题请附上：Windows 版本、显卡 / 显存、ComfyUI 版本、问题现象与截图；杀毒软件误报请附上报毒引擎名与 SHA256。
