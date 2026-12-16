"""用本地静态 HTML 展示色块、误差与候选来源。报告不嵌入聊天原图。"""

import base64
import csv
import io
from collections import Counter
from html import escape

from PIL import Image

STYLE = """
:root{--ink:#162f36;--soft:#53696f;--teal:#09695f;--rule:#dce6e5;--amber:#945114}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:#fff;
font:16px/1.65 -apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1050px;padding:52px 38px 72px;margin:auto}a,summary{color:var(--teal);text-underline-offset:.23em;cursor:pointer}
a:focus-visible,summary:focus-visible{outline:3px solid #efb153}
h1,h2,h3,p{margin:0}h1{font-size:clamp(26px,4vw,38px);letter-spacing:-.03em;margin:15px 0 5px;line-height:1.35;overflow-wrap:anywhere}
h2{font-size:22px;display:flex;gap:16px;align-items:baseline;flex-wrap:wrap}h3{font-size:17px;margin:22px 0 7px}
p{color:var(--soft);margin:5px 0 14px;overflow-wrap:anywhere}
nav,small,.meta{font-size:14px;color:var(--soft)}nav{display:flex;gap:18px;flex-wrap:wrap}em{font-style:normal;font-weight:650;color:var(--teal)}
strong{font-weight:650}.warn{color:var(--amber)}header{border-top:4px solid var(--ink);padding-top:17px}
article{margin-top:28px;border-top:1px solid #a6bcbe;padding-top:23px}
.lead{font-size:clamp(20px,3vw,28px);font-weight:580;margin:15px 0 2px;white-space:pre-wrap;overflow-wrap:anywhere}
table{width:100%;border-collapse:collapse;text-align:left;font-size:15px;line-height:1.55}
section{overflow-x:auto;margin:10px 0 16px}th,td{padding:10px 18px 10px 0;border-bottom:1px solid var(--rule);
vertical-align:top;text-align:left;overflow-wrap:anywhere}th{color:var(--soft);font-size:14px;font-weight:500;white-space:nowrap}
td:last-child,th:last-child{padding-right:2px}
td.text{white-space:pre-wrap;min-width:170px}td.num{white-space:nowrap}
details{margin:14px 0;border-top:1px solid var(--rule);padding-top:10px}summary{font-size:15px;font-weight:550}
details p{font-size:14px;margin-top:8px}figure{margin:20px 0 10px;overflow-x:auto}
.strip{display:flex;align-items:center;margin:5px 0}.strip small{width:66px;flex-shrink:0}
img{display:block;image-rendering:pixelated;max-width:calc(100% - 68px);height:auto}
footer{border-top:1px solid var(--rule);margin-top:30px;padding-top:15px;font-size:13px;color:var(--soft);overflow-wrap:anywhere}
.metrics{display:flex;gap:38px;flex-wrap:wrap;margin:24px 0 22px;padding:17px 0;border-block:1px solid var(--rule)}
.metrics span{font-size:14px;color:var(--soft)}.metrics b{font-size:24px;display:block;color:var(--ink)}
@media(max-width:600px){main{padding:25px 18px}th,td{padding:9px 12px 9px 0}h2{font-size:19px}.metrics{gap:20px}}
@media print{main{padding:0}nav,footer{display:none}article,table,figure{break-inside:avoid}section{overflow:visible}}
"""


def safe(s):
    return escape(str(s), quote=True)


def page(title, content):
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; img-src data:\">"
        f"<title>{safe(title)}</title><style>{STYLE}</style></head><body><main>{content}</main></body></html>"
    )


def table(head, rows):
    headers = "".join(f"<th>{safe(s)}</th>" for s in head)
    return (
        f"<section><table><thead><tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table></section>"
    )


def strip(r, caption, values, diff=False):
    im = Image.new("RGB", (r["cols"], r["rows"]))
    if diff:
        im.putdata(
            [(250, round(249 - 128 * min(1, v / 18)), round(245 - 205 * min(1, v / 18))) for v in values]
        )
    else:
        im.putdata([(round(v),) * 3 for v in values])
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    w = min(r["cols"] * 32, 830)
    return (
        f'<div class="strip"><small>{caption}</small>'
        f'<img alt="{caption}的色块" width="{w}" src="data:image/png;base64,{data}"></div>'
    )


def compare(r, score=None):
    content = strip(r, "取样", r["values"])
    if score:
        content += strip(r, "模拟", score["simulated"])
        delta = [abs(a - b) for a, b in zip(r["values"], score["simulated"], strict=True)]
        content += strip(r, "差异", delta, True)
        content += "<small>色差越大，橙色越深。绝对灰度差达到 18 时显示最深色。</small>"
    return f"<figure>{content}</figure>"


def geometry(l, smooth, r):
    font = r["options"]["font"]
    portable = r.get("engine") == "portable"
    engine = "FreeType" if portable else "CoreText"
    name = "自选字体" if font == "external" else font
    setting = "字形微调" if portable else "平滑"
    return (
        f"{engine} · {safe(name)}　"
        f"字号 {l['size']:g} px　起点 {l['x']:g}　基线 {l['baseline']}　"
        f"步长 {l['step']:g} px　空格 {l['space']:g} px　{setting}{'开' if smooth else '关'}"
    )


def verified(r):
    v = r["verification"]
    choices = v["candidates"]
    winner = choices[0]
    rows = []
    for m in choices:
        shared = m["shared"]
        votes = f"{m['wins']} / {v['trials']}" if len(choices) > 1 else "—"
        rows.append(
            f'<tr><td class="text">{safe(m["text"])}</td><td>{shared["mae"]:.2f}</td>'
            f'<td>{shared["loss"]:.2f}</td><td>{m["best_loss"]:.2f}</td><td class="num">{votes}</td></tr>'
        )
    body = "<h3>给定候选的复核结果</h3>"
    if r["status"] == "review":
        body += f'<div class="lead">{safe(winner["text"])}</div>'
    body += f'<p class="meta">共用版式　{geometry(v["layout"], v["smooth"], r)}</p>'
    body += compare(r, winner["shared"])
    body += table(["候选句，按各自拟合排序", "平均绝对差", "同版式误差", "各自拟合", "扰动领先"], rows)
    body += (
        '<p class="meta">模拟取表中第一句。灰度误差越小越接近。扰动包含原版式以及起点、字距和基线各两次偏移，'
        f"其中 {v['ties']} 次近似并列。此处的领先次数不能当作原文概率。</p>"
    )
    if len(choices) > 1:
        body += (
            "<details><summary>对照其余候选的模拟结果</summary>"
            + "".join(f"<h3>{safe(m['text'])}</h3>" + compare(r, m["shared"]) for m in choices[1:])
            + "</details>"
        )
    for test in r.get("tests", []):
        rows = []
        for i, value in enumerate(test["results"]):
            pos = f"第 {test['starts'][i]} 字起" if i < len(test["starts"]) else "联合替换"
            names = "　".join(safe(x["word"]) for x in value["top"])
            rows.append(
                f"<tr><td>{pos}</td><td>{value['rank']:,}</td><td>{value['tied']}</td><td>{names}</td></tr>"
            )
        body += f"<h3>固定上下文，检验「{safe(test['word'])}」</h3><p>{safe(test['text'])}</p>"
        body += table(["位置", "目标排名", "同分数", "误差最低的词"], rows)
        body += f'<p class="meta">共比较 {test["tested"]:,} 个词。用其余 {test["controls"]} 个色块估计灰度偏差 {test["bias"]:.2f}。联合排名以各处使用同一词为前提。</p>'
    return body


def blind(r):
    b = r["blind"]
    if "reason" in b:
        return f'<p class="warn">{safe(b["reason"])}</p>'
    rows = []
    for w in b["windows"]:

        def terms(key, window=w):
            return "　".join(safe(m["text"]) for m in window[key])

        rows.append(
            f"<tr><td>{w['at']}</td><td>{w['length']}</td><td>{terms('raw')}</td><td>{terms('ranked')}</td></tr>"
        )
    counts = "、".join(f"{n:,}" for n in r["dictionary_counts"])
    body = (
        f'<h3>独立检索 · 约 {b["length"]} 个全角字位</h3><p class="meta">{geometry(b["layout"], b["smooth"], r)}</p>'
        f"<details><summary>逐位置查词与词频影响</summary><p>一到四字的词条数依次为 {counts}。"
        f"词频权重 {b['prior']:g}。局部色块可能同时包含相邻字，应在整句里再次比对。</p>"
    )
    body += table(["起始字位", "长度", "只看图像", "加入词频"], rows) + "</details>"
    body += '<details><summary>查看自动拼接的排查线索</summary><p class="warn">以下组合可能语义不通。即使模拟色块相近，也不能据此转述聊天原话。</p>'
    body += table(
        ["自动组合", "平均绝对差", "综合代价"],
        [
            f'<tr><td class="text">{safe(m["text"])}</td><td>{m["mae"]:.2f}</td><td>{m["combined_cost"]:.2f}</td></tr>'
            for m in b["phrases"]
        ],
    )
    return body + compare(r, b["phrases"][0]) + "</details>"


def detail(result):
    name = result["source"]
    body = (
        '<header><nav><a href="../../index.html">返回批次</a><a href="result.json">完整数据</a></nav>'
        f"<h1>{safe(name)}</h1><p>规则色块复核 · 所有候选均为假设，无法证明原话。</p></header>"
    )
    for message in result["warnings"] + ([result["error"]] if result.get("error") else []):
        body += f'<p class="warn">{safe(message)}</p>'
    for i, r in enumerate(result["regions"], 1):
        color = "warn" if r["status"] not in ("review", "located") else ""
        x, y, u, v = r["box"]
        body += (
            f'<article><h2>区域 {i:02d} <em class="{color}">{safe(r["label"])}</em></h2>'
            f'<p class="meta">左上 ({x}, {y})　右下 ({u}, {v})　块宽 {r["block"]} px　'
            f"{r['cols']} 列 × {r['rows']} 行　较完整 {r['intact']} 块　露出笔画采样 {len(r['edges'])} 点</p>"
        )
        for reason in r["reasons"] + ([r["error"]] if r.get("error") else []):
            body += f'<p class="warn">{safe(reason)}</p>'
        body += verified(r) if "verification" in r else compare(r)
        if "blind" in r:
            body += blind(r)
        body += "</article>"
    body += f"<footer>输入文件 SHA-256　{safe(result.get('sha256', '未读取'))}</footer>"
    return page(name, body)


def index_page(rows, plan, mode):
    label = {"scan": "网格定位", "search": "独立检索", "verify": "候选复核"}[mode]
    status = Counter(k for row in rows for k in row["statuses"])
    stats = [
        ("输入图片", len(rows)),
        ("定位区域", sum(status.values())),
        ("候选领先", status["review"]),
        ("难区分", status["ambiguous"]),
        ("未检出", sum(not r["count"] and not r["failed"] for r in rows)),
        ("处理有误", sum(r["failed"] for r in rows)),
    ]
    body = (
        '<header><nav><a href="summary.csv">下载汇总表</a><a href="summary.jsonl">逐图数据</a><a href="regions.jsonl">逐行线索</a>'
        f'<a href="{safe(plan)}">复核配置</a></nav><h1>文字复核 · {label}</h1>'
        "<p>点开文件名查看取样、模拟和差异。候选领先仅表示在本批给定的选项中更吻合。</p></header>"
        '<div class="metrics">' + "".join(f"<span><b>{n:,}</b>{s}</span>" for s, n in stats) + "</div>"
    )
    lines = []
    for row in rows:
        warning = f'<p class="warn">{safe(row["error"])}</p>' if row["error"] else ""
        origin = "复用" if row["cached"] else "本次"
        lines.append(
            f'<tr><td><a href="{safe(row["path"])}">{safe(row["source"])}</a>{warning}</td>'
            f"<td>{row['count']}</td><td>{safe(row['state'])}</td><td>{origin}</td></tr>"
        )
    body += table(["输入文件", "区域", "结果", "计算"], lines)
    body += "<footer>仅供本地复核。汇总表按图片统计，单图页保留逐行证据与不同读法。</footer>"
    return page("文字复核", body)


def csv_text(rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["文件", "区域数", "状态", "复用", "详情", "错误", "SHA-256"])
    for row in rows:
        values = [row[k] for k in ("source", "count", "state", "cached", "path", "error", "sha256")]
        writer.writerow(
            [
                "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
                for v in values
            ]
        )
    return "\ufeff" + stream.getvalue()
