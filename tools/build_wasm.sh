#!/bin/sh
# 发布包已含预编译模块。仅在修改通用 C++ 引擎后使用。
set -eu
cd "$(dirname "$0")/.."
mkdir -p scripts/wasm
em++ -std=c++17 -O3 -Wall -Wextra -Werror -fexceptions --no-entry \
  --use-port=freetype -sMODULARIZE -sEXPORT_NAME=createMosaic \
  -sINCOMING_MODULE_JS_API=wasmBinary -sENVIRONMENT=worker,node -sEXPORTED_RUNTIME_METHODS=FS,ccall \
  -sALLOW_MEMORY_GROWTH -sSTACK_SIZE=2MB -sMAXIMUM_MEMORY=512MB \
  -sDYNAMIC_EXECUTION=0 -sFILESYSTEM=1 \
  scripts/portable.cpp -o scripts/wasm/mosaic.js
chmod 644 scripts/wasm/mosaic.wasm
