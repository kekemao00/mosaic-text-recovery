# 参与开发

## 复现问题

优先用 [examples](examples) 的合成图。请提供版本、操作系统、引擎和字体、复现步骤、预期和实际结果。命令行请附 Python、Pillow 和 Node.js 版本，网页版请附浏览器和窗口尺寸。涉及误判时，请区分网格、独立搜词和指定候选三种结果。

不要上传真实聊天、头像、私有词库、整份报告或本机路径。安全问题按[安全说明](SECURITY.md)私下报告。

## 构建和验证

按 [README](README.md) 安装 Python 依赖和 Node.js 22+。普通用户和运行测试的贡献者可以直接使用仓库自带的通用模块。修改 C++ 计算逻辑后，使用 Emscripten SDK 7.0.5 重新构建。首次编译会获取 FreeType、zlib 和编译缓存。Windows 可在 WSL 中执行构建脚本。

```sh
sh tools/build_wasm.sh
python -m unittest discover -s tests -v
python scripts/selftest.py --engine portable
python scripts/selftest.py --engine portable --fixtures
python tools/build_web.py
```

在 macOS 额外保留 CoreText 回归。自测使用 `--out` 加一个新目录可保留数据。

```sh
xcrun clang++ -std=c++17 -fobjc-arc -Wall -Wextra -Werror -fsyntax-only scripts/engine.mm
python scripts/selftest.py --engine coretext --fixtures
```

浏览器验收需要单独安装测试依赖。先生成 `dist/index.html`，再在无网络的浏览器上下文检查桌面和手机尺寸、示例复核、独立搜词、手动区域及导出。将下方的 `chromium` 替换成 `webkit` 或 `firefox` 可更换内核。

```sh
python -m pip install playwright==1.66.0
python -m playwright install chromium
python tools/check_web.py dist/index.html --browser chromium
```

## 修改路径

| 目标 | 入口 |
| --- | --- |
| 定位、灰度与边缘 | [Python](scripts/detect.py)、[浏览器](web/grid.js)、[一致性回归](tests/test_grid.py) |
| 字形与排版 | [共享核心](scripts/engine.hpp)、[CoreText](scripts/coretext.hpp)、[FreeType](scripts/freetype.hpp) |
| 词表、逐位检索、重复词替换 | [search.hpp](scripts/search.hpp) |
| 进程通信和离线报告 | [recover.py](scripts/recover.py)、[worker.cjs](scripts/worker.cjs)、[reports.py](scripts/reports.py) |
| 浏览器交互与后台计算 | [app.js](web/app.js)、[worker.js](web/worker.js)、[单文件打包](tools/build_web.py) |
| 参数校验、结果分级和说明 | [settings.py](scripts/settings.py)、[report.js](web/report.js)、[判读规则](references/evidence.md) |

算法修改需列出同条件下的命中数、误判数和退步样本。保留独立搜词与给定候选的隔离。请同步更新文档并排除私人测试材料，提交的原创内容按 MIT 许可分发。引入第三方材料须说明来源与许可。

## 生成发行物

1. 更新 [版本号](scripts/recover.py)、[版本记录](CHANGELOG.md)及 README 链接。核对 `git ls-files`，包括预编译模块、示例和[第三方声明](THIRD_PARTY.md)。
2. 从干净提交执行 `python tools/package.py`。脚本按同一个提交生成带顶层目录的 ZIP 和可独立打开的 HTML，分别写入 SHA-256 文件。未跟踪的图片、缓存、配置和报告不参与打包。
3. 在空目录解压、校验并重跑自测。使用同一提交的版本标签和经过测试的四个文件。Pages 分支根目录使用发行版 HTML 的逐字节副本作为 `index.html`，另附空的 `.nojekyll`。上线后核对公开页面、下载文件的摘要及离线复核。
