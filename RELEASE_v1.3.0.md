# 画格 FrameDeck v1.3.0 · 发布说明

> ComfyUI 批量出图工作台 · Windows 64 位 · 单文件绿色版
> 发布日期：2026-12-29

## 下载文件

| 文件 | 平台 | 大小 | 说明 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,162,033 字节（约 50.7 MB） | 发布包**只有这一个文件**，下载即用 |

- **SHA256**：`120b47fb8f183c111343715d0322098016419266f64187337510fd00eae124b7`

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
120b47fb8f183c111343715d0322098016419266f64187337510fd00eae124b7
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

## 本版内容（v1.3.0）

**改名**

- BatchDeck → **画格 FrameDeck**：窗口标题、页脚、窗口图标、exe 图标正式版（深蓝紫圆角方形 + 紫青渐变菱形环）。
- 窗口 / 任务栏 / 消息框图标：程序启动时把打包进去的图标设为 Qt 应用图标，不再显示 Qt 默认图标。
- exe 补齐了 Windows 版本信息资源：右键 exe → 属性 → 详细信息里可以看到
  「文件说明：画格 FrameDeck · 出图任务台」「产品名称：画格 FrameDeck」「文件版本 1.3.0.0」「版权：Copyright (C) 2026 画格 FrameDeck」。
- 旧数据自动迁移：首次启动 1.3 时，会把旧的 `BatchDeck_Data`（上一个版本在 exe 旁建的）或更早的 `%APPDATA%\BatchDeck` 里的设置、草稿、翻译缓存、results 搬到 `FrameDeck_Data` 并删掉旧目录，不用重新配置。

**功能一览（1.2.x 以来已包含）**

- 批量输入：一行一张卡，卡片可逐张改提示词、张数、种子（随机 / 固定）、负数；支持拖入图片提取元数据（无元数据的图也能放进来，会提示并保留缩略图，手写提示词后照常生成）。
- 出图前翻译：英文提示词可自动生成中文对照给你看（只显示，不会改动提交给 ComfyUI 的原文）；中文提示词可翻成英文；英文解释不了的地方用内置常用词词典兜底。
- 一套 AI 接口三个用途：设置里填一次 OpenAI 兼容地址 / Key / 模型（DeepSeek、OpenAI，或本机 Ollama、LM Studio），同时给「出图前翻译」「AI 写提示词」「AI 搭工作流」用。
- 工作流：内置零 LoRA 文生图模板（首次连接按显卡显存 / 内存自动分档：轻量 / 标准 / 高配），可载入自己的 API 工作流或界面版（UI）工作流（需先连上 ComfyUI 自动转换）。
- 进度页：结果区右上角点「显示进度」，整批进度条 + 完成数 + 当前这张的采样步数（来自 ComfyUI 的 `/ws` 推送）；点「显示结果」切回出图预览。
- 绿色版数据目录：程序用到的所有文件夹都建在程序所在目录的 `FrameDeck_Data` 下；没设输出目录时点开始生成会先提醒一次。

## 系统要求

- Windows 10 / 11 64 位。
- 需要一个能连上的 **ComfyUI**（默认自动探测本机 `127.0.0.1:8188` 等常见端口；也可在「设置 → 连接与启动」里填地址，或填标准版 / 低显存版的启动脚本路径，让主界面「启动 ComfyUI」帮你一键开）。
- 「AI 写提示词 / AI 搭工作流 / AI 接口翻译」需要自备 OpenAI 兼容接口；不配也能用其它全部功能。

## 已知限制

- 未签名：首次运行可能被 SmartScreen 拦一次（见上）。
- 本机模型（Ollama `qwen3:8b`）上实测：生成 4 条提示词约 75 秒、搭一套工作流约 4 分钟；程序对本地模型的等待上限已调高（提示词 420 秒 / 工作流 700 秒），云端接口则快得多，超时上限为 300 秒。
- 采样步数（x / y 步）依赖与 ComfyUI 的 WebSocket 连接；连不上时只显示整批进度（不影响出图）。
- 界面版（UI）工作流自动转换需要先连上 ComfyUI（要用到本机节点定义与模型列表）。
- 只提供 Windows x64 单文件版。

## 从旧版升级

- 直接下载新的 `FrameDeck.exe` 覆盖 / 放到任意目录运行即可；首次启动会自动把旧版的 `BatchDeck_Data`（或 `%APPDATA%\BatchDeck`）数据搬到旁边的 `FrameDeck_Data`。
- 如果桌面快捷方式还指向 `BatchDeck.exe`，请改为 `FrameDeck.exe`。

## 构建信息

- 运行环境：Python 3.12.7 · PySide6-Essentials 6.12.1 · PyInstaller 6.22.3（未使用 UPX）
- 依赖：`PySide6-Essentials`、`Pillow`、`requests`、`websocket-client`
- 构建：仓库根目录执行 `python -m PyInstaller --noconfirm --clean FrameDeck.spec`
- 自检：`FrameDeck.exe --version`、`FrameDeck.exe --selftest`
- 测试：80 个单元 / 集成测试通过；另有离屏 GUI 全流程冒烟脚本 `_smoke_gui.py`（使用内置的假 ComfyUI）

## 反馈

遇到问题请附上：Windows 版本、显卡 / 显存、ComfyUI 版本、问题现象与截图；杀毒软件误报请附上报毒引擎名与 SHA256。
