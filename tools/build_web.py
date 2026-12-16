#!/usr/bin/env python3
"""从固定的资源清单生成完全离线的单文件网页，不读取用户素材或报告目录。"""

import argparse
import base64
import gzip
import hashlib
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def b64(data):
    return base64.b64encode(data).decode("ascii")


def packed(name):
    return b64(gzip.compress((ROOT / name).read_bytes(), compresslevel=9, mtime=0))


def build():
    version = re.search(r'^VERSION = "([\d.]+)"', read("scripts/recover.py"), re.MULTILINE)[1]
    review = json.loads(read("examples/review.json"))["files"]["weather.png"]
    demo = {
        "version": version,
        "png": b64((ROOT / "web/demo.png").read_bytes()),
        "candidates": review["candidates"],
        "word": review["tests"][0]["word"],
    }
    licenses = [
        "LICENSE",
        "assets/jieba-LICENSE.txt",
        "assets/NotoSansSC-LICENSE.txt",
        "scripts/vendor/json-LICENSE.txt",
        "scripts/wasm/FreeType-LICENSE.txt",
        "scripts/wasm/zlib-LICENSE.txt",
        "scripts/wasm/Emscripten-LICENSE.txt",
        "scripts/wasm/libcxx-LICENSE.txt",
        "scripts/wasm/musl-LICENSE.txt",
    ]
    notices = [
        (
            "Portions of this software are copyright © 2026 The FreeType Project "
            "(https://freetype.org). All rights reserved."
        )
    ]
    notices.extend(name + "\n\n" + read(name) for name in licenses)
    app = '"use strict";\n' + read("web/report.js") + "\n" + read("web/app.js")
    worker = "\n".join(read(x) for x in ("web/grid.js", "scripts/wasm/mosaic.js", "web/worker.js"))
    if "</script" in (app + worker).lower():
        raise ValueError("脚本包含 HTML 结束标签，无法安全内嵌")
    parts = {
        "VERSION": version,
        "STYLE": read("web/style.css"),
        "APP": app,
        "HASH": b64(hashlib.sha256(app.encode()).digest()),
        "WORKER": worker,
        "DEMO": json.dumps(demo, ensure_ascii=False).replace("<", "\\u003c"),
        "WASM": packed("scripts/wasm/mosaic.wasm"),
        "FONT": packed("assets/NotoSansSC-Regular.otf"),
        "DICT": packed("assets/jieba.txt"),
        "NOTICES": html.escape("\n\n".join(notices)),
    }
    return re.sub(r"@@([A-Z]+)@@", lambda m: parts[m[1]], read("web/page.html")).encode()


if __name__ == "__main__":
    # Windows 在管道中可能使用不支持中文的系统代码页。
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description="将浏览器版及全部资源打包为单个离线 HTML")
    parser.add_argument("-o", "--out", type=Path, default=ROOT / "dist" / "index.html")
    args = parser.parse_args()
    args.out.parent.mkdir(exist_ok=True, parents=True)
    data = build()
    args.out.write_bytes(data)
    print(args.out, len(data), "字节", hashlib.sha256(data).hexdigest())
