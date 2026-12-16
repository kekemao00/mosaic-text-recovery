#!/bin/sh
# 从已提交的树打包，避免把未跟踪图片、旧报告或本机虚拟环境混进发行包。
set -eu
cd "$(dirname "$0")/.."
git diff --quiet HEAD -- || { echo "请先检查已修改的跟踪文件，再从干净的提交打包。" >&2; exit 1; }
version=$(git show HEAD:scripts/recover.py | sed -n 's/^VERSION = "\([0-9][0-9.]*\)"$/\1/p')
test -n "$version" || { echo "未找到版本号。" >&2; exit 1; }
name="mosaic-text-recovery-$version.zip"
mkdir -p dist
git archive --format=zip --prefix=mosaic-text-recovery/ -o "dist/$name" HEAD
cd dist
unzip -tq "$name"
shasum -a 256 "$name" > "$name.sha256"
cat "$name.sha256"
