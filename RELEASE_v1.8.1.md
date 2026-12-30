# 画格 FrameDeck v1.8.1 · 发布说明

> ComfyUI 批量出图工作台 · Windows 64 位 · 单文件绿色版
> 发布日期：2026-12-30

## 下载文件

| 文件 | 平台 | 大小 | 说明 |
|---|---|---|---|
| `FrameDeck.exe` | Windows 10 / 11 x64 | 53,226,857 字节（约 50.7 MB） | 发布包**只有这一个文件**，下载即用 |

- **SHA256**：`14cbd7560423f76e7430e43b6ca2c9bda637bfdc2fbb35aa66a6e81dc82318c4`
- 绿色版：第一次运行会在 `FrameDeck.exe` 旁边自动建 `FrameDeck_Data`（设置、草稿、缓存、默认输出）。不写 C 盘用户目录；已存 API Key 用 Windows DPAPI 加密（见下）。

## 校验值（先核对，再运行）

```powershell
Get-FileHash .\FrameDeck.exe -Algorithm SHA256     # PowerShell
certutil -hashfile FrameDeck.exe SHA256            # cmd
```

输出应为（小写、无空格）：

```
14cbd7560423f76e7430e43b6ca2c9bda637bfdc2fbb35aa66a6e81dc82318c4
```

## 关于「未知发布者」与杀毒软件提示

- exe **没有数字签名**，UAC / 文件属性显示「未知发布者」是未签名程序的正常表现。SmartScreen 蓝色提示 →「更多信息」→「仍要运行」；杀软误报请先核对上面 SHA256，再向厂商提交误报样本。
- 源码、打包配置（`FrameDeck.spec`）都在仓库里，可自行用 PyInstaller 复现构建；`.github/workflows/tests.yml` 会在 GitHub Actions 的 Windows runner 上跑全部测试。

## 本版内容（v1.8.1）

**修复：在线翻译不再大片“未能翻译（保留英文）”**

有用户截图反馈：用免费在线引擎 MyMemory 时提示「已译成中文 55 段 · 未能翻译 5 段（仍保留英文）」。排查出四个原因并修掉：

1. **长于 80 字符的英文片段以前直接不送翻译**（`_translate_run` 里的长度上限）。一个逗号间塞满修饰语的提示词（如 `her other big plush paw is stretched out straight toward the camera as if to shake hands`，89 字符）以前会被静默跳过，在线引擎根本没收到。现在上限放宽到 180 字符，超过的按词边界切块、逐块送去翻（全部成功才采用），长度上限 360 字符才放弃。
2. **偶发一次异常就把引擎拉黑 120 秒，还把该片段拉入黑名单**。MyMemory 免费接口偶发限流或某段内容被拒（一次 `QUERY LENGTH LIMIT EXCEEDED` / 429 等）就会连累后面全部片段。现在一次异常只算这一小段失败并继续试下一个引擎；连续 2 次失败才冷却该引擎 90 秒且随后自动尝试下一个引擎；只有引擎确实回话但内容无效才记该片段。
3. **整体超时前功尽弃**：以前整段超过 25 秒就停、剩下全保留英文。现在放宽到 45 秒；若仍超时，弹窗会提示「整体超过 45 秒已停止，可再点一次继续翻剩余部分」，已经译好的多数段落会保留。
4. **失败原因说清楚**：弹窗底部在免费在线引擎失败时会写「常见原因：免费在线引擎限流/当日额度用尽，或某段译文内容不合格；可在「设置 → AI 接口 → 翻译」改勾更稳的 AI 接口再来」。
- 另外：免费在线引擎（MyMemory / Google / 有道）是逐片段翻译的，偶尔仍会把个别英文实词保留在中文里，这是引擎质量所限；要整段更连贯的中文，建议在「设置 → AI 接口」里用 AI 保险开关（DeepSeek / Ollama 等）。

**其余与 1.8.0 相同**：「翻译成中文」按钮 → 译文弹窗；CSV / TSV / JSON / JSONL 导入与 `inbox` 投递文件夹；DPAPI 加密 Key、默认离线引擎、多窗口、模型清单、每卡自定义宽高、AI 写词 / 搭工作流（含 Krea2 UNET+GGUF）、进度页、A/B 对比、绿色数据目录。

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
