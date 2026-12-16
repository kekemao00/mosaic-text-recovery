// 字体和词典只来自调用方创建的内存文件。每个实例固定一个字面。
#include "engine.hpp"
#include <emscripten/emscripten.h>

extern "C" EMSCRIPTEN_KEEPALIVE const char *analyze(const char *request, int index) {
    static string result;
    faceIndex = index;
    result = processLine(request, "/dict");
    return result.c_str();
}
