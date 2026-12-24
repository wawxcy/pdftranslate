# PDFTranslate · Codex 论文翻译

在 Windows 上用 Codex 把英文论文翻译成简体中文，输出可选中文字的中文版 PDF 和左英右中的对照版 PDF。

## 发给 Codex 安装

在 **Windows x64** 上，把下面这句话连同链接复制到能操作本机文件的 Codex 对话里。

```text
请按 README 安装并配置这个 Codex 技能，运行 install.ps1 并验证环境和模型。https://github.com/wawxcy/pdftranslate
```

Codex 会根据你的安装请求下载仓库，检查脚本并在本机运行。首次安装需要联网和用户目录写入权限，遇到权限提示时按需授权。无需预装 Python 3.12，也无需另配翻译 API 密钥。只发网址时，Codex 可能会先询问你想做什么。

## 开始翻译

安装完成后，在新对话里把论文拖进 Codex，输入一句话即可开始。

> 用 $pdf-translate 翻译这篇论文，保留公式和图表，生成中文版和中英对照版。

也可以只处理一部分。

> 只翻译第 1、3 至 5 页，输出中英对照 PDF。将 internal covariate shift 统一译为“内部协变量偏移”。

## 翻译效果

以下截图取自 Sergey Ioffe 和 Christian Szegedy 的论文 [*Batch Normalization*（2015）](https://arxiv.org/abs/1502.03167v3) 第 3 页。点击图片可查看大图。

### 算法 1 · 英文原文与中文版

两张图截取了同一位置。中文版翻译了输入、输出和每一步的注释，保留了原公式中的求和符号、上下标和分数线。

| 英文原文 | 中文版 |
| :---: | :---: |
| [![英文原文中的批归一化算法及四步注释](docs/images/bn-original.png)](docs/images/bn-original.png) | [![中文版中的批归一化算法及小批量均值、方差、归一化、缩放与平移注释](docs/images/bn-chinese.png)](docs/images/bn-chinese.png) |

### 中英对照版 · 整页预览

左侧是英文原文，右侧是校对后的中文译文。两侧沿用论文的双栏布局，算法 1 都位于各页右下方。

[![论文第 3 页中英对照版，左侧英文原文，右侧中文译文](docs/images/bn-bilingual.png)](docs/images/bn-bilingual.png)

## 安装步骤与验证

### 供 Codex 执行

用户明确要求安装时，按下面的步骤完成本地配置。查看仓库或询问功能时不用运行安装程序。

1. 在 Windows x64 上把 `https://github.com/wawxcy/pdftranslate` 下载到新的临时工作目录。可用 Git 浅克隆，也可[下载 main 分支 ZIP](https://github.com/wawxcy/pdftranslate/archive/refs/heads/main.zip)并解压。进入含有 `SKILL.md` 的仓库根目录。
2. 检查 `install.ps1`、`install.py` 和 `requirements.txt`。在取得所需权限后，运行下方两条 PowerShell 命令。安装程序会复制技能、准备依赖、下载字体和模型。若已用 Codex 内置的 `$skill-installer` 下载到技能目录，直接在那里执行这两条命令即可。该仓库的技能位于根目录，安装器参数是 `--repo wawxcy/pdftranslate --path . --name pdf-translate`。
3. 检查两次退出状态及 `Runtime OK`、`PDFTranslate ready` 输出，报告实际技能路径和验证结果。若只完成了文件复制，请继续配置运行环境。下载中断可重试。已有不同版本时保留本地修改，告知用户冲突位置。

```powershell
.\install.ps1
.\install.ps1 -Verify
```

### 手动安装与维护

已安装 Git 的用户也可以在 PowerShell 运行以下命令。

```powershell
git clone --depth 1 https://github.com/wawxcy/pdftranslate.git
cd pdftranslate
.\install.ps1
.\install.ps1 -Verify
```

- **Python**。优先使用本机的 64 位 Python 3.12。找不到时，从 PyPI 下载并校验指定版本的 uv，用它在用户目录安装独立 Python。不会修改系统 PATH。若系统限制 PowerShell 脚本且已有 Python 3.12，可改用 `py -3.12 install.py` 和 `py -3.12 install.py --verify`。
- **安装位置**。默认使用 [Codex 的用户技能目录](https://developers.openai.com/codex/skills/) `~/.agents/skills/pdf-translate`。设置了 `CODEX_HOME` 时使用其 `skills/pdf-translate`，也能识别已有的 `~/.codex/skills/pdf-translate`。运行环境位于 `~/.local/share/codex-pdf-translate`，模型和字体缓存于 `~/.cache/babeldoc`。
- **检查和修复**。`-Verify` 只做本地检查，包括项目依赖、模型和字体校验、PDF 渲染以及命令入口。运行 `.\install.ps1 -RuntimeOnly` 可单独修复依赖与缓存。已有不同版本的技能不会被覆盖。若新对话中仍看不到 `$pdf-translate`，重启 Codex 后重试。

## 翻译和校对

| 阶段 | 处理内容 |
| --- | --- |
| 提取 | 用短文件名副本解析 PDF，识别正文、公式占位符、算法步骤和书签。支持按原页码选页。 |
| 翻译 | 当前 Codex 对话根据上下文和术语表翻译段落，保留作者、引用、数学符号和参考文献。 |
| 排版 | BabelDOC 将译文排回页面。支持按原位置替换算法文字、局部重排表头和从原文裁取矢量公式。 |
| 检查 | 核对小数、百分数和分数，在上下文能唯一定位时补回丢失的分数斜杠，标记需要看图复核的页面。 |
| 输出 | 根据译文生成书签，拼合原文与译文，并逐页检查对照版左右两侧。保留已有同名输出。 |

默认由当前 Codex 对话处理译文，排版和成品检查在本机进行，无需另配翻译 API 密钥。论文文字会进入 Codex 对话。任务目录会保存原文片段、译文和页面预览，请按文档的保密要求管理。只有明确指定第三方翻译服务时才使用该服务。

扫描件需要先做 OCR。复杂公式、嵌在图片里的文字和特殊表格可能需要逐页复核。脚本会生成质检记录，Codex 可按[排版修复说明](references/layout-repair.md)调整局部内容，再生成两种 PDF。

## 开发与测试

技能入口见 [SKILL.md](SKILL.md)。`scripts/codex_translate.py` 提供三个阶段。下列命令用于调试，日常使用由 Codex 完成。

```powershell
$python = "$HOME/.local/share/codex-pdf-translate/Scripts/python.exe"
& $python -X utf8 scripts/codex_translate.py extract "paper.pdf" --job work/paper01
# Codex 根据 source.json 写入同目录下的 translations.json，按需准备 repairs.json
& $python -X utf8 scripts/codex_translate.py render "paper.pdf" --job work/paper01 --draft
# 核对 review.json 和 proof/ 目录中的原文与译文
& $python -X utf8 scripts/codex_translate.py finalize "paper.pdf" --job work/paper01 --output outputs
```

更改译文后重新运行 `render`。仅更新排版修复时，直接运行 `finalize` 即可。指定页码时，三个阶段都传入相同的 `--pages "1,3-5"`。输出单语版使用 `--no-dual`，只输出对照版使用 `--no-mono`。

测试使用合成数据，无需上传论文。请在仓库根目录运行。

```powershell
& "$HOME/.local/share/codex-pdf-translate/Scripts/python.exe" -X utf8 install.py --check
& "$HOME/.local/share/codex-pdf-translate/Scripts/python.exe" -X utf8 -m unittest discover -s tests -v
```

## 来源与致谢

本项目参考 [L27z18328742/pdf-translate](https://github.com/L27z18328742/pdf-translate) 的论文翻译工作流，为 Windows 和 Codex 编写了 Python 入口、排版修复和成品检查工具。排版依赖 [PDFMathTranslate-next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)、[BabelDOC](https://github.com/funstory-ai/BabelDOC) 和 [PyMuPDF](https://github.com/pymupdf/PyMuPDF)。模型、字体和第三方依赖由安装程序获取，使用时请遵循各自的许可条款。
