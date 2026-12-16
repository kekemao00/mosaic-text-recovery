#!/bin/sh
# 兼容旧命令，Windows 可直接运行 python tools/package.py。
set -eu
cd "$(dirname "$0")/.."
exec python3 tools/package.py
