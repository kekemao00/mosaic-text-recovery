// macOS 字形后端，保留系统字体与原生平滑选项。
class Atlas {
    int bg, wd, ht, up, margin = 6;
    vector<unsigned char> pixels;
    CTFontRef font = nullptr;
    CGContextRef ctx = nullptr;
    unordered_map<int, Glyph> cache;

  public:
    Atlas(const string &fontName, double size, int bg, int fg, bool smooth) : bg(bg) {
        NSString *name = [NSString stringWithUTF8String:fontName.c_str()];
        up = ceil(size * .95);
        wd = ceil(size) + 2;
        ht = up + ceil(size * .25);
        int width = wd + 2 * margin, height = ht + 2 * margin;
        pixels.resize(width * height * 4);
        font = CTFontCreateWithName((__bridge CFStringRef)name, size, nullptr);
        if (!font)
            throw invalid_argument("字体创建失败");
        NSString *actual = CFBridgingRelease(CTFontCopyPostScriptName(font));
        if (![actual isEqualToString:name]) {
            CFRelease(font);
            throw invalid_argument("未找到指定字体，请用本机已安装字体的 PostScript 名称");
        }
        auto cs = CGColorSpaceCreateDeviceRGB();
        ctx = CGBitmapContextCreate(pixels.data(), width, height, 8, width * 4, cs,
                                    kCGImageAlphaPremultipliedLast);
        CGColorSpaceRelease(cs);
        if (!ctx) {
            CFRelease(font);
            throw runtime_error("无法创建字形画布");
        }
        CGContextSetRGBFillColor(ctx, fg / 255., fg / 255., fg / 255., 1);
        CGContextSetAllowsFontSmoothing(ctx, true);
        CGContextSetShouldSmoothFonts(ctx, smooth);
        CGContextSetAllowsFontSubpixelPositioning(ctx, true);
        CGContextSetShouldSubpixelPositionFonts(ctx, true);
    }
    ~Atlas() {
        CGContextRelease(ctx);
        CFRelease(font);
    }
    const Glyph &get(char16_t ch, int phase) {
        int key = int(ch) * 3 + phase;
        auto it = cache.find(key);
        if (it != cache.end())
            return it->second;
        CGGlyph gid = 0;
        UniChar uc = ch;
        if (!CTFontGetGlyphsForCharacters(font, &uc, &gid, 1) || !gid)
            throw invalid_argument("当前字体缺字，请换字体或删除不支持的候选字符");
        auto &g = cache[key];
        g.w = wd;
        g.h = ht;
        g.up = up;
        g.advance = CTFontGetAdvancesForGlyphs(font, kCTFontOrientationHorizontal, &gid, nullptr, 1);
        uint32_t rgba = 0xff000000u | unsigned(bg) * 0x010101u;
        for (size_t i = 0; i < pixels.size(); i += 4)
            memcpy(pixels.data() + i, &rgba, 4);
        auto where = CGPointMake(margin + phase / 3., margin + ht - up);
        CTFontDrawGlyphs(font, &gid, &where, 1, ctx);
        g.integral.resize((wd + 1) * (ht + 1));
        for (int j = 0; j < ht; j++) {
            int sum = 0;
            for (int i = 0; i < wd; i++) {
                sum += abs(bg - int(pixels[((j + margin) * (wd + 2 * margin) + i + margin) * 4]));
                g.integral[(j + 1) * (wd + 1) + i + 1] = g.integral[j * (wd + 1) + i + 1] + sum;
            }
        }
        return g;
    }
    bool supports(char16_t ch) const {
        UniChar uc = ch;
        CGGlyph gid;
        return CTFontGetGlyphsForCharacters(font, &uc, &gid, 1) && gid;
    }
    size_t bytes() const { return cache.size() * ((wd + 1) * (ht + 1) * 4 + 112); }
};
