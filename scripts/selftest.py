#!/usr/bin/env python3
"""独立用 Pillow 绘制、再取整块均值，测量定位、盲搜、候选复核和批处理行为。"""

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import mean

sys.dont_write_bytecode = True
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ENTRY = Path(__file__).resolve().with_name("recover.py")

# 首项只用作真值。先随机打乱候选，再将同一图片用于不带文字的独立搜索和带候选的复核。
CASES = [
    ("周末一起爬山", "周末一起登山", "明天一起爬山", "周末一起跑步"),
    ("楼下还有车位", "楼下还有座位", "楼下没有车位", "楼下还有空位"),
    ("这杯咖啡有点烫", "这杯咖啡有点苦", "那杯咖啡有点烫", "这杯牛奶有点烫"),
    ("请把灯关一下", "请把门关一下", "先把灯关一下", "请把灯开一下"),
    ("火车晚点十分钟", "火车晚点五分钟", "飞机晚点十分钟", "火车晚点两分钟"),
    ("我把文件发你了", "我把文件发他了", "我把地址发你了", "我把文件给你了"),
    ("今天有风明天有风", "今天有雨明天有雨", "今天有风明天有雨", "今天有雪明天有雪"),
    ("这本书还挺好看", "这本书真的好看", "那本书还挺好看", "这本书还挺有趣"),
    ("下午三点出门", "上午三点出门", "下午两点出门", "下午三点出发"),
    ("水果放在冰箱里", "水果放在桌子上", "苹果放在冰箱里", "水果放进冰箱里"),
    ("早餐吃完再走", "早餐吃完就走", "午餐吃完再走", "早餐吃了再走"),
    ("收到请回复一下", "收到请确认一下", "看到请回复一下", "收到后回复一下"),
]
SHAPES = [
    (14, 8, 0, 1),
    (17, 5, 2, 3),
    (19, 7, 5, 2),
    (23, 9, 8, 7),
    (12, 4, 2, 0),
    (21, 10, 3, 6),
    (24, 6, 1, 4),
    (28, 11, 7, 8),
    (15, 9, 2, 4),
    (18, 5, 1, 2),
    (26, 8, 3, 7),
    (32, 12, 10, 1),
]


def check(condition, msg):
    if not condition:
        raise RuntimeError(msg)


def findfont():
    paths = [Path("/System/Library/Fonts/PingFang.ttc")]
    paths += list(
        Path("/System/Library/AssetsV2").glob("com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc")
    )
    for path in paths:
        if not path.is_file():
            continue
        for idx in range(32):
            try:
                font = ImageFont.truetype(str(path), 16, index=idx)
            except OSError:
                break
            if font.getname() == ("PingFang SC", "Regular"):
                return str(path), idx
    return None


def sample(root, face):
    rng = random.Random(17481)
    config = {"files": {}}
    truth = {}
    for i, (variants, (sz, b, dx, dy)) in enumerate(zip(CASES, SHAPES, strict=True)):
        name = f"样本{i + 1:02d}.png"
        text = variants[0]
        bg, fg = [(238, 26), (255, 28), (39, 235), (247, 25)][i % 4]
        step = sz + (0, 0.25, 0.5, 0)[i % 4]
        # 固定样本只保存合成明文。取均值、加扰动和生成对照仍由当前环境独立完成。
        if face is None:
            path = ENTRY.parents[1] / "tests" / "fixtures" / f"{i + 1:02d}.png"
            with Image.open(path) as fixture:
                im = fixture.convert("L")
        else:
            im = Image.new("L", (round(step * len(text)) + 100, sz * 3 + 74), bg)
            font = ImageFont.truetype(face[0], sz, index=face[1])
            dr = ImageDraw.Draw(im)
            for n, ch in enumerate(text):
                dr.text((round(38.2 + n * step), sz + 34), ch, font=font, fill=fg, anchor="ls")
        dr = ImageDraw.Draw(im)
        if i == 1:
            im.save(root / "明文.png")
            im.filter(ImageFilter.GaussianBlur(3)).save(root / "模糊.png")
        for y in range(dy, im.height - b + 1, b):
            for x in range(dx, im.width - b + 1, b):
                tile = im.crop((x, y, x + b, y + b))
                level = round(mean(tile.tobytes()))
                if level != bg and i in (2, 7, 10):
                    level += rng.randint(-2, 2)
                dr.rectangle((x, y, x + b - 1, y + b - 1), fill=level)
        im.save(root / name)
        options = list(variants)
        rng.shuffle(options)
        cfg = {"candidates": options}
        if i == 6:
            cfg["tests"] = [{"text": text, "word": "有风"}]
        config["files"][name] = cfg
        truth[name] = (b, dx, dy, text)
    blank = Image.new("L", (244, 78), 248)
    blank.save(root / "空白.png")
    ImageDraw.Draw(blank).rectangle((12, 17, 219, 48), fill=0)
    blank.save(root / "遮挡.png")
    return config, truth


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def invoke(root, out, *extra, expected=0):
    proc = subprocess.run(
        [sys.executable, str(ENTRY), str(root), "-o", str(out), *extra],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        timeout=480,
        check=False,
    )
    check(proc.returncode == expected, f"批次返回 {proc.returncode}，期望 {expected}\n{proc.stdout}")
    summary = (out / "summary.jsonl").read_text(encoding="utf-8").splitlines()
    return {item["source"]: item for item in map(json.loads, summary)}


def test(folder, face, engine, font_path=None):
    root = folder / "输入"
    root.mkdir()
    cfg, truth = sample(root, face)
    conf = folder / "候选.json"
    conf.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    out = folder / "结果"
    args = ["--config", str(conf), "--jobs", "2", "--engine", engine]
    if font_path:
        args.extend(["--font-file", str(font_path), "--font-index", str(face[1])])
    summary = invoke(root, out, *args)
    check(len(summary) == len(truth) + 4 and truth.keys() <= summary.keys(), "合成输入数量不符")
    metrics = {
        "有标注单行": len(truth),
        "块宽与双轴相位一致": 0,
        "无提示拼接首位整句命中": 0,
        "四选一首位命中": 0,
        "标记候选领先": 0,
        "领先中错误": 0,
        "无网格样本": 0,
        "无网格误检": 0,
    }
    cases = {}
    for name, row in summary.items():
        data = read((out / row["path"]).with_name("result.json"))
        if name not in truth:
            metrics["无网格样本"] += 1
            metrics["无网格误检"] += int(row["count"] > 0)
            continue
        b, dx, dy, answer = truth[name]
        regions = data["regions"]
        matched = [r for r in regions if r["phase"] == [dx, dy] and r["block"] == b]
        metrics["块宽与双轴相位一致"] += int(len(matched) == 1 and len(regions) == 1)
        if not matched:
            cases[name] = {"状态": "定位未命中"}
            continue
        part = matched[0]
        blind = part.get("blind", {}).get("phrases", [])
        correct = bool(blind and blind[0]["text"] == answer)
        metrics["无提示拼接首位整句命中"] += int(correct)
        ranked = part["verification"]["candidates"]
        check(all(m["best_loss"] <= m["shared"]["loss"] for m in ranked), "单句最佳误差不能高于共用版式")
        order = [m["text"] for m in ranked]
        rank = order.index(answer) + 1
        metrics["四选一首位命中"] += int(rank == 1)
        metrics["标记候选领先"] += int(part["status"] == "review")
        metrics["领先中错误"] += int(part["status"] == "review" and rank != 1)
        cases[name] = {
            "真值": answer,
            "盲搜首位命中": correct,
            "给定候选排名": rank,
            "状态": part["label"],
        }
        if part.get("tests"):
            t = part["tests"][0]
            check(len(t["results"]) == 3 and t["tested"] > 100000, "双位置独立与联合替换未执行")
            cases[name]["替换排名"] = [a["rank"] for a in t["results"]]
    cached = invoke(root, out, *args, "--resume")
    check(len(cached) == len(summary) and all(s["cached"] for s in cached.values()), "完整续跑检查失败")
    # 切换为纯定位，验证单文件失败隔离、同名区分、模板保护和输入变化。
    tiny = folder / "边界"
    for sub in ("甲", "乙"):
        (tiny / sub).mkdir(parents=True)
        (tiny / sub / "同名.png").write_bytes((root / "样本02.png").read_bytes())
    (tiny / "坏图.png").write_bytes(b"not-a-png")
    boundary = folder / "边界结果"
    modes = ["--mode", "scan", "--recursive"]
    partial = invoke(tiny, boundary, *modes, expected=1)
    check(
        len(partial) == 3
        and len({s["path"] for s in partial.values()}) == 3
        and sum(s["failed"] for s in partial.values()) == 1,
        "失败隔离或同名处理异常",
    )
    plan = boundary / "review-template.json"
    old = read(plan)
    (tiny / "甲" / "同名.png").write_bytes((root / "样本05.png").read_bytes())
    changed = invoke(tiny, boundary, *modes, "--resume", expected=1)
    check(not changed["甲/同名.png"]["cached"] and changed["乙/同名.png"]["cached"], "输入变化未触发重算")
    check(read(plan) == old, "旧复核模板被覆盖")
    stale = invoke(tiny, folder / "旧配置", *modes, "--config", str(plan), expected=1)
    check("图片内容已变化" in stale["甲/同名.png"]["error"], "错误地复用了旧区域")
    result = {
        "引擎": data["runtime"]["engine"],
        "样本来源": "随包合成明文" if face is None else "本机字体绘制",
        "指标": metrics,
        "样本": cases,
        "批处理检查": "续跑、失败隔离、同名、输入变化与模板保护通过",
    }
    (folder / "验收.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("引擎", result["引擎"])
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    if engine == "portable" and not font_path:
        check(metrics["领先中错误"] == 0, "通用引擎在固定样本中出现错误领先")
    check(
        metrics["块宽与双轴相位一致"] >= 10 and metrics["四选一首位命中"] >= 9 and metrics["无网格误检"] == 0,
        "当前环境未通过合成回归门槛，请查看验收.json",
    )
    return result


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description="使用本地合成图片运行独立验收。")
    parser.add_argument("--out", type=Path, help="未使用的目录，指定后保留样本与结果")
    parser.add_argument("--engine", choices=("auto", "portable", "coretext"), default="auto")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--font", type=Path, help="本地绘制字体，通用引擎将使用相同字体")
    inputs.add_argument("--fixtures", action="store_true", help="使用随包合成明文重新生成测试图")
    parser.add_argument("--index", type=int, default=0, help="字体集合内的字面序号")
    args = parser.parse_args()
    os.umask(0o077)
    face = None
    font_path = None
    if args.engine == "auto":
        from recover import select_engine

        config = argparse.Namespace(engine="auto", mode="search", font_file=None, font_index=0)
        select_engine(config)
        args.engine = config.engine
    if args.engine == "portable" and not args.fixtures:
        font_path = args.font
        face = (str(font_path or ENTRY.parents[1] / "assets" / "NotoSansSC-Regular.otf"), args.index)
        if args.index and not font_path:
            parser.error("自定义字面序号时需提供 --font")
    elif not args.fixtures:
        face = (str(args.font), args.index) if args.font else findfont()
        if face is None:
            print("Pillow 未找到苹方文件，改用随包的合成明文。文字比对仍需要 CoreText 能使用苹方。")
    print("样本来源", "随包合成明文" if face is None else "本机字体绘制", flush=True)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        test(args.out, face, args.engine, font_path)
        print("验收输出", args.out.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="mosaic-selftest-") as temp:
            test(Path(temp), face, args.engine, font_path)
    print("本机合成回归通过")
