# PDFTranslate · Codex 论文翻译

在 Windows 上用 Codex 把英文论文翻译成简体中文，输出可选中文字的中文版 PDF 和左英右中的对照版 PDF。

把论文拖进 Codex，输入一句话即可开始。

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

## 安装

适用于 Windows x64、Python 3.12 和 Codex。先安装 Git 和 Python 3.12，再在 PowerShell 中运行以下命令。

```powershell
git clone https://github.com/wawxcy/pdftranslate.git
cd pdftranslate
py -3.12 install.py
```

安装程序将技能放入 `~/.codex/skills/pdf-translate`，并在 `~/.local/share/codex-pdf-translate` 创建独立的 Python 环境。首次安装需联网下载排版模型和字体，缓存位于 `~/.cache/babeldoc`。安装完成后在 Codex 新对话中输入 `$pdf-translate`。

已有同名技能时，安装程序会保留原目录。只修复 Python 环境、模型和字体可运行 `py -3.12 install.py --runtime-only`。若技能文件已由其他工具安装，也可以使用这个选项。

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
py -3.12 install.py --check
& "$HOME/.local/share/codex-pdf-translate/Scripts/python.exe" -X utf8 -m unittest discover -s tests -v
```

## 来源与致谢

本项目参考 [L27z18328742/pdf-translate](https://github.com/L27z18328742/pdf-translate) 的论文翻译工作流，为 Windows 和 Codex 编写了 Python 入口、排版修复和成品检查工具。排版依赖 [PDFMathTranslate-next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)、[BabelDOC](https://github.com/funstory-ai/BabelDOC) 和 [PyMuPDF](https://github.com/pymupdf/PyMuPDF)。模型、字体和第三方依赖由安装程序获取，使用时请遵循各自的许可条款。
