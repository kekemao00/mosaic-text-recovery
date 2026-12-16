"use strict";
const el = (id) => document.getElementById(id);
const canvas = el("image");
const demo = JSON.parse(el("demoData").textContent);
const boxFields = ["left", "top", "right", "bottom", "block"];
const inputs = ["candidates", "word", "size", "length"];
let worker, workerURL, customFont, timer, exported, pending;
let gray, regions = [], drafts = [], selected = 0, generation = 0;
let autoBoxes = [];
let busy = false, loaded = false, hasDictionary = false;

function status(message, kind = "") {
  el("status").textContent = message;
  el("status").className = kind;
}

function gridChanged() {
  const r = regions[selected];
  return r && [...r.box, r.block].some((value, i) => {
    const input = el(boxFields[i]);
    return !input.value || +input.value !== value;
  });
}

function buttons() {
  const active = regions[selected] && !regions[selected].reasons.length && !busy && !gridChanged();
  el("verify").disabled = !active || !el("candidates").value.trim();
  el("search").disabled = !active;
  el("regions").disabled = busy || regions.length < 2;
  el("cancel").hidden = !busy;
  for (const id of ["apply", "detect"]) el(id).disabled = !gray || busy;
  for (const id of [...inputs, ...boxFields, "fontPick", "fontReset"]) el(id).disabled = busy;
  el("face").disabled = busy || !customFont;
  el("clear").disabled = !gray && !busy && !customFont && !inputs.some((id) => el(id).value);
  el("count").textContent = "每行一句 · " + sentences().length + " 句";
}

function resetWorker() {
  if (worker) worker.terminate();
  if (workerURL) URL.revokeObjectURL(workerURL);
  worker = workerURL = null;
  loaded = hasDictionary = false;
}

function cancel() {
  generation++;
  clearTimeout(timer);
  resetWorker();
  if (pending) pending(new Error("已停止计算。"));
  pending = null;
  busy = false;
  buttons();
}

function job(payload, transfer = []) {
  return new Promise((resolve, reject) => {
    if (!worker) {
      workerURL = URL.createObjectURL(new Blob([el("worker").textContent], { type: "text/javascript" }));
      worker = new Worker(workerURL);
    }
    pending = reject;
    const finish = (response, error) => {
      pending = null;
      clearTimeout(timer);
      if (error) {
        resetWorker();
        reject(new Error(error));
      } else resolve(response);
    };
    worker.onmessage = ({ data }) => finish(data, data.error);
    worker.onerror = () => finish(null, "当前环境无法启动计算模块，请在完整浏览器打开，或换用桌面版。");
    timer = setTimeout(() => finish(null, "本次计算超过两分钟，请按行裁小图片或减少候选。"), 120000);
    try {
      worker.postMessage(payload, transfer);
    } catch (error) {
      finish(null, error.message);
    }
  });
}

function hideResult() {
  el("report").replaceChildren();
  el("result").hidden = true;
  exported = null;
}

function sentences() {
  return [...new Set(el("candidates").value.split(/\r?\n/).filter((s) => s.trim()))];
}

function resizePreview() {
  if (canvas.hidden) return;
  const preview = el("preview");
  const style = getComputedStyle(preview);
  const width = preview.clientWidth - 2 * parseFloat(style.paddingLeft);
  const height = preview.clientHeight - 2 * parseFloat(style.paddingTop);
  const factor = Math.min(width / canvas.width, height / canvas.height, 4);
  canvas.style.width = canvas.width * factor + "px";
  markRegion();
}

function markRegion() {
  const r = regions[selected], mark = el("mark");
  mark.hidden = !r;
  if (!r) return;
  const [x, y, u, v] = r.box;
  const dx = canvas.clientWidth / canvas.width, dy = canvas.clientHeight / canvas.height;
  mark.style.left = canvas.offsetLeft + x * dx + "px";
  mark.style.top = canvas.offsetTop + y * dy + "px";
  mark.style.width = (u - x) * dx + "px";
  mark.style.height = (v - y) * dy + "px";
}

function choose(index) {
  hideResult();
  selected = index;
  el("regions").selectedIndex = index;
  const current = regions[index];
  const coords = current ? [...current.box, current.block] : [];
  boxFields.forEach((id, i) => el(id).value = coords[i] ?? "");
  inputs.forEach((id) => el(id).value = drafts[index]?.[id] ?? "");
  markRegion();
  if (!current) {
    status("未检出规则网格。请使用原始尺寸的图片，或手动填写区域。", "warn");
    el("adjust").open = true;
  } else if (current.reasons.length) {
    status("证据不足，" + current.reasons.join("、") + "。", "warn");
  } else {
    status((el("sample").hidden ? "已定位 " + regions.length + " 个区域" : "合成示例已就绪") +
      "，当前区域 " + current.cols + " 列 × " + current.rows + " 行。可复核候选或独立搜词。");
  }
  buttons();
}

function resetImage(resetFont) {
  gray = null;
  if (resetFont) {
    customFont = null;
    el("fontName").textContent = "Noto Sans SC";
    el("fontReset").hidden = true;
    el("face").value = "0";
  }
  regions = [];
  drafts = [];
  autoBoxes = [];
  selected = 0;
  canvas.hidden = el("mark").hidden = el("sample").hidden = true;
  canvas.width = canvas.height = 1;
  el("empty").hidden = false;
  el("filename").textContent = "建议使用未缩放的 PNG";
  el("regions").replaceChildren(new Option("尚未选图"));
  el("adjust").open = false;
  el("advanced").open = !!customFont;
  for (const id of [...boxFields, ...inputs, "picture", "font"]) el(id).value = "";
  hideResult();
}

function run(message, action) {
  if (busy) return;
  const current = ++generation;
  busy = true;
  hideResult();
  buttons();
  status(message, "busy");
  const valid = () => current === generation;
  return action(valid).catch((error) => {
    if (valid()) status(error.message || "处理失败，请更换图片后重试。", "warn");
  }).finally(() => {
    if (valid()) {
      busy = false;
      buttons();
    }
  });
}

async function scan(manual, valid, initial = false) {
  const copy = gray.slice();
  const { regions: found } = await job({
    scan: { gray: copy, width: canvas.width, height: canvas.height, manual },
  }, [copy.buffer]);
  if (!valid()) return;
  if (manual) {
    // 只替换当前行。保留自动定位时的坐标，以便恢复时找回每行的候选。
    regions[selected] = found[0];
  } else {
    const saved = new Map(autoBoxes.map((key, i) => [key, drafts[i]]));
    const previous = autoBoxes[selected];
    regions = found;
    autoBoxes = regions.map((r) => r.box.join(","));
    drafts = autoBoxes.map((key) => saved.get(key) || {});
    selected = Math.max(0, autoBoxes.indexOf(previous));
  }
  if (initial && !el("sample").hidden && regions.length) {
    drafts[0] = { candidates: demo.candidates.join("\n"), word: demo.word };
  }
  el("regions").replaceChildren(...regions.map((r, i) =>
    new Option("区域 " + (i + 1) + "　·　" + r.block + " px　·　(" + r.box[0] + ", " + r.box[1] + ")", i)));
  if (!regions.length) el("regions").add(new Option("未检出"));
  choose(selected);
}

function openImage(file) {
  cancel();
  el("picture").value = "";
  run("正在本机定位网格…", async (valid) => {
    if (file && (!/^image\/(png|jpeg|webp|bmp)$/.test(file.type) || file.size > 32 * 1024 * 1024))
      throw new Error("请选择不超过 32 MiB 的 PNG、JPEG、WebP 或 BMP 图片。");
    const image = new Image();
    const url = file ? URL.createObjectURL(file) : "data:image/png;base64," + demo.png;
    try {
      image.src = url;
      await image.decode();
    } catch {
      throw new Error("图片无法解码，请另存为原尺寸 PNG 后再试。");
    } finally {
      if (file) URL.revokeObjectURL(url);
    }
    if (!valid()) return;
    const { naturalWidth: w, naturalHeight: h } = image;
    if (!w || !h || w * h > 12000000 || Math.max(w, h) > 8192)
      throw new Error("网页支持 1200 万像素、单边至多 8192 像素。请按原尺寸裁切或使用命令行。");
    resetImage(!file);
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) throw new Error("浏览器可用内存不足，请裁成单行后再试。");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(image, 0, 0);
    const pixels = ctx.getImageData(0, 0, w, h).data;
    gray = new Uint8Array(w * h);
    for (let i = 0, j = 0; i < gray.length; i++, j += 4) {
      gray[i] = (19595 * pixels[j] + 38470 * pixels[j + 1] + 7471 * pixels[j + 2] + 32768) >> 16;
    }
    canvas.hidden = false;
    resizePreview();
    el("sample").hidden = !!file;
    el("empty").hidden = true;
    el("filename").textContent = (file?.name || "示例.png") + "　" + w + " × " + h + " px";
    await scan(null, valid, true);
  });
}

function number(id) {
  const input = el(id);
  // 计算期间控件禁用，直接校验数值而不依赖控件内置的表单校验。
  const value = Number(input.value);
  if (!input.value || !Number.isFinite(value) || value < +input.min || value > +input.max ||
      (input.step !== "any" && !Number.isInteger(value)))
    throw new Error(input.parentElement.textContent.trim() + "应在 " + input.min + " 到 " + input.max + " 之间。");
  return value;
}

function options(blind) {
  const candidates = blind ? [] : sentences();
  if (!blind && (!candidates.length || candidates.length > 100 ||
      candidates.some((s) => s.length > 96 || /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\ud800-\udfff]/.test(s))))
    throw new Error("请输入 1 至 100 句，每句至多 96 个可显示字符，暂不支持表情或控制符。");
  const result = { blind, candidates, tests: [], font: customFont ? "external" : "NotoSansSC-Regular" };
  if (el("size").value) result.size = number("size");
  if (blind && el("length").value) result.length = number("length");
  const word = el("word").value.trim();
  if (!blind && word) {
    const n = candidates[0].split(word).length - 1;
    if (!/^[\u4e00-\u9fff]{1,4}$/.test(word) || n < 1 || n > 6)
      throw new Error("检验词需要 1 至 4 个汉字，并在第一句中出现 1 至 6 次。");
    result.tests = [{ word, text: candidates[0] }];
  }
  return result;
}

function analyze(blind) {
  const label = blind ? "独立搜词" : "候选复核";
  run("正在本机执行" + label + "…", async (valid) => {
    const opts = options(blind);
    const region = { ...regions[selected], options: opts };
    const request = { region, index: number("face") };
    const transfer = [];
    if (!loaded) {
      request.wasm = el("wasmData").textContent;
      if (customFont) {
        request.custom = await customFont.arrayBuffer();
        transfer.push(request.custom);
      } else request.font = el("fontData").textContent;
    }
    if (!hasDictionary && (blind || opts.tests.length)) request.dictionary = el("dictionaryData").textContent;
    if (!valid()) return;
    const { result, dictionaryReady } = await job(request, transfer);
    if (!valid()) return;
    loaded = true;
    hasDictionary = dictionaryReady;
    if (result.error) throw new Error(result.error);
    const output = { ...region, ...result };
    el("resultName").textContent = label;
    if (blind) searchReport(output, el("report"));
    else verificationReport(output, el("report"));
    exported = { version: demo.version, engine: "portable", font_index: request.index,
      region: output, label: blind ? "仅供找词" : verdict(output)[0] };
    el("result").hidden = false;
    status(label + "已完成，结果仅适用于当前区域。");
    el("result").focus({ preventScroll: true });
    if (el("result").getBoundingClientRect().top > window.innerHeight * 0.45)
      el("result").scrollIntoView({ block: "start" });
  });
}

function changeFont(file) {
  if (file && (!/\.(otf|ttf|ttc)$/i.test(file.name) || !file.size || file.size > 64 * 1024 * 1024)) {
    status("请选择不超过 64 MiB 的 OTF、TTF 或 TTC 字体。", "warn");
    return;
  }
  resetWorker();
  customFont = file;
  el("fontName").textContent = file?.name || "Noto Sans SC";
  el("fontReset").hidden = !file;
  el("face").value = "0";
  el("font").value = "";
  edited();
}

function edited() {
  drafts[selected] = Object.fromEntries(inputs.map((id) => [id, el(id).value]));
  hideResult();
  if (gridChanged()) status("坐标已修改，请先应用网格或恢复自动定位。", "warn");
  else status(regions.length ? "参数已更新，请重新计算。" : gray ? "请手动选择区域。" : "请先选择一张图片。");
  buttons();
}

for (const id of [...inputs, ...boxFields]) el(id).oninput = edited;
el("face").oninput = () => { resetWorker(); edited(); };
el("fontPick").onclick = () => el("font").click();
el("fontReset").onclick = () => changeFont(null);
el("font").onchange = () => { if (el("font").files.length) changeFont(el("font").files[0]); };
el("regions").onchange = () => choose(el("regions").selectedIndex);
el("pick").onclick = () => el("picture").click();
el("picture").onchange = () => { if (el("picture").files.length) openImage(el("picture").files[0]); };
el("demo").onclick = () => openImage(null);
el("clear").onclick = () => {
  cancel();
  resetImage(true);
  status("请选择图片，或载入合成示例。");
  buttons();
};
el("cancel").onclick = () => { cancel(); status("已停止计算。"); };
el("verify").onclick = () => analyze(false);
el("search").onclick = () => analyze(true);
el("detect").onclick = () => run("正在重新定位…", (valid) => scan(null, valid));
el("apply").onclick = () => run("正在检查网格…", (valid) => {
  const [x, y, u, v, block] = boxFields.map((key) => el(key).value ? +el(key).value : NaN);
  return scan({ box: [x, y, u, v], block }, valid);
});
canvas.onclick = (e) => {
  if (busy) return;
  const box = canvas.getBoundingClientRect();
  const x = (e.clientX - box.left) * canvas.width / box.width;
  const y = (e.clientY - box.top) * canvas.height / box.height;
  const index = regions.findIndex(({ box: [a, b, c, d] }) => x >= a && x < c && y >= b && y < d);
  if (index >= 0) choose(index);
};
new ResizeObserver(resizePreview).observe(el("preview"));
document.addEventListener("paste", (e) => {
  const file = Array.from(e.clipboardData?.files || []).find((f) => f.type.startsWith("image/"));
  if (file) { e.preventDefault(); openImage(file); }
});
for (const name of ["dragover", "drop", "dragleave"]) {
  document.addEventListener(name, (e) => {
    e.preventDefault();
    el("drop").classList.toggle("over", name === "dragover");
    if (name === "drop" && e.dataTransfer.files.length) openImage(e.dataTransfer.files[0]);
  });
}
el("download").onclick = () => {
  if (!exported) return;
  const a = make("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(exported, null, 2)], { type: "application/json" }));
  a.download = "mosaic-region-" + (selected + 1) + ".json";
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
};
for (const id of ["help", "license"]) {
  el(id).onclick = () => {
    el("dialogTitle").textContent = el(id).textContent;
    el("legal").hidden = id !== "license";
    el("instructions").hidden = id === "license";
    el("info").showModal();
    el("info").scrollTop = 0;
  };
}
el("close").onclick = () => el("info").close();
openImage(null);
