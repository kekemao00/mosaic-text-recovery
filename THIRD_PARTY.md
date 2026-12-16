# 第三方材料与许可

项目原创代码和文档使用 [MIT](LICENSE)。以下材料按各自许可分发。离线 HTML 在“开源许可”中嵌入了相同的许可文本。系统字体及用户选择的文件不进入发行物。

| 材料 | 来源与用途 | 许可原文 |
| --- | --- | --- |
| jieba 0.42.1 | [PyPI 源码包](https://pypi.org/project/jieba/0.42.1/)中的词表，作为纯文本索引输入 | [MIT](assets/jieba-LICENSE.txt) |
| Noto Sans SC Regular 2.004 | [Noto CJK 简体中文分区 OTF](https://github.com/notofonts/noto-cjk/blob/Sans2.004/Sans/SubsetOTF/SC/NotoSansSC-Regular.otf)，保留原始文件及其中的版权信息 | [SIL OFL 1.1](assets/NotoSansSC-LICENSE.txt) |
| JSON for Modern C++ 3.12.0 | [单头文件](https://github.com/nlohmann/json/blob/v3.12.0/single_include/nlohmann/json.hpp)，用于解析已校验的计算请求 | [MIT](scripts/vendor/json-LICENSE.txt) |
| FreeType 2.14.3 | [官方源码](https://github.com/freetype/freetype/tree/VER-2-14-3)，通用引擎字形渲染 | [FreeType Project License](scripts/wasm/FreeType-LICENSE.txt) |
| zlib 1.4 | [官方源码](https://github.com/madler/zlib/tree/v1.4)，FreeType 构建依赖 | [zlib](scripts/wasm/zlib-LICENSE.txt) |
| Emscripten 7.0.5 | [编译工具及生成的运行时代码](https://github.com/emscripten-core/emscripten/tree/7.0.5) | [Emscripten](scripts/wasm/Emscripten-LICENSE.txt)、[LLVM libc++](scripts/wasm/libcxx-LICENSE.txt)、[musl](scripts/wasm/musl-LICENSE.txt) |

Portions of this software are copyright © 2026 The FreeType Project (https://freetype.org). All rights reserved.

## 可核对的原始文件

- 字体 SHA-256 为 `faa6c9df652116dde789d351359f3d7e5d2285a2b2a1f04a2d7244df706d5ea9`，上游 Git 对象为 `fc0fda9394367c16c1af7555a2ae4d5e2e6a6f02`。
- JSON 头文件 SHA-256 为 `aaf127c04cb31c406e5b04a63f1ae89369fccde6d8fa7cdda1ed4f32dfc5de63`。
- [词典来源与校验值](references/evidence.md#词典来源)列出原始源码包和所用词表的 SHA-256。FreeType、zlib 源码包使用上述 Emscripten 版本的端口定义校验 SHA-512。
- Python、Pillow、Node.js、Playwright 和开发工具由使用者或测试环境单独安装。项目不附带这些程序的安装包。
