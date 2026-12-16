// 通用引擎在内存文件系统中使用调用方提供的字体。配置中的文字不能指定路径。
#include <ft2build.h>
#include FT_FREETYPE_H

static const char *fontPath = "/font";
static int faceIndex = 0;

class FontFace {
    FT_Library lib = nullptr;

  public:
    FT_Face face = nullptr;
    FontFace() {
        if (FT_Init_FreeType(&lib))
            throw runtime_error("无法启动 FreeType");
        if (FT_New_Face(lib, fontPath, faceIndex, &face)) {
            FT_Done_FreeType(lib);
            throw invalid_argument("无法打开字体，请检查字体文件和字面序号");
        }
    }
    ~FontFace() {
        FT_Done_Face(face);
        FT_Done_FreeType(lib);
    }
};

class Atlas {
    int contrast, wd, ht, up;
    bool hinted;
    FT_Face face;
    unordered_map<int, Glyph> cache;

  public:
    Atlas(const string &, double size, int bg, int fg, bool smooth)
        : contrast(abs(bg - fg)), hinted(smooth) {
        // 一个引擎进程只打开一个字面，字号、灰度或渲染策略变化时只替换字形缓存。
        static FontFace source;
        face = source.face;
        if (FT_Set_Char_Size(face, 0, ir(size * 64), 72, 72))
            throw invalid_argument("当前字体不支持该字号");
        up = int(ceil(size * .95));
        wd = int(ceil(size)) + 2;
        ht = up + int(ceil(size * .25));
    }

    bool supports(char16_t ch) const { return FT_Get_Char_Index(face, ch) != 0; }
    size_t bytes() const { return cache.size() * ((wd + 1) * (ht + 1) * 4 + 112); }

    const Glyph &get(char16_t ch, int phase) {
        int key = int(ch) * 3 + phase;
        auto it = cache.find(key);
        if (it != cache.end())
            return it->second;
        FT_UInt id = FT_Get_Char_Index(face, ch);
        if (!id)
            throw invalid_argument("当前字体缺字，请换字体或删除不支持的候选字符");
        FT_Vector shift{ir(phase * 64. / 3.), 0};
        FT_Set_Transform(face, nullptr, &shift);
        int flags = FT_LOAD_RENDER | FT_LOAD_NO_BITMAP | (hinted ? 0 : FT_LOAD_NO_HINTING);
        if (FT_Load_Glyph(face, id, flags))
            throw runtime_error("无法绘制当前字形");
        FT_GlyphSlot slot = face->glyph;
        const auto &bitmap = slot->bitmap;
        if (bitmap.width && bitmap.pixel_mode != FT_PIXEL_MODE_GRAY)
            throw invalid_argument("需要可绘制灰度轮廓的字体");
        // 字号较大时限制峰值。调用方仅在下一次取字前使用当前字形引用。
        if (bytes() >= 96u * 1024 * 1024)
            cache.clear();
        auto &g = cache[key];
        g.w = wd;
        g.h = ht;
        g.up = up;
        g.advance = slot->advance.x / 64.;
        g.integral.resize((wd + 1) * (ht + 1));
        for (int y = 0; y < ht; y++) {
            int j = y - up + slot->bitmap_top;
            int sum = 0;
            for (int x = 0; x < wd; x++) {
                int i = x - slot->bitmap_left;
                if (j >= 0 && j < int(bitmap.rows) && i >= 0 && i < int(bitmap.width))
                    sum += (bitmap.buffer[j * bitmap.pitch + i] * contrast + 127) / 255;
                g.integral[(y + 1) * (wd + 1) + x + 1] = g.integral[y * (wd + 1) + x + 1] + sum;
            }
        }
        return g;
    }
};
