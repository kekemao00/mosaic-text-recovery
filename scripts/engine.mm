// macOS 字形计算与检索。只接受由本地入口整理过的逐行 JSON。
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <CoreText/CoreText.h>
#include "engine.hpp"

int main(int argc, char **argv) {
    if (argc != 2)
        return 2;
    string line;
    while (getline(cin, line)) {
        @autoreleasepool {
            cout << processLine(line, argv[1]) << endl;
        }
    }
}
