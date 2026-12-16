"""从未缩放的灰度图找规则网格。坐标均为左闭右开，按行存储。"""

import re
from collections import Counter, defaultdict
from statistics import median

from PIL import Image

FLATS = re.compile(rb"(.)\1{2,}", re.DOTALL)


def cluster(values, gap):
    group = []
    for value in values:
        if group and value - group[-1] > gap:
            yield group
            group = []
        group.append(value)
    if group:
        yield group


def strips(im, fixed):
    """先找同行内重复的等宽平台。允许同图有多种块宽和局部相位。"""
    w, h = im.size
    raw = im.tobytes()
    live, ended = defaultdict(list), []
    for y in range(h):
        runs = defaultdict(list)
        for m in FLATS.finditer(raw, y * w, (y + 1) * w):
            b = m.end() - m.start()
            if (fixed and fixed != b) or b > 32:
                continue
            x = m.start() - y * w
            runs[b, x % b].append(x)
        for key, xs in runs.items():
            b = key[0]
            if len(xs) < 3:
                continue
            for near in cluster(xs, b * 4):
                if len(near) < 3:
                    continue
                a, z = near[0], near[-1] + b
                for box in reversed(live[key]):
                    if y - box[3] > max(2, b // 2):
                        continue
                    if min(box[2], z) - max(box[0], a) >= 2 * b:
                        box[0], box[2], box[3] = min(a, box[0]), max(z, box[2]), y + 1
                        box[4] += len(near)
                        break
                else:
                    live[key].append([a, y, z, y + 1, len(near), b])
        if y % 32 == 0:
            for key, boxes in list(live.items()):
                ended.extend(t for t in boxes if t[3] < y - 18)
                live[key] = [t for t in boxes if t[3] >= y - 18]
    ended.extend(t for boxes in live.values() for t in boxes)
    for x, y, u, v, n, b in ended:
        if v - y < max(2, b // 2) or n < max(9, 2 * b) or v - y > 10 * b:
            continue
        # 水平分界的能量按余数累加，避免把单条遮罩边缘认作网格。
        hist = [0] * b
        for j in range(max(1, y - b), min(h, v + b)):
            jumps = [abs(raw[j * w + i] - raw[j * w + i - w]) for i in range(x + b // 2, u, b)]
            hist[j % b] += sum(min(36, d) for d in jumps if d >= 3)
        p = max(range(b), key=hist.__getitem__)
        if hist[p] < 12 or hist[p] < sum(hist) * 0.45:
            continue
        top, bottom = y - (y - p) % b, v + ((p - v) % b)
        while top < 0:
            top += b
        while bottom > h:
            bottom -= b
        if top < bottom:
            yield x, top, u, bottom, b


def mode(data):
    return Counter(data).most_common(1)[0][0]


def block_info(p, x, y, b, bg):
    # 遮罩边缘有时仅保留一条水平色带。优先保留能横跨色块的非背景平台。
    pixels = [p[i, j] for j in range(y, y + b) for i in range(x, x + b)]
    counts = Counter(pixels)
    choice, count = counts.most_common(1)[0]
    if abs(choice - bg) <= 3 and count < b * b:
        for v, num in counts.most_common(6):
            if abs(v - bg) < 4 or num < b - 1:
                continue
            if any(pixels[k : k + b].count(v) >= max(3, b - 1) for k in range(0, len(pixels), b)):
                choice, count = v, num
                break
    return choice, count / (b * b)


def estimate_bg(im, x, y, u, v, b):
    margin = max(2, round(b * 0.6))
    w, h = im.size
    samples = []
    for rect in [
        (x, max(0, y - margin), u, y),
        (x, v, u, min(h, v + margin)),
        (max(0, x - margin), y, x, v),
        (u, y, min(w, u + margin), v),
    ]:
        samples.extend(im.crop(rect).tobytes())
    if not samples:
        samples = im.crop((x, y, u, v)).tobytes()
    return mode(samples)


def profile(im, rect, bg, fg, cells, b):
    """用行墨量、露出的笔画和周围同色气泡估计字号与位置，仅作搜索起点。"""
    x, y, u, v = rect
    cols = (u - x) // b
    sign = 1 if bg > fg else -1
    ink = [max(0, (bg - a) * sign) for a in cells]
    masses = [sum(ink[j::cols]) for j in range(cols)]
    typical = max(1, median(masses))
    center = y + b * sum((i // cols + 0.5) * a for i, a in enumerate(ink)) / max(1, sum(ink))
    size = min(48, max(8, typical * b / (max(1, abs(bg - fg)) * 0.32)))
    origin = x + max(-0.4, min(0.85, 1 - masses[0] / typical)) * b
    baseline = round(center + size * 0.37)
    p, w, h = im.load(), *im.size
    # 气泡上下和左右都能看到边界时，才使用边距提供的弱约束。
    cx = (x + u) // 2

    def extent(pos, step, end, get):
        while pos != end and abs(get(pos) - bg) <= 2:
            pos += step
        return pos

    t = extent(y - 1, -1, -1, lambda i: p[cx, i])
    d = extent(v, 1, h, lambda i: p[cx, i])
    l = extent(x - 1, -1, -1, lambda i: p[i, max(0, y - 1)])
    r = extent(u, 1, w, lambda i: p[i, min(h - 1, v)])
    height = d - t - 1
    bubble = None
    if (
        t >= 0
        and d < h
        and l >= 0
        and r < w
        and 1.85 * size <= height <= 3.7 * size
        and 0 < x - l <= height * 0.85
        and 0 < r - u <= height * 1.1
        and abs(center - (t + 1 + d) / 2) <= 0.24 * height
    ):
        bubble = [l + 1, t + 1, r, d]
        size = 0.52 * size + 0.48 * height * 0.35
        anchor = l + 1 + height * 0.32
        if abs(anchor - origin) < b * 0.7:
            origin = anchor
        baseline = round((t + 1 + d) / 2 + size * 0.41)
    return {
        "size": round(size, 2),
        "x": round(max(0, origin), 2),
        "baseline": baseline,
        "center": round(center, 2),
        "bubble": bubble,
    }


def extract(im, box, b, settings, manual=False):
    x, y, u, v = box
    w, h = im.size
    if not (0 <= x < u <= w and 0 <= y < v <= h and (u - x) % b == (v - y) % b == 0):
        raise ValueError("区域需位于图内，宽高为块宽的整数倍，坐标为 [左, 上, 右, 下]")
    if (v - y) // b > 18 or (u - x) // b > 640:
        raise ValueError("区域过大，请按单行分段截取")
    p = im.load()
    bg = settings.get("bg")
    if bg is None:
        bg = estimate_bg(im, x, y, u, v, b)
    if not manual:
        x = max(x % b, x - 2 * b)
        u = min(w - (w - u) % b, u + 2 * b)
        if y >= b:
            y -= b
        if v + b <= h:
            v += b
    blocks = {(i, j): block_info(p, i, j, b, bg) for i in range(x, u, b) for j in range(y, v, b)}
    fg = settings.get("fg", 26 if bg >= 128 else 235)
    sign = 1 if bg > fg else -1

    def strength(i, j):
        val, frac = blocks[i, j]
        return max(0, (bg - val) * sign) if frac >= min(0.3, 0.9 / b) else 0

    if not manual:
        # 先过滤整行近似背景，再用列总量收边。保留中间的空白、标点与浅色块。
        row_mass = {j: sum(strength(i, j) for i in range(x, u, b)) for j in range(y, v, b)}
        good = [
            j for j, s in row_mass.items() if s >= max((u - x) / b * 1.35, 0.025 * max(row_mass.values()))
        ]
        if not good:
            return
        y, v = min(good), max(good) + b
        col_mass = {i: sum(strength(i, j) for j in range(y, v, b)) for i in range(x, u, b)}
        cut = max(8, 0.095 * max(col_mass.values()))
        good = [i for i, s in col_mass.items() if s >= cut]
        if not good:
            return
        x, u = min(good), max(good) + b
    cols, rows = (u - x) // b, (v - y) // b
    samples = [blocks[i, j] for j in range(y, v, b) for i in range(x, u, b)]
    values = [v0 for v0, _ in samples]
    coverage = [round(c, 3) for _, c in samples]
    contrast = [(bg - a) * sign for a in values]
    varied = len(set(values))
    good = sum(c >= 0.8 for c in coverage)
    ratio = good / len(samples)
    reasons = []
    if cols < 3 or rows < 2 or len(samples) < 8:
        reasons.append("有效网格太少")
    if max(contrast) < 24 or varied < 5 or sum(a >= 8 for a in contrast) < 5:
        reasons.append("灰度层次不足")
    if ratio < 0.42 or sum(a < -10 for a in contrast) > len(contrast) * 0.12:
        reasons.append("色块不够平整或背景估计异常")
    if not manual and (
        cols < 4
        or cols < 1.45 * rows
        or reasons
        or median(contrast) < abs(bg - fg) * 0.072
        and max(contrast) < 0.28 * abs(bg - fg)
    ):
        return
    rect = [x, y, u, v]
    est = profile(im, rect, bg, fg, values, b)
    # 仅选被打码边界外局部高对比笔画像素，绝不把整块的均值当成单像素。
    edge = []
    for j in range(max(0, y - 2), min(h, v + 3)):
        for i in range(max(0, x - 3), min(w, u + 3)):
            if (bg - p[i, j]) * sign < 14:
                continue
            if x <= i < u and y <= j < v:
                k = (j - y) // b * cols + (i - x) // b
                if abs(values[k] - p[i, j]) <= 10 or coverage[k] < 0.075:
                    continue
            near = [p[col, j] for col in range(max(0, i - 1), min(w, i + 2))]
            if max(near) - min(near) >= 16 and (bg - p[i, j]) * sign > 0.21 * abs(bg - fg):
                edge.append([i, j, p[i, j]])
    return {
        "box": rect,
        "block": b,
        "phase": [x % b, y % b],
        "cols": cols,
        "rows": rows,
        "bg": bg,
        "fg": fg,
        "values": values,
        "coverage": coverage,
        "intact": good,
        "estimate": est,
        "edges": edge[:512],
        "source": "manual" if manual else "auto",
        "reasons": reasons,
    }


def detect(im: Image.Image, settings):
    if "regions" in settings:
        return [
            (
                extract(
                    im,
                    region["box"],
                    region.get("block", settings.get("block")),
                    settings | region,
                    True,
                ),
                region,
            )
            for region in settings["regions"]
        ]
    found = []
    for x, y, u, v, b in strips(im, settings.get("block")):
        if (u - x) // b > 600:
            continue
        part = extract(im, (x, y, u, v), b, settings)
        if part:
            found.append(part)
    keep = []
    for part in sorted(found, key=lambda r: r["intact"] * r["block"] ** 2, reverse=True):
        x, y, u, v = part["box"]
        if any(
            max(0, min(u, c) - max(x, a)) * max(0, min(v, d) - max(y, b))
            > 0.45 * min((u - x) * (v - y), (c - a) * (d - b))
            for a, b, c, d in [r["box"] for r in keep]
        ):
            continue
        keep.append(part)
    return [(r, {}) for r in sorted(keep, key=lambda r: (r["box"][1], r["box"][0]))]
