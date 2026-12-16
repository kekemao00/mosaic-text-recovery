// 与 scripts/detect.py 对齐。始终用原图灰度，预览的缩放不参与定位或取样。
"use strict";
function scanGrid(gray, width, height, manual = null) {
  const at = (x, y) => gray[y * width + x];
  const total = (values) => values.reduce((a, b) => a + b, 0);
  const median = (values) => {
    const sorted = [...values].sort((a, b) => a - b);
    return (sorted[(sorted.length - 1) >> 1] + sorted[sorted.length >> 1]) / 2;
  };
  const round = (x) => (x % 1 === 0.5 && Math.floor(x) % 2 === 0 ? Math.floor(x) : Math.round(x));
  const mod = (x, b) => ((x % b) + b) % b;
  const frequencies = (values) => {
    const counts = new Map();
    for (const v of values) counts.set(v, (counts.get(v) || 0) + 1);
    return [...counts].sort((a, b) => b[1] - a[1]);
  };

  // 将每行有相同块宽与相位的平坦区段连接起来，随后以行间跳变确定纵向相位。
  function* strips() {
    const live = new Map();
    function* finish([x, y, u, v, n, b]) {
      if (v - y < Math.max(2, b >> 1) || n < Math.max(9, 2 * b) || v - y > 10 * b || u - x > 600 * b)
        return;
      const hist = Array(b).fill(0);
      for (let j = Math.max(1, y - b); j < Math.min(height, v + b); j++) {
        for (let i = x + (b >> 1); i < u; i += b) {
          const d = Math.abs(at(i, j) - at(i, j - 1));
          if (d >= 3) hist[j % b] += Math.min(d, 36);
        }
      }
      const p = hist.indexOf(Math.max(...hist));
      if (hist[p] < 12 || hist[p] < total(hist) * 0.45) return;
      y -= mod(y - p, b);
      v += mod(p - v, b);
      if (y < 0) y += b;
      if (v > height) v -= b;
      if (y < v) yield [x, y, u, v, b];
    }
    for (let y = 0; y < height; y++) {
      const runs = new Map();
      for (let x = 0; x < width; ) {
        let start = x++;
        while (x < width && at(x, y) === at(start, y)) x++;
        const b = x - start;
        if (b < 3 || b > 32) continue;
        const key = b * 32 + (start % b);
        if (!runs.has(key)) runs.set(key, []);
        runs.get(key).push(start);
      }
      for (const [key, xs] of runs) {
        if (xs.length < 3) continue;
        const b = key >> 5;
        for (let k = 0; k < xs.length; ) {
          const begin = k++;
          while (k < xs.length && xs[k] - xs[k - 1] <= b * 4) k++;
          if (k - begin < 3) continue;
          const a = xs[begin], z = xs[k - 1] + b;
          if (!live.has(key)) live.set(key, []);
          const list = live.get(key);
          let i = list.length - 1;
          for (; i >= 0; i--) {
            const box = list[i];
            if (y - box[3] > Math.max(2, b >> 1)) continue;
            if (Math.min(box[2], z) - Math.max(box[0], a) >= 2 * b) {
              box[0] = Math.min(a, box[0]);
              box[2] = Math.max(z, box[2]);
              box[3] = y + 1;
              box[4] += k - begin;
              break;
            }
          }
          if (i < 0) list.push([a, y, z, y + 1, k - begin, b]);
        }
      }
      if (!(y % 32)) {
        for (const [key, list] of live) {
          for (const box of list) if (box[3] < y - 18) yield* finish(box);
          live.set(key, list.filter((box) => box[3] >= y - 18));
        }
      }
    }
    for (const list of live.values()) for (const box of list) yield* finish(box);
  }

  function background(x, y, u, v, b) {
    const margin = Math.max(2, round(b * 0.6));
    const samples = [];
    function collect(left, top, right, bottom) {
      for (let j = top; j < bottom; j++)
        for (let i = left; i < right; i++) samples.push(at(i, j));
    }
    collect(x, Math.max(0, y - margin), u, y);
    collect(x, v, u, Math.min(height, v + margin));
    collect(Math.max(0, x - margin), y, x, v);
    collect(u, y, Math.min(width, u + margin), v);
    if (!samples.length) collect(x, y, u, v);
    return frequencies(samples)[0][0];
  }

  function sample(x, y, b, bg) {
    const pixels = [];
    for (let j = y; j < y + b; j++)
      for (let i = x; i < x + b; i++) pixels.push(at(i, j));
    const counts = frequencies(pixels);
    let [value, count] = counts[0];
    if (Math.abs(value - bg) <= 3 && count < b * b) {
      outer: for (const [shade, n] of counts.slice(0, 6)) {
        if (Math.abs(shade - bg) < 4 || n < b - 1) continue;
        for (let k = 0; k < pixels.length; k += b) {
          if (pixels.slice(k, k + b).filter((p) => p === shade).length >= Math.max(3, b - 1)) {
            value = shade;
            count = n;
            break outer;
          }
        }
      }
    }
    return [value, count / (b * b)];
  }

  function estimate([x, y, u, v], b, bg, fg, contrast) {
    const cols = (u - x) / b, masses = Array(cols).fill(0);
    const ink = contrast.map((a) => Math.max(0, a));
    let center = 0;
    ink.forEach((a, i) => {
      masses[i % cols] += a;
      center += (Math.floor(i / cols) + 0.5) * a;
    });
    center = y + (b * center) / Math.max(1, total(ink));
    const typical = Math.max(1, median(masses));
    let size = Math.min(48, Math.max(8, (typical * b) / (Math.max(1, Math.abs(bg - fg)) * 0.32)));
    let origin = x + Math.max(-0.4, Math.min(0.85, 1 - masses[0] / typical)) * b;
    let baseline = round(center + size * 0.37);
    let bubble = null, l = x - 1, r = u, t = y - 1, d = v;
    const cx = (x + u) >> 1;
    while (t >= 0 && Math.abs(at(cx, t) - bg) <= 2) t--;
    while (d < height && Math.abs(at(cx, d) - bg) <= 2) d++;
    while (l >= 0 && Math.abs(at(l, Math.max(0, y - 1)) - bg) <= 2) l--;
    while (r < width && Math.abs(at(r, Math.min(height - 1, v)) - bg) <= 2) r++;
    const h = d - t - 1;
    if (t >= 0 && d < height && l >= 0 && r < width &&
        1.85 * size <= h && h <= 3.7 * size && x - l <= h * 0.85 && r - u > 0 &&
        r - u <= h * 1.1 && Math.abs(center - (t + 1 + d) / 2) <= 0.24 * h) {
      bubble = [l + 1, t + 1, r, d];
      size = 0.52 * size + 0.48 * h * 0.35;
      const anchor = l + 1 + h * 0.32;
      if (Math.abs(anchor - origin) < b * 0.7) origin = anchor;
      baseline = round((t + 1 + d) / 2 + size * 0.41);
    }
    return { size: +size.toFixed(2), x: +Math.max(0, origin).toFixed(2),
             baseline, center: +center.toFixed(2), bubble };
  }

  function extract([x, y, u, v, b]) {
    if (![x, y, u, v, b].every(Number.isInteger) || b < 3 || b > 32 ||
        x < 0 || x >= u || u > width || y < 0 || y >= v || v > height ||
        (u - x) % b || (v - y) % b || (u - x) / b > 640 || (v - y) / b > 18)
      throw new Error("请在图内选择一行，宽高应是块宽的整数倍，最多 640 列、18 行。");
    const bg = manual?.bg ?? background(x, y, u, v, b);
    const fg = manual?.fg ?? (bg >= 128 ? 26 : 235);
    const sign = bg > fg ? 1 : -1;
    if (!manual) {
      x = Math.max(x % b, x - 2 * b);
      u = Math.min(width - ((width - u) % b), u + 2 * b);
      if (y >= b) y -= b;
      if (v + b <= height) v += b;
    }
    const cells = new Map();
    for (let j = y; j < v; j += b)
      for (let i = x; i < u; i += b) cells.set(j * width + i, sample(i, j, b, bg));
    function strength(i, j) {
      const [val, frac] = cells.get(j * width + i);
      return frac >= Math.min(0.3, 0.9 / b) ? Math.max(0, (bg - val) * sign) : 0;
    }
    if (!manual) {
      const rows = [], cols = [];
      for (let j = y; j < v; j += b) {
        let mass = 0;
        for (let i = x; i < u; i += b) mass += strength(i, j);
        rows.push([j, mass]);
      }
      let cut = Math.max(((u - x) / b) * 1.35, 0.025 * Math.max(...rows.map((r) => r[1])));
      const validY = rows.filter((r) => r[1] >= cut);
      if (!validY.length) return;
      y = validY[0][0];
      v = validY[validY.length - 1][0] + b;
      for (let i = x; i < u; i += b) {
        let mass = 0;
        for (let j = y; j < v; j += b) mass += strength(i, j);
        cols.push([i, mass]);
      }
      cut = Math.max(8, 0.095 * Math.max(...cols.map((r) => r[1])));
      const validX = cols.filter((r) => r[1] >= cut);
      if (!validX.length) return;
      x = validX[0][0];
      u = validX[validX.length - 1][0] + b;
    }
    const cols = (u - x) / b, rows = (v - y) / b;
    const values = [], coverage = [], reasons = [], edges = [];
    for (let j = y; j < v; j += b) {
      for (let i = x; i < u; i += b) {
        const [value, frac] = cells.get(j * width + i);
        values.push(value);
        coverage.push(+frac.toFixed(3));
      }
    }
    const contrast = values.map((val) => (bg - val) * sign);
    const intact = coverage.filter((v) => v >= 0.8).length;
    if (cols < 3 || rows < 2 || values.length < 8) reasons.push("有效网格太少");
    if (Math.max(...contrast) < 24 || new Set(values).size < 5 || contrast.filter((v) => v >= 8).length < 5)
      reasons.push("灰度层次不足");
    if (intact / values.length < 0.42 || contrast.filter((v) => v < -10).length > values.length * 0.12)
      reasons.push("色块不够平整或背景估计异常");
    if (Math.abs(bg - fg) < 32) reasons.push("前景和背景灰度过于接近");
    if (!manual && (cols < 4 || cols < 1.45 * rows || reasons.length ||
        (median(contrast) < Math.abs(bg - fg) * 0.072 && Math.max(...contrast) < 0.28 * Math.abs(bg - fg))))
      return;

    for (let j = Math.max(0, y - 2); j < Math.min(height, v + 3) && edges.length < 512; j++) {
      for (let i = Math.max(0, x - 3); i < Math.min(width, u + 3) && edges.length < 512; i++) {
        const p = at(i, j), ink = (bg - p) * sign;
        if (ink < 14 || ink <= 0.21 * Math.abs(bg - fg)) continue;
        if (i >= x && i < u && j >= y && j < v) {
          const k = Math.floor((j - y) / b) * cols + Math.floor((i - x) / b);
          if (Math.abs(values[k] - p) <= 10 || coverage[k] < 0.075) continue;
        }
        const near = [at(Math.max(0, i - 1), j), p, at(Math.min(width - 1, i + 1), j)];
        if (Math.max(...near) - Math.min(...near) >= 16) edges.push([i, j, p]);
      }
    }
    const box = [x, y, u, v];
    return { box, block: b, phase: [x % b, y % b], cols, rows, bg, fg, values, coverage, intact,
             estimate: estimate(box, b, bg, fg, contrast), edges, source: manual ? "manual" : "auto", reasons };
  }

  if (manual) return [extract([...manual.box, manual.block])];
  const found = [];
  for (const box of strips()) {
    const region = extract(box);
    if (region) found.push(region);
    if (found.length > 500) throw new Error("候选区域过多，请按原尺寸裁切一行后再试。");
  }
  const keep = [];
  const score = (r) => r.intact * r.block ** 2;
  for (const region of found.sort((a, b) => score(b) - score(a))) {
    const [x, y, u, v] = region.box;
    const duplicate = keep.some(({ box: [a, b, c, d] }) =>
      Math.max(0, Math.min(u, c) - Math.max(x, a)) * Math.max(0, Math.min(v, d) - Math.max(y, b)) >
      0.45 * Math.min((u - x) * (v - y), (c - a) * (d - b)));
    if (!duplicate) keep.push(region);
  }
  return keep.sort((a, b) => a.box[1] - b.box[1] || a.box[0] - b.box[0]);
}

if (typeof module !== "undefined") module.exports = { scanGrid };
