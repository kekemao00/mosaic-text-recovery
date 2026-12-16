# Mosaic Text Recovery · 马赛克文字复核

[![跨平台回归测试](https://github.com/kekemao00/mosaic-text-recovery/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/kekemao00/mosaic-text-recovery/actions/workflows/ci.yml)
[打开网页版](https://kekemao00.github.io/mosaic-text-recovery/) · [下载离线版和命令行](https://github.com/kekemao00/mosaic-text-recovery/releases/tag/v1.1.0) · [批量使用指南](references/workflow.md) · [原理与判读](references/evidence.md)

给定一张保留规则方块的中文截图，**哪种读法更符合原图？** 工具将几种可能的句子重新渲染、打码，逐块比较原图与模拟结果。还没有候选时，可以用本地词典逐位置查找一至四字词组。

方块均值会丢失笔画。不同原文可能产生相近色块，排名第一的候选也可能是错的。纯色遮盖、模糊和强压缩通常无法可靠判断。请只处理你有权分析的材料。

![在浏览器中选择一行规则色块，比较给定句子和模拟结果](references/browser.png)

## 选择使用方式

| 设备与需求 | 入口 | 可用功能 |
| --- | --- | --- |
| 手机、平板或电脑，处理一张图 | [GitHub Pages](https://kekemao00.github.io/mosaic-text-recovery/) | 自动定位、手动调整、逐区复核、独立搜词、检验重复词、切换字体、导出当前区域 JSON |
| 断网使用 | [单文件 HTML](https://github.com/kekemao00/mosaic-text-recovery/releases/download/v1.1.0/mosaic-text-recovery-1.1.0.html) | 与在线页面相同，已内嵌字体、词典和计算模块 |
| Windows、Linux、macOS 批处理 | [命令行 ZIP](https://github.com/kekemao00/mosaic-text-recovery/releases/download/v1.1.0/mosaic-text-recovery-1.1.0.zip) | 多文件、多区域、自定义词典、并行、续跑、完整 HTML 与表格报告 |
| macOS 上复核系统字体 | 命令行加 `--engine coretext` | 使用原生 CoreText 和已安装的 PostScript 字体，保留 1.0 的计算路径 |

**网页无需安装 Python、Node.js 或浏览器插件。** 使用支持 WebAssembly、Web Worker 和 DecompressionStream 的现代浏览器。iPhone、iPad 和 Android 建议直接打开网页。部分系统的文件预览器不会执行离线 HTML，请在完整浏览器中打开。网页加载后，可断网选图和计算。页面没有图片上传接口、远程模型或统计脚本。访问网站本身会连接 GitHub Pages。

## 第一次使用

1. 打开网页，点“复核候选”。默认载入合成示例，原文是“今天有风明天有风”。点选不同候选，观察哪些格子的差异变大。下方可查看两处“有风”的单独和联合排名。
2. 点“选择图片”，也可以拖入或粘贴截图。优先使用未缩放的 PNG。从“当前区域”选一行，检查绿色选框是否准确。网页单图限 32 MiB、1200 万像素，单边最多 8192 像素。
3. 每行填写一句候选，尽量每次只改一个疑点。要检验某个词，在第一句里写上该词，再填写“检验词”。没有可靠假设时点“独立搜词”，该模式不使用候选文字。
4. 对照同一版式的误差、各自最佳拟合、七种版式下的领先次数。结果接近时保留不同读法。在“字体与排版”里可以选择可信的本地 TTF、OTF、TTC 字体。换图前请先导出 JSON。换图仅保留已选字体和字面序号，清空或载入示例会恢复默认字体。

## 安装批处理工具

从[发行页](https://github.com/kekemao00/mosaic-text-recovery/releases/tag/v1.1.0)下载 ZIP 和同名 `.sha256` 文件，核对后解压并进入 `mosaic-text-recovery`。也可克隆 `git clone --branch v1.1.0 --depth 1 https://github.com/kekemao00/mosaic-text-recovery.git`。

通用引擎需要 Python 3.10+、Pillow 和 Node.js 22+。已附带编译好的 WebAssembly 模块和 Noto Sans SC 字体，无需 npm 安装或本地 C++ 编译。仅定位网格用 `--mode scan`，只需 Python 和 Pillow。

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/recover.py examples/input -o output/demo --config examples/review.json --engine portable --jobs 2
Start-Process .\output\demo\index.html
```

**Linux 与 macOS**

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/recover.py examples/input -o output/demo --config examples/review.json --engine portable --jobs 2
```

用浏览器打开 `output/demo/index.html`。下文用 `python` 表示安装依赖的解释器，在 PowerShell 中可继续使用 `.\.venv\Scripts\python.exe`。示例输入和[复核配置](examples/review.json)全部由程序合成，亦可查看 [CoreText 版示例报告](references/report.png)。

默认 `--engine auto` 在安装了 Xcode 命令行工具的 Mac 上优先使用 CoreText，其他环境走通用引擎。CoreText 默认使用苹方简体常规体，单独使用时不依赖 Node.js。用 `--font-file "本机字体.ttc" --font-index 0` 自动切换通用引擎。跨设备对照时请使用同一图片、字体文件、字面序号、候选与引擎。

## 处理自己的图片

优先保留原始 PNG 的尺寸和边缘。下例假定输入目录为 `./原图`。建议将真实素材和报告放在仓库之外，并用实际路径替换示例路径。

```sh
python scripts/recover.py "./原图" -o "./output/search" --recursive --jobs 2 --resume
```

1. 看汇总中的失败、未检出和定位区域。打开单图页，检查是否漏行或把两行合并。只需定位时加 `--mode scan`。
2. 复制本次命令输出的 `review-template*.json` 到 `output/review.json`。保留原图指纹，按区域填写 `candidates`。尽量每次只改一处，加入合理的对照句。没有可靠线索的地方可以留空。
3. 运行下方命令。对比每个候选在同一版式和各自最佳版式下的误差。排名接近、拟合较差或只有一个候选时，保留未知。

```sh
python scripts/recover.py "./原图" -o "./output/verify" --mode verify \
  --config "./output/review.json" --recursive --jobs 2 --resume
```

| 需要查看的内容 | 输出 |
| --- | --- |
| 整批结果、逐图差异和可展开的候选 | `index.html` 与 `items/*/report.html` |
| 文件状态、错误和续跑记录 | `summary.csv`、`summary.jsonl` |
| 逐行检索线索、给定候选及排名 | `regions.jsonl` |
| 原始采样值、版式、各项误差与计算环境 | `items/*/result.json` |

更多用法见[批量使用指南](references/workflow.md)，包括手工框选、字号校准、重复词、行业词表、缓存规则和错误处理。

## 作为 Codex 技能使用

命令行可以独立运行。若要在 Codex 中复用工作流，可将解压得到的整个 `mosaic-text-recovery` 目录放到 `~/.codex/skills/` 下，保留根目录的 [SKILL.md](SKILL.md)。请在最终目录创建虚拟环境并安装依赖。已有同名技能时先核对本地改动，避免直接覆盖。打开新会话后可用下列提示。

> 用 $mosaic-text-recovery 批量复核指定目录的截图。先做独立检索，再逐行比较候选，区分能支持的读法和仍未知的位置，生成本地报告。

CLI 读取本机文件，分析过程无需联网。使用助手时，传给助手的图片、文字和工具输出按所在环境的数据设置处理。对保密材料可只运行本地命令。报告包含文件名、候选和色块，也需要妥善保管。

## 验证与局限

```sh
python scripts/selftest.py --engine portable
python scripts/selftest.py --engine portable --fixtures
```

第一条用 Pillow 按随包 Noto 字体生成明文。第二条用预先绘制的苹方明文重建色块。macOS 还可执行 `python scripts/selftest.py --engine coretext --fixtures`。加 `--out ./首次验收` 在新目录保留样本与结果。

| 合成明文 → 复核引擎 | 网格定位 | 四选一首位命中 | 未提供候选时整句首位命中 | 无网格误检 |
| --- | ---: | ---: | ---: | ---: |
| Noto Sans SC → 通用 Noto Sans SC | 12/12 | 12/12 | 6/12 | 0/4 |
| 苹方 → 通用 Noto Sans SC | 12/12 | 12/12 | 0/12 | 0/4 |
| 苹方 → macOS CoreText 苹方 | 12/12 | 11/12 | 2/12 | 0/4 |

四选一的每组都含原句，候选顺序已打乱。无提示时要求首位自动拼接与整句逐字一致。缩放、字体差异、半角字符、换行都会改变排名。**这组小样本只用于回归测试，不能外推成真实截图的准确率。** 更多判读规则见[判读与验证](references/evidence.md)。

## 参与与许可

- [贡献与构建指南](CONTRIBUTING.md) · [隐私与安全](SECURITY.md) · [版本记录](CHANGELOG.md)
- 原创内容采用 [MIT](LICENSE)。随包字体按 SIL OFL 1.1 分发。词典、JSON 解析器、FreeType、zlib 和编译运行库等分别保留[第三方许可及来源](THIRD_PARTY.md)。
