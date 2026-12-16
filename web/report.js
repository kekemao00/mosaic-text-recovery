// 报告只使用 DOM 文本节点，候选、文件名和错误消息都按纯文本显示。
function make(tag, value, css) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (css) node.className = css;
  return node;
}

function verdict(r) {
  const v = r.verification;
  const rows = v.candidates;
  const best = rows[0];
  const score = best.shared;
  const scale = Math.abs(r.bg - r.fg) / 212;
  if (score.rmse > 8 * scale || score.loss > 10 * scale)
    return ["拟合较差", "最佳候选的残差仍大，请检查字体、区域、候选和打码方式。"];
  if (rows.length === 1) return ["单一假设", "请添加至少一个对照项，再比较不同读法。"];
  const gap = Math.min(...rows.slice(1).map((c) => c.shared.loss)) - score.loss;
  const refit = rows[1].best_loss - best.best_loss;
  const limit = Math.max(0.35 * scale, score.loss * 0.1);
  const other = v.other_render;
  if (other && other.text !== best.text && other.loss - score.loss < limit)
    return ["难区分", "另一种字体渲染设置给出了不同首选，且误差接近。"];
  if (Math.min(gap, refit) < limit || best.wins < 5)
    return ["难区分", "几个候选很接近，或排版微调后排名变化，建议保留不同读法。"];
  return ["候选领先", "仅在给定选项中较吻合，未经原文确认。"];
}

function table(headers, rows, css = "") {
  const scroller = make("div", undefined, "tablebox");
  const grid = make("table", undefined, css);
  const header = grid.createTHead().insertRow();
  for (const h of headers) {
    const th = make("th", h);
    th.scope = "col";
    header.append(th);
  }
  const body = grid.createTBody();
  for (const fields of rows) {
    const row = body.insertRow();
    for (const item of fields) row.insertCell().append(item instanceof Node ? item : String(item));
  }
  scroller.append(grid);
  return scroller;
}

function strip(region, title, levels, diff = false) {
  const canvas = make("canvas");
  canvas.width = region.cols;
  canvas.height = region.rows;
  canvas.setAttribute("aria-label", title + "色块");
  const ctx = canvas.getContext("2d");
  const pixels = ctx.createImageData(region.cols, region.rows);
  levels.forEach((level, i) => {
    const d = Math.min(1, level / 18);
    const color = diff ? [250, 249 - 128 * d, 245 - 205 * d] : [level, level, level];
    pixels.data.set([...color, 255], i * 4);
  });
  ctx.putImageData(pixels, 0, 0);
  const row = make("div", undefined, "strip");
  row.append(make("small", title), canvas);
  return row;
}

function verificationReport(region, root) {
  const v = region.verification;
  const [label, tip] = verdict(region);
  const leading = label === "候选领先";
  const sentence = leading ? " · " + v.candidates[0].text : "";
  root.append(make("p", label + sentence, "verdict" + (leading ? "" : " warn")), make("p", tip));
  const group = make("div", undefined, "comparison");
  const figure = make("figure");
  const buttons = [];
  function select(row) {
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(row === v.candidates[i])));
    const data = row.shared.simulated;
    const delta = region.values.map((a, i) => Math.abs(a - data[i]));
    figure.replaceChildren(make("figcaption", "当前对照　" + row.text),
      strip(region, "原图", region.values), strip(region, "模拟", data), strip(region, "差异", delta, true),
      make("small", "橙色越深，灰度差越大。差值达到 18 时显示最深色。"));
  }
  const rows = v.candidates.map((row) => {
    const button = make("button", row.text);
    button.onclick = () => select(row);
    buttons.push(button);
    return [button, row.shared.loss.toFixed(2), row.best_loss.toFixed(2),
      v.candidates.length === 1 ? "—" : row.wins + "/" + v.trials];
  });
  select(v.candidates[0]);
  group.append(table(["点选候选对照", "同版式", "各自拟合", "领先"], rows, "choices"), figure);
  const layout = v.layout;
  const mode = v.smooth ? "开" : "关";
  root.append(group, make("p", "按各自拟合误差排序，数值越小越接近。领先次数来自 " + v.trials +
    " 次版式对照，含 " + v.ties + " 次近似并列。共用字号 " + layout.size + " px，步长 " +
    layout.step + " px，基线 " + layout.baseline + " px，字形微调" + mode + "。", "hint"));
  for (const test of region.tests || []) {
    const scores = test.results.map((result, i) => [
      i === test.starts.length ? "联合替换" : "第 " + test.starts[i] + " 字起",
      result.rank, result.tied, result.top.map((m) => m.word).join("　"),
    ]);
    root.append(make("h3", "固定首句，检验「" + test.word + "」"),
      make("p", "共比较 " + test.tested.toLocaleString("zh-CN") + " 个等长词。联合排名以所有位置用同一个词为前提。", "hint"),
      table(["位置", "排名", "同分", "误差最低的词"], scores));
  }
}

function searchReport(region, root) {
  const b = region.blind;
  if (!b?.phrases?.length) {
    root.append(make("p", b?.reason || "当前选区没有可用词组。", "warn"));
    return;
  }
  const d = make("details");
  d.append(make("summary", "查看自动拼接线索"),
    make("p", "组合可能不通顺，不能据此转述原话。请结合上下文另外提出对照句。", "warn"),
    table(["自动组合", "平均绝对差"], b.phrases.map((r) => [r.text, r.mae.toFixed(2)])));
  root.append(make("p", "约 " + b.length + " 个全角字位 · 仅供找词", "verdict"),
    make("p", "检索未使用填写的候选。局部窗口可能同时包含相邻字，请用整句复核。", "hint"), d);
  const select = make("select");
  select.setAttribute("aria-label", "筛选词长");
  for (const [n, label] of [[2,"双字词"], [1,"单字"], [3,"三字词"], [4,"四字词"], [0,"全部词长"]])
    select.add(new Option(label, n));
  if (b.length === 1) select.value = "1";
  const list = make("div");
  const terms = (rows) => rows.map((r) => r.text).join("　");
  select.onchange = () => {
    const words = b.windows.filter((w) => !Number(select.value) || w.length === Number(select.value));
    list.replaceChildren(words.length ? table(["字位", "仅按图像", "加入词频"],
      words.map((w) => [w.at, terms(w.raw), terms(w.ranked)])) : make("p", "当前区域无此长度的词组。"));
  };
  select.onchange();
  root.append(select, list);
}
