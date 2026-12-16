// 每个工作进程复用一个独立的 WebAssembly 实例。只接收 Python 校验后的区域。
"use strict";
const fs = require("node:fs");
const readline = require("node:readline");
const createMosaic = require("./wasm/mosaic.js");

async function main() {
  const [font, index, dictionary] = process.argv.slice(2);
  const engine = await createMosaic();
  engine.FS.writeFile("/font", fs.readFileSync(font));
  let loaded = false;
  const lines = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  for await (const line of lines) {
    const { options } = JSON.parse(line);
    if (!loaded && (options.blind || options.tests?.length)) {
      engine.FS.writeFile("/dict", fs.readFileSync(dictionary));
      loaded = true;
    }
    const result = engine.ccall("analyze", "string", ["string", "number"], [line, Number(index)]);
    process.stdout.write(result + "\n");
  }
}

main().catch((error) => {
  process.stdout.write(JSON.stringify({ error: "通用引擎启动或计算失败，" + error.message }) + "\n");
  process.exitCode = 1;
  process.stdin.destroy();
});
