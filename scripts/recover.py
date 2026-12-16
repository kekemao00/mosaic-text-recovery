#!/usr/bin/env python3
"""本机规则马赛克文字复核入口。一个批次只编译一次，每个工作线程复用一个原生进程。"""

import sys

sys.dont_write_bytecode = True
import argparse
import fcntl
import hashlib
import io
import json
import logging
import os
import platform
import select
import subprocess
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    import PIL
    from PIL import Image, ImageOps
except ImportError:
    raise SystemExit("当前 Python 缺少 Pillow，请在独立虚拟环境安装 Pillow 再运行。") from None

from detect import detect
from reports import csv_text, detail, index_page
from settings import engine_options, get_config, judge, merge_options, validate

HERE = Path(__file__).resolve().parent
LEXICON = HERE.parent / "assets" / "jieba.txt"
EXTENSIONS = {".png", ".bmp", ".tif", ".tiff", ".jpg", ".jpeg", ".webp"}
MARKER = ".mosaic-reports-v1"
VERSION = "1.0.0"


def dump(v, indent=None):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=indent)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path, text):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(text)
            out.flush()
            os.replace(temp, path)
        finally:
            if temp.exists():
                temp.unlink()


def open_out(path):
    path.mkdir(parents=True, exist_ok=True)
    marker = path / MARKER
    if not marker.exists() and any(path.iterdir()):
        raise ValueError("请使用新的输出目录，已有其他内容的目录不会被改写")
    if marker.is_symlink() or (path / "items").is_symlink():
        raise ValueError("输出目录包含重定向，已停止写入")
    lock = marker.open("a+")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise ValueError("另一个批次正在使用这个输出目录") from None
    (path / "items").mkdir(exist_ok=True)
    return lock


def inputs(path, out, recursive):
    if path.is_file():
        if path.is_relative_to(out):
            raise ValueError("请将输出目录设在输入文件所在目录之外或使用新的子目录")
        return [(path.name, path)]
    if not path.is_dir():
        raise ValueError("输入路径不存在")
    if path == out or path.is_relative_to(out):
        raise ValueError("输出目录不能与输入目录相同或包含输入目录")
    rows = []
    for folder, dirs, files in os.walk(path, followlinks=False):
        folder = Path(folder)
        dirs[:] = sorted(
            d
            for d in dirs
            if recursive
            and not d.startswith(".")
            and (folder / d) != out
            and not (folder / d / MARKER).exists()
        )
        for name in files:
            fp = folder / name
            if (
                fp.suffix.lower() in EXTENSIONS
                and not name.startswith(".")
                and not fp.is_symlink()
                and fp.is_file()
            ):
                rows.append((fp.relative_to(path).as_posix(), fp))
    if not rows:
        raise ValueError("没有找到支持的图片。要扫描子目录请使用 --recursive")
    return sorted(rows)


def compile_engine(path):
    if sys.platform != "darwin" or not Path("/usr/bin/clang++").exists():
        raise RuntimeError("文字计算需要 macOS 和 Xcode 命令行工具。可先用 --mode scan 检查网格")
    command = [
        "/usr/bin/clang++",
        "-std=c++17",
        "-O3",
        "-fobjc-arc",
        "-framework",
        "Foundation",
        "-framework",
        "CoreText",
        "-framework",
        "CoreGraphics",
        str(HERE / "engine.mm"),
        "-o",
        str(path),
    ]
    r = subprocess.run(command, check=False, capture_output=True, text=True, timeout=150, cwd=path.parent)
    if r.returncode:
        raise RuntimeError("编译排版引擎失败\n" + r.stderr[:1700])


class Engines:
    def __init__(self, path, lexicon):
        self.command = [str(path), str(lexicon)]
        self.build_lock = threading.Lock()
        self.build_error = None
        self.local = threading.local()
        self.all = []

    @staticmethod
    def stop(p):
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        p.stdin.close()
        p.stdout.close()

    def request(self, region):
        # 断点续跑全命中或全部图片被拒绝时，无需启动编译器。
        with self.build_lock:
            if self.build_error:
                raise RuntimeError(self.build_error)
            if not Path(self.command[0]).is_file():
                try:
                    compile_engine(Path(self.command[0]))
                except Exception as exc:
                    self.build_error = str(exc)
                    raise
        p = getattr(self.local, "proc", None)
        if p is None or p.poll() is not None:
            p = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=Path(self.command[0]).parent,
            )
            self.all.append(p)
            self.local.proc = p
        try:
            p.stdin.write((dump(region) + "\n").encode("utf-8"))
            p.stdin.flush()
            if not select.select([p.stdout], [], [], 120)[0]:
                raise TimeoutError("单行计算超过 120 秒，请拆分候选或减小区域")
            data = p.stdout.readline()
            if not data:
                raise RuntimeError("排版引擎意外退出，将为下一行重启")
            result = json.loads(data)
        except Exception:
            self.stop(p)
            self.local.proc = None
            raise
        if result.get("error"):
            raise ValueError(result["error"])
        return result

    def close(self):
        for p in self.all:
            self.stop(p)


def fingerprint(args):
    source = hashlib.sha256()
    for path in sorted(HERE.iterdir()):
        if path.suffix in {".py", ".mm", ".hpp"}:
            source.update(path.name.encode() + b"\0" + path.read_bytes())
    if args.mode != "scan" and (not args.lexicon.is_file() or args.lexicon.stat().st_size > 64 * 1024**2):
        raise ValueError("词典不存在或超过 64 MiB")
    return {
        "version": VERSION,
        "mode": args.mode,
        "code_sha256": source.hexdigest(),
        "lexicon_sha256": sha(args.lexicon.read_bytes()) if args.mode != "scan" else None,
        "system": platform.mac_ver()[0] or platform.system(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "pillow": PIL.__version__,
    }


def read_image(data):
    with Image.open(io.BytesIO(data)) as src:
        if src.width * src.height > 25_000_000 or max(src.size) > 65535:
            raise ValueError("图片过大，请在不缩放的前提下裁成小于 2500 万像素的分片")
        if getattr(src, "n_frames", 1) != 1:
            raise ValueError("请先选取单帧或单页")
        im = ImageOps.exif_transpose(src)
        if "A" in im.getbands() or "transparency" in im.info:
            layer = im.convert("RGBA")
            im = Image.new("RGB", layer.size, "white")
            im.paste(layer, mask=layer.getchannel("A"))
        return im.convert("L"), src.format


def plan_for(r):
    if r.get("error") or not r.get("regions"):
        return None
    regions = []
    for part in r["regions"]:
        options = part.get("options", {})
        regions.append(
            {k: v for k, v in options.items() if k != "blind"}
            | {k: part[k] for k in ("box", "block", "bg", "fg")}
            | {"candidates": options.get("candidates", []), "tests": options.get("tests", [])}
        )
    return {"source_sha256": r["sha256"], "regions": regions}


def process(entry, args, defaults, files, env, engines):
    rel, fp = entry
    key = args.mode + "-" + sha(rel.encode())[:20]
    folder = args.out / "items" / key
    if folder.is_symlink():
        raise ValueError("拒绝写入重定向的单项目录")
    folder.mkdir(exist_ok=True)
    result_path = folder / "result.json"
    r = {"source": rel, "id": key, "regions": [], "runtime": env, "warnings": []}
    try:
        if fp.stat().st_size > 80 * 1024**2:
            raise ValueError("单文件超过 80 MiB")
        data = fp.read_bytes()
        r["sha256"] = sha(data)
        if not isinstance(files.get(rel, {}), dict):
            raise TypeError("该文件的配置需为对象")
        cfg = merge_options(defaults, files.get(rel, {}))
        validate(cfg)
        if "source_sha256" in cfg and cfg["source_sha256"] != r["sha256"]:
            raise ValueError("图片内容已变化，拒绝套用旧区域。请重新扫描")
        r["fingerprint"] = sha(dump([rel, r["sha256"], cfg, env]).encode())
        if args.resume and result_path.is_file() and not result_path.is_symlink():
            try:
                raw = result_path.read_bytes()
                old = json.loads(raw)
                if (
                    old.get("fingerprint") == r["fingerprint"]
                    and not old.get("failed")
                    and (folder / "result.sha256").read_text().strip() == sha(raw)
                ):
                    atomic(folder / "report.html", detail(old))
                    return summary(old, True), plan_for(old)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
        im, fmt = read_image(data)
        r["size"] = list(im.size)
        r["format"] = fmt
        if fmt in ("JPEG", "WEBP"):
            r["warnings"].append("若经过有损压缩，色块边界和残差可能失真，请优先使用无缩放的 PNG 原图")
        parts = detect(im, cfg)
        if len(parts) > 500:
            raise ValueError("检测区域超过 500 个，请分图核对")
        for part, settings in parts:
            try:
                part["options"] = engine_options(part, cfg, settings, args.mode)
                if (
                    args.mode != "scan"
                    and not part["reasons"]
                    and (args.mode == "search" or part["options"]["candidates"])
                ):
                    part.update(engines.request(part))
            except (OSError, RuntimeError, ValueError, TypeError, subprocess.SubprocessError) as exc:
                part["error"] = str(exc) or exc.__class__.__name__
            part["status"], part["label"] = judge(part, args.mode)
            r["regions"].append(part)
        if not parts:
            r["warnings"].append("未检测到足够平整的规则网格。可手动框选，纯色遮盖或模糊无法据此辨认")
    except (Image.UnidentifiedImageError, Image.DecompressionBombError):
        r["error"] = "无法解码图片，文件可能已损坏、尺寸过大或格式不受支持"
    except Exception as exc:
        # 各解码器可能抛出不同类型的异常。保留调试信息，并让其余图片继续处理。
        logging.getLogger(__name__).debug("单图处理失败", exc_info=True)
        r["error"] = str(exc) or exc.__class__.__name__
    r["failed"] = bool(r.get("error") or any(p.get("error") for p in r["regions"]))
    report = detail(r)
    text = dump(r, indent=2) + "\n"
    atomic(result_path, text)
    atomic(folder / "result.sha256", sha(text.encode()) + "\n")
    atomic(folder / "report.html", report)
    return summary(r, False), plan_for(r)


def summary(r, cached):
    labels = Counter(p["label"] for p in r["regions"])
    state = "处理失败" if r.get("error") else "、".join(f"{k} × {v}" for k, v in labels.items()) or "未检出"
    errors = [p["error"] for p in r["regions"] if p.get("error")]
    regions = []
    for index, part in enumerate(r["regions"], 1):
        info = {
            "source": r["source"],
            "region": index,
            "box": part["box"],
            "block": part["block"],
            "state": part["label"],
            "reasons": part["reasons"],
            "error": part.get("error"),
            "detail": "items/" + r["id"] + "/result.json",
        }
        if "verification" in part:
            v = part["verification"]
            info["given"] = [
                {
                    "text": c["text"],
                    "loss": c["shared"]["loss"],
                    "mae": c["shared"]["mae"],
                    "wins": c["wins"] if len(v["candidates"]) > 1 else None,
                }
                for c in v["candidates"]
            ]
            info["trials"] = v["trials"]
            info["tests"] = [
                {
                    "word": t["word"],
                    "starts": t["starts"],
                    "tested": t["tested"],
                    "ranks": [a["rank"] for a in t["results"]],
                }
                for t in part.get("tests", [])
            ]
        blind = part.get("blind", {})
        if blind.get("phrases"):
            info["blind_length"] = blind["length"]
            info["blind_clues"] = [c["text"] for c in blind["phrases"][:3]]
            info["terms"] = {
                str(w["at"]): [m["text"] for m in w["ranked"][:3]]
                for w in blind["windows"]
                if w["length"] == 2
            }
        regions.append(info)
    return {
        "source": r["source"],
        "sha256": r.get("sha256", ""),
        "count": len(r["regions"]),
        "regions": regions,
        "state": state,
        "failed": r["failed"],
        "cached": cached,
        "path": "items/" + r["id"] + "/report.html",
        "error": r.get("error") or " · ".join(errors),
        "statuses": [p["status"] for p in r["regions"]],
    }


def run(args):
    defaults, files = get_config(args.config, args.candidates)
    entries = inputs(args.source, args.out, args.recursive)
    env = fingerprint(args)
    unknown = set(files) - {rel for rel, _ in entries}
    if unknown:
        print(f"提示：配置中有 {len(unknown)} 个文件不在本次输入内", file=sys.stderr)
    if files and len(unknown) == len(files) and not defaults:
        raise ValueError("配置中的文件名均未匹配输入。请使用相对于输入目录的文件名")
    summaries, plans = [], {}
    with open_out(args.out), tempfile.TemporaryDirectory(prefix="mosaic-") as temp:
        exe = Path(temp) / "mosaic"
        engines = Engines(exe, args.lexicon)
        try:
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:

                def worker(entry):
                    return process(entry, args, defaults, files, env, engines)

                for row, plan in pool.map(worker, entries):
                    summaries.append(row)
                    if plan is not None:
                        plans[row["source"]] = plan
                    print(
                        f"[{len(summaries)}/{len(entries)}] {row['source']}  {row['state']}"
                        + ("  已复用" if row["cached"] else ""),
                        flush=True,
                    )
                    if row["error"]:
                        print("  " + row["error"], file=sys.stderr)
        finally:
            engines.close()
        plan_name = "review-template.json"
        draft = dump({"files": plans}, indent=2) + "\n"
        # 保留可能已经由人工补写的配置，不覆盖旧草稿。
        suffix = 0
        while (args.out / plan_name).exists() and (args.out / plan_name).read_bytes() != draft.encode():
            suffix += 1
            plan_name = f"review-template-{suffix}.json"
        if not (args.out / plan_name).exists():
            atomic(args.out / plan_name, draft)
        atomic(
            args.out / "regions.jsonl",
            "".join(dump(item) + "\n" for row in summaries for item in row.pop("regions")),
        )
        atomic(args.out / "summary.jsonl", "".join(dump(s) + "\n" for s in summaries))
        atomic(args.out / "summary.csv", csv_text(summaries))
        atomic(args.out / "index.html", index_page(summaries, plan_name, args.mode))
        print(f"报告 {args.out / 'index.html'}\n复核配置 {args.out / plan_name}")
    return int(any(row["failed"] for row in summaries))


def cli():
    parser = argparse.ArgumentParser(description="离线检测截图的规则色块，检索中文词组并复核候选。")
    parser.add_argument("--version", action="version", version=f"mosaic-text-recovery {VERSION}")
    parser.add_argument("source", type=Path, help="单张图片或图片目录")
    parser.add_argument("-o", "--out", type=Path, required=True, help="本批报告目录")
    parser.add_argument(
        "--mode",
        choices=("scan", "search", "verify"),
        default="search",
        help="只定位、独立搜词并复核、仅复核指定句子，默认 search",
    )
    parser.add_argument("--config", type=Path, help="按相对文件名指定的 UTF-8 JSON")
    parser.add_argument("--candidates", type=Path, help="全批共用的候选句，一行一句")
    parser.add_argument("--lexicon", type=Path, default=LEXICON, help="替换默认词表，UTF-8 词语与可选词频")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1, help="并行进程数，默认 1")
    parser.add_argument("--recursive", action="store_true", help="包含子目录，跳过符号链接和报告")
    parser.add_argument("--resume", action="store_true", help="按图片、配置、引擎、环境和词典指纹续跑")
    args = parser.parse_args()
    for k in ("out", "source", "config", "candidates", "lexicon"):
        if getattr(args, k) is not None:
            setattr(args, k, getattr(args, k).expanduser().resolve())
    os.umask(0o077)
    try:
        return run(args)
    except (OSError, RuntimeError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"无法启动或保存本批报告。{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(cli())
