# 画格 FrameDeck v1.5.0 · 发布说明

> ComfyUI 批量出图工作台 · Windows 64 位 · 单文件绿色版
> 发布日期：2026-12-29

## 下载文件

| 文件 | 平台 | 大小 | 说明 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,171,689 字节（约 50.7 MB） | 发布包**只有这一个文件**，下载即用 |

- **SHA256**：`799996d211b9a167c5f04ef3ca5629a2dd8d7690fa097253c50cd54a92f3d03e`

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
799996d211b9a167c5f04ef3ca5629a2dd8d7690fa097253c50cd54a92f3d03e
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

## 本版内容（v1.5.0）

**多窗口：主窗口 + 副窗口，各带各的工作流（新）**

- 右上角新增「**＋ 新窗口**」按钮：点一下开出独立进程的副窗口，标题栏写着「副窗口 2 / 3 …」，界面里也有一个「副窗口 N」小标签。
- 每个窗口**各存各的设置和草稿**：主窗口用 `settings.json` / `drafts.json`；副窗口用 `settings_2.json` / `drafts_2.json`、`settings_3.json` / `drafts_3.json` …（第一次开副窗口时复制一份主窗口当时的设置和草稿，之后互不影响）。
- 用法：主窗口出 Animagine 一串，点「＋新窗口」→ 在副窗口里载入 Krea2 链、填卡、点开始。两批都丢进同一个 ComfyUI 排队跑，不用守着等一批出完再切模板。
- **说明**：ComfyUI 只有一个 GPU 队列，两批是**排队**不是并行渲染——先点「开始生成」的那一批整批先跑（一个窗口一开始就把自己的全部任务一次提交进队列），另一批在后面等；等的时候副窗口照样能显示自己的进度页（采样步数等自己那批开始时刷新）。
- 输出目录留空时两个窗口共用默认的 `FrameDeck_Data\results`（文件名带卡号，不会重名）；想分开就在副窗口自己的设置里各填各的输出目录。
- 最多同时开 8 个窗口（1 主 + 7 副）；想再开一个直接在 exe 上右键「新建窗口」或命令行 `FrameDeck.exe --slot 2` 也可以。关掉窗口后再点「＋新窗口」会接着用回空出来的槽位编号。
- 修了一个小问题：窗口标题栏以前会把应用名重复拼一遍（「…· 出图任务台 · 画格 FrameDeck · 出图任务台」），现在标题栏只显示一次。
- 其余功能与 1.4.0 相同：每张卡自定义尺寸、Krea2 界面版工作流自动转 API、无元数据图片导入提示、进度页、自动分档、统一 AI 接口（翻译 / 写提示词 / 搭工作流）、绿色数据目录、窗口/任务栏图标与 exe 版本信息。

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
- 测试：88 个单元 / 集成测试通过；另有离屏 GUI 全流程冒烟脚本 `_smoke_gui.py`（使用内置的假 ComfyUI 与假 AI 接口）
- 真机验证：ComfyUI 0.43.0 上实测 Krea2 界面版工作流载入与生成；Ollama `qwen3:8b` 上实测 AI 写词与 AI 搭工作流；真实启动过主窗口 + `--slot 2` 副窗口，确认标题、槽位锁、独立设置/草稿文件

## 反馈

遇到问题请附上：Windows 版本、显卡 / 显存、ComfyUI 版本、问题现象与截图；杀毒软件误报请附上报毒引擎名与 SHA256。
