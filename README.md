# Mosaic Text Recovery · 马赛克文字复核

[![macOS 回归测试](https://github.com/kekemao00/mosaic-text-recovery/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/kekemao00/mosaic-text-recovery/actions/workflows/ci.yml)
[正式版与校验文件](https://github.com/kekemao00/mosaic-text-recovery/releases/latest) · [批量使用指南](references/workflow.md) · [原理与判读](references/evidence.md) · [MIT](LICENSE)

在 macOS 本地比较中文截图里的规则方块马赛克与几种可能的读法。工具按原图网格重新渲染每句候选，显示逐块差异和排版微调后的排名。也可以先不给候选，按字位检索一至四字的词组。

**最适合回答“哪种读法更符合这张图？”** 方块均值会丢失笔画，不同句子可能产生相近的结果。纯色覆盖、失焦模糊、强压缩或缩放后的网格通常无法可靠判断。请只处理你有权分析的材料。

![合成样本的本地报告，四个候选按误差排序，上方逐块展示取样、模拟和差异](references/report.png)

## 跑通两个例子

准备 macOS、Python 3.10 或更高版本、Xcode 命令行工具和系统苹方简体常规体。用 `xcrun --find clang++` 检查编译器，缺少时运行 `xcode-select --install`，完成安装后再继续。Python 依赖只有 Pillow。词典已随包提供。

从 [v1.0.0](https://github.com/kekemao00/mosaic-text-recovery/releases/tag/v1.0.0) 下载 `mosaic-text-recovery-1.0.0.zip` 及同名 `.sha256` 文件。在存放两份文件的目录执行以下命令，确保解压目标尚不存在。

```sh
shasum -a 256 -c mosaic-text-recovery-1.0.0.zip.sha256 &&
  unzip -q mosaic-text-recovery-1.0.0.zip &&
  cd mosaic-text-recovery
```

也可以直接克隆源码。两种方式任选一种。

```sh
git clone --branch v1.0.0 --depth 1 https://github.com/kekemao00/mosaic-text-recovery.git
cd mosaic-text-recovery
```

在项目目录安装依赖并运行合成示例。首次计算会临时编译本地引擎。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/recover.py examples/input -o output/demo --config examples/review.json --jobs 2
open output/demo/index.html
```

点开文件名查看每个区域。两张图均由 [自测脚本](scripts/selftest.py) 合成，可核对[候选配置](examples/review.json)。以下是发布时一次本机运行的结果。

| 输入 | 合成前的文字 | 如何读报告 |
| --- | --- | --- |
| [weather.png](examples/input/weather.png) | 今天有风明天有风 | 正确候选在 7 种版式下均领先。在下方的重复词检验中查看两处“有风”分别替换与同时替换的排名。 |
| [weekend.png](examples/input/weekend.png) | 周末一起爬山 | “明天一起爬山”排在第一，却只在 7 次比较中领先 4 次。报告标记为“难区分”。正确答案排在第二。 |

## 处理自己的图片

优先保留原始 PNG 的尺寸和边缘。下例假定输入目录为 `./原图`。建议将真实素材和报告放在仓库之外，并用实际路径替换示例路径。

```sh
python scripts/recover.py "./原图" -o "./output/search" --recursive --jobs 2 --resume
open "./output/search/index.html"
```

1. 看汇总中的失败、未检出和定位区域。打开单图页，检查是否漏行或把两行合并。只需定位时加 `--mode scan`。
2. 复制本次命令输出的 `review-template*.json` 到 `output/review.json`。保留原图指纹，按区域填写 `candidates`。尽量每次只改一处，加入合理的对照句。没有可靠线索的地方可以留空。
3. 运行下方命令。对比每个候选在同一版式和各自最佳版式下的误差。排名接近、拟合较差或只有一个候选时，保留未知。

```sh
python scripts/recover.py "./原图" -o "./output/verify" --mode verify \
  --config "./output/review.json" --recursive --jobs 2 --resume
open "./output/verify/index.html"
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

在 Apple Silicon、macOS 26.6.2、Python 3.14.6 和 Pillow 12.3.0 上，运行 `python scripts/selftest.py --out ./首次验收` 得到下表。每次请用新目录。省略 `--out` 会在临时目录测试，结束后清理样本。加 `--fixtures` 可使用随包的 12 张合成明文重新生成马赛克和 4 张对照图。Pillow 无法直接读取苹方文件时会自动走这条路径，CoreText 仍需能使用苹方。

| 检查 | 结果 | 统计口径 |
| --- | ---: | --- |
| 网格定位 | 12 / 12 | 块宽、水平及垂直相位都匹配 |
| 四选一首位命中 | 11 / 12 | 每组都含正确答案，候选顺序打乱 |
| 标记“候选领先” | 10 / 12 | 另有一条难区分、一条拟合较差 |
| 无提示整句首位命中 | 2 / 12 | 自动拼接文本逐字等于合成前的文字 |
| 无网格对照误检 | 0 / 4 | 空白、明文、模糊和实心遮挡各一张 |

这些是固定小样本的回归数据，不能外推成真实截图的准确率。即使某句稳定领先，原话也可能根本没有出现在候选中。缩放、字体差异、半角字符和多行混杂都可能改变排名。详见[判读与验证](references/evidence.md)。

## 参与与许可

- [贡献指南](CONTRIBUTING.md) · [安全与隐私](SECURITY.md) · [版本记录](CHANGELOG.md)
- 本项目采用 [MIT 许可证](LICENSE)。随包的 [jieba 0.42.1 词典](https://pypi.org/project/jieba/0.42.1/) 保留[原作者的 MIT 声明](assets/jieba-LICENSE.txt)及[来源与校验值](references/evidence.md)。安装时单独获取 Pillow，系统字体由本机提供。
