#!/usr/bin/env python3
"""从干净的提交生成桌面源码包和浏览器单文件，分别写入校验文件。"""

import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
NAME = "mosaic-text-recovery"


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def build():
    commit = git("rev-parse", "HEAD").decode().strip()
    if git("diff", "--name-only", commit, "--"):
        raise SystemExit("请先检查已修改的跟踪文件，再从干净的提交打包。")
    source = git("show", f"{commit}:scripts/recover.py").decode()
    version = re.search(r'^VERSION = "([\d.]+)"', source, re.MULTILINE)[1]
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    archive = dist / f"{NAME}-{version}.zip"
    offline = dist / f"{NAME}-{version}.html"
    git("archive", "--format=zip", f"--prefix={NAME}/", "-o", str(archive), commit)
    with tempfile.TemporaryDirectory(prefix="mosaic-package-") as folder, ZipFile(archive) as bundle:
        if corrupt := bundle.testzip():
            raise ValueError(f"压缩包损坏，首个错误文件为 {corrupt}")
        bundle.extractall(folder)
        subprocess.run(
            [sys.executable, "tools/build_web.py", "-o", str(offline)], cwd=Path(folder) / NAME, check=True
        )
    for path in (archive, offline):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        item = f"{digest}  {path.name}\n"
        path.with_name(path.name + ".sha256").write_bytes(item.encode())
        print(item, end="")


if __name__ == "__main__":
    build()
