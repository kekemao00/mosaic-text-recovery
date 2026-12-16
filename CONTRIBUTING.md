# 参与开发

## 报告问题

尽量从 [examples](examples) 里的两张合成图开始复现。请提供版本号、macOS 版本、处理器架构、Python 和 Pillow 版本、可复现命令、预期与实际结果。涉及误判时，说明比较的是网格、独立检索还是给定候选，并附合成图的已知原文。

不要上传真实聊天、头像、第三方文字、私有词库、整份报告或本机路径。安全问题请按[安全说明](SECURITY.md)私下报告。

## 本地验证

在 macOS 上按 [README](README.md) 安装命令行工具和 Python 依赖。进入项目并激活虚拟环境，执行以下检查。

```sh
xcrun clang++ -std=c++17 -fobjc-arc -Wall -Wextra -Werror -fsyntax-only scripts/engine.mm
python -m unittest discover -s tests -v
python scripts/selftest.py
```

命令行测试会在临时目录运行，检查词典和样本的指纹、错误隔离、输出保护、缓存重算、报告转义以及盲搜与给定候选的独立性。合成回归默认通过 Pillow 绘制输入，使用 CoreText 比较候选。与 CI 对照时运行 `python scripts/selftest.py --fixtures`。持续集成从 [12 张固定合成明文](tests/fixtures) 重建输入，消除各系统字体文件路径和版本对样本生成的影响。需要检查失败样本时加 `--out` 并指定一个未占用的目录。

## 修改路径

| 目标 | 入口 |
| --- | --- |
| 检测规则网格、提取灰度与边缘 | [detect.py](scripts/detect.py) |
| 配置校验、候选分级 | [settings.py](scripts/settings.py) |
| 字形渲染、版式拟合、整句误差 | [engine.mm](scripts/engine.mm) |
| 词表、逐位检索、重复词替换 | [search.hpp](scripts/search.hpp) |
| 输入输出、并行、缓存、报告 | [recover.py](scripts/recover.py) 和 [reports.py](scripts/reports.py) |

提交前请检查暂存文件清单，补充最小复现或回归测试。算法修改需列出对照条件、改动前后的命中数与误判数，尤其说明退步样本。不要用候选答案影响独立检索。调整输出字段、参数或依赖时，请同步更新使用指南。提交的原创内容按本项目 MIT 许可分发，第三方材料需说明来源与许可。

## 生成发行包

维护者在 Git 仓库中更新 `scripts/recover.py` 的 `VERSION`、版本记录和 README 的下载示例，提交后执行 `sh tools/package.sh`。脚本从 `HEAD` 创建带顶层目录的 ZIP 及 SHA-256 文件，存入 `dist/`。请核对 `git ls-files`，在空目录解压并运行自测。正式版本使用对应的 `v主版本.次版本.修订号` 标签，上传已验证的两个文件。
