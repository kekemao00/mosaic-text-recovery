"use strict";
// 网络版和离线版都从当前文档取得数据。按需展开词典，减少只比对候选时的内存开销。
let engine = null;
let dictionaryReady = false;
async function unpack(data) {
  const raw = atob(data);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < bytes.length; i++) bytes[i] = raw.charCodeAt(i);
  if (typeof DecompressionStream === "undefined") {
    throw new Error("当前浏览器缺少本地解压功能，请升级浏览器或使用桌面命令行。");
  }
  // 直接从内存启动流，避免 WebKit 在离线模式读取临时 Blob 时触发 I/O 错误。
  const stream = new Response(bytes).body.pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

self.onmessage = async ({ data }) => {
  try {
    if (data.scan) {
      const { gray, width, height, manual } = data.scan;
      self.postMessage({ regions: scanGrid(gray, width, height, manual) });
      return;
    }
    if (!engine) {
      engine = await createMosaic({ wasmBinary: await unpack(data.wasm) });
      const font = data.custom ? new Uint8Array(data.custom) : await unpack(data.font);
      engine.FS.writeFile("/font", font);
    }
    if (data.dictionary && !dictionaryReady) {
      engine.FS.writeFile("/dict", await unpack(data.dictionary));
      dictionaryReady = true;
    }
    const raw = engine.ccall("analyze", "string", ["string", "number"], [JSON.stringify(data.region), data.index]);
    self.postMessage({ result: JSON.parse(raw), dictionaryReady });
  } catch (e) {
    self.postMessage({ error: e.message || "本机内存不足或计算模块加载失败，请逐行处理。" });
  }
};
