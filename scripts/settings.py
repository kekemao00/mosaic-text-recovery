"""校验所有进入原生计算的参数。脚本不读取或执行配置中的命令。"""

import json
import re
from pathlib import Path

LIMITS = {
    "block": (3, 32, int),
    "size": (8, 48, float),
    "x": (0, 1_000_000, float),
    "step": (6, 60, float),
    "baseline": (0, 1_000_000, int),
    "space": (1, 50, float),
    "bg": (0, 255, int),
    "fg": (0, 255, int),
    "length": (1, 48, int),
    "prior": (0, 12, float),
    "top": (1, 20, int),
}
OPTIONS = set(LIMITS) | {"font", "smooth", "ignore_edges", "candidates", "tests", "sizes"}
DEFAULT_FONT = "PingFangSC-Regular"


def objects(data, keys, label):
    if not isinstance(data, dict):
        raise TypeError(f"{label} 需要 JSON 对象")
    unexpected = set(data) - keys
    if unexpected:
        raise ValueError(f"{label} 含未知字段 " + ", ".join(sorted(unexpected)))


def numeric(k, value):
    lo, hi, kind = LIMITS[k]
    if type(value) not in (int, float) or not lo <= value <= hi or kind is int and type(value) is not int:
        raise ValueError(f"{k} 需要 {lo} 到 {hi} 范围内的" + ("整数" if kind is int else "数值"))


def sentence(s):
    if (
        not isinstance(s, str)
        or not s.strip()
        or len(s) > 96
        or any(ord(c) > 65535 or not c.isprintable() and c != "　" for c in s)
    ):
        raise ValueError("每句限 1 至 96 个可显示的基本多文种平面字符，暂不支持表情或换行")


def validate(data, scope="file"):
    allowed = OPTIONS | (
        {"box"} if scope == "region" else {"regions", "source_sha256"} if scope == "file" else set()
    )
    objects(data, allowed, scope)
    for k in set(LIMITS) & data.keys():
        numeric(k, data[k])
    if "sizes" in data:
        if "size" in data or not isinstance(data["sizes"], list) or not 1 <= len(data["sizes"]) <= 12:
            raise ValueError("sizes 请填 1 至 12 个字号，不可与 size 同时指定")
        for sz in data["sizes"]:
            numeric("size", sz)
    for k in ("smooth", "ignore_edges"):
        if k in data and type(data[k]) is not bool:
            raise ValueError(f"{k} 应为 true 或 false")
    if "font" in data and (
        not isinstance(data["font"], str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", data["font"])
    ):
        raise ValueError("请填写字体的 PostScript 名称")
    if "source_sha256" in data and (
        not isinstance(data["source_sha256"], str)
        or not re.fullmatch(r"[a-f0-9]{64}", data["source_sha256"])
    ):
        raise ValueError("source_sha256 无效")
    candidates = data.get("candidates", [])
    if not isinstance(candidates, list) or len(candidates) > 100:
        raise ValueError("candidates 应为至多 100 句的数组")
    for s in candidates:
        sentence(s)
    tests = data.get("tests", [])
    if not isinstance(tests, list) or len(tests) > 12:
        raise ValueError("tests 应为至多 12 项的数组")
    for test in tests:
        objects(test, {"text", "word"}, "tests")
        sentence(test.get("text"))
        word = test.get("word")
        if not isinstance(word, str) or not re.fullmatch(r"[\u4e00-\u9fff]{1,4}", word):
            raise ValueError("每个替换词需为一至四个汉字")
        if not 1 <= test["text"].count(word) <= 6:
            raise ValueError("替换词需在句中出现 1 至 6 次，按不重叠出现计数")
    if scope == "region":
        box = data.get("box")
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(type(i) is int and 0 <= i <= 1_000_000 for i in box)
            or box[0] >= box[2]
            or box[1] >= box[3]
        ):
            raise ValueError("box 应为 [左, 上, 右, 下] 四个整数，右、下边界不包含在内")
    if "regions" in data:
        if not isinstance(data["regions"], list) or len(data["regions"]) > 500:
            raise ValueError("regions 应为至多 500 个区域的数组")
        for r in data["regions"]:
            validate(r, "region")
            if "block" not in r and "block" not in data:
                raise ValueError("手动区域必须指定 block")


def get_config(config_path: Path | None, candidate_path: Path | None):
    cfg = json.loads(config_path.read_text(encoding="utf-8-sig")) if config_path else {}
    objects(cfg, {"defaults", "files"}, "配置")
    defaults = cfg.get("defaults", {})
    validate(defaults, "defaults")
    if candidate_path:
        candidates = [s for s in candidate_path.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
        if not candidates:
            raise ValueError("候选文件为空")
        defaults["candidates"] = candidates
        validate(defaults, "defaults")
    files = cfg.get("files", {})
    if not isinstance(files, dict):
        raise TypeError("files 需要以相对文件名为键的对象")
    return defaults, files


def merge_options(base, override):
    merged = base | override
    if "size" in override and "sizes" not in override:
        merged.pop("sizes", None)
    if "sizes" in override and "size" not in override:
        merged.pop("size", None)
    return merged


def engine_options(part, base, region, mode):
    opts = {k: v for k, v in merge_options(base, region).items() if k in OPTIONS}
    opts["candidates"] = list(
        dict.fromkeys(opts.get("candidates", []) + [t["text"] for t in opts.get("tests", [])])
    )
    opts.setdefault("font", DEFAULT_FONT)
    validate(opts, "defaults")
    if abs(part["bg"] - part["fg"]) < 32:
        raise ValueError("请检查前景和背景灰度，对比度过小")
    x, y, u, v = part["box"]
    if not x - 50 <= opts.get("x", x) <= u or not y - 48 <= opts.get("baseline", v) <= v + 48:
        raise ValueError("文字起点或基线离采样区太远，坐标应相对于整张图")
    opts["blind"] = mode == "search"
    return opts


def judge(part, mode):
    """只做分流，不把误差、词频、扰动胜出次数解释成真实概率。"""
    if part.get("error"):
        return "error", "计算失败"
    if part["reasons"]:
        return "insufficient", "证据不足"
    if mode == "scan":
        return "located", "已定位"
    if "verification" not in part:
        if mode == "verify":
            return "pending", "待填候选"
        blind = part.get("blind", {})
        if not blind.get("phrases"):
            part["reasons"].append(blind.get("reason", "无可用检索结果"))
            return "insufficient", "证据不足"
        return "clues", "仅供找词"
    result = part["verification"]
    candidates = result["candidates"]
    best = candidates[0]
    score = best["shared"]
    scale = abs(part["bg"] - part["fg"]) / 212.0
    # 同版式的差距、各自重新排版的差距和扰动票数分开检查。
    if score["rmse"] > 8 * scale or score["loss"] > 10 * scale:
        part["reasons"].append("最佳候选的残差仍大，请检查字体、区域、候选和打码方式")
        return "mismatch", "拟合较差"
    if len(candidates) == 1:
        part["reasons"].append("只提供了一句，缺少对照项")
        return "single", "单一假设"
    gap = min(c["shared"]["loss"] for c in candidates[1:]) - score["loss"]
    alt_gap = candidates[1]["best_loss"] - best["best_loss"]
    result["shared_gap"] = round(gap, 4)
    result["refit_gap"] = round(alt_gap, 4)
    other = result.get("other_render")
    if (
        other
        and other["text"] != best["text"]
        and other["loss"] - score["loss"] < max(0.35 * scale, score["loss"] * 0.1)
    ):
        part["reasons"].append("另一种字体平滑设置给出了不同首选，且误差接近")
        return "ambiguous", "难区分"
    if min(gap, alt_gap) < max(0.35 * scale, score["loss"] * 0.10) or best["wins"] < 5:
        part["reasons"].append("候选差距小或轻微移动后排名变化，应保留不同读法")
        return "ambiguous", "难区分"
    return "review", "候选领先"
