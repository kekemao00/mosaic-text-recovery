// macOS 字形计算与检索。只接受由本地入口整理过的逐行 JSON。
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <CoreText/CoreText.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <numeric>
#include <set>
#include <sstream>
#include <stdexcept>
#include <unordered_map>
#include <vector>

using namespace std;
using Text = u16string;
using Vec = vector<double>;
using Dict = NSDictionary *;
using List = NSMutableArray *;

static double sq(double v) { return v * v; }
static double rnd(double v) { return round(v * 10000.) / 10000.; }
static int ir(double v) { return int(lround(v)); }
static NSString *ns(const Text &s) {
    return [NSString stringWithCharacters:(const UniChar *)s.data() length:s.size()];
}
static Text str(NSString *s) {
    Text result([s length], 0);
    [s getCharacters:(UniChar *)result.data() range:NSMakeRange(0, result.size())];
    return result;
}
static Vec numbers(NSArray *a) {
    Vec v;
    for (NSNumber *n in a)
        v.push_back(n.doubleValue);
    return v;
}
static NSArray *arrayOf(const Vec &v) {
    List list = [NSMutableArray array];
    for (double x : v)
        [list addObject:@(rnd(x))];
    return list;
}
static bool han(char16_t ch) { return ch >= 0x4e00 && ch <= 0x9fff; }

struct Edge {
    int x, y;
    double value;
};
struct Grid {
    int left, top, b, cols, rows, bg, fg, sign, count;
    double weight = 0, scale, size0, x0, baseline0, center;
    Vec obs, weights, mean;
    vector<Edge> edges;
    bool smooth = true, bubble = false;
    Dict opt;
    Grid(Dict r) : opt(r[@"options"]) {
        b = [r[@"block"] intValue];
        cols = [r[@"cols"] intValue];
        rows = [r[@"rows"] intValue];
        left = [r[@"box"][0] intValue];
        top = [r[@"box"][1] intValue];
        bg = [r[@"bg"] intValue];
        fg = [r[@"fg"] intValue];
        sign = bg > fg ? 1 : -1;
        scale = abs(bg - fg) / 212.;
        count = rows * cols;
        obs = numbers(r[@"values"]);
        weights = numbers(r[@"coverage"]);
        if (b < 3 || b > 32 || rows < 1 || rows > 18 || cols < 1 || cols > 640 ||
            int(obs.size()) != count || int(weights.size()) != count || scale < 0.1)
            throw invalid_argument("不支持的网格或对比度");
        smooth = at(@"smooth", 1.);
        bubble = [r[@"estimate"][@"bubble"] isKindOfClass:[NSArray class]];
        size0 = [r[@"estimate"][@"size"] doubleValue];
        x0 = [r[@"estimate"][@"x"] doubleValue];
        baseline0 = [r[@"estimate"][@"baseline"] doubleValue];
        center = [r[@"estimate"][@"center"] doubleValue];
        mean.resize(rows);
        for (int k = 0; k < count; k++) {
            obs[k] = sign * (bg - obs[k]);
            weights[k] = clamp(weights[k] * 1.7, .20, 1.);
            weight += weights[k];
            mean[k / cols] += obs[k] / cols;
        }
        if (![opt[@"ignore_edges"] boolValue])
            for (NSArray *e in r[@"edges"])
                edges.push_back(
                    {[e[0] intValue], [e[1] intValue], double(sign * (bg - [e[2] intValue]))});
    }
    int end() const { return left + b * cols; }
    int col(int x) const { return int(floor(double(x - left) / b)); }
    double at(NSString *key, double d) const { return opt[key] ? [opt[key] doubleValue] : d; }
};

struct Layout {
    double size, x, step;
    int baseline;
    double space;
    int phase(double pos) const { return (ir(pos * 3) % 3 + 3) % 3; }
    int origin(double pos) const { return int(floor(ir(pos * 3) / 3.)); }
    double pos(int k) const { return x + step * k; }
    Dict json() const {
        return @{
            @"size" : @(rnd(size)),
            @"x" : @(rnd(x)),
            @"step" : @(rnd(step)),
            @"baseline" : @(baseline),
            @"space" : @(rnd(space))
        };
    }
};

struct Glyph {
    int w = 0, h = 0, up = 0;
    double advance = 0;
    // 以字形左上角为原点建立积分图，整块灰度查询只需要四个角。
    vector<uint32_t> integral;
    int sum(int x, int y, int right, int bottom) const {
        x = clamp(x, 0, w);
        right = clamp(right, 0, w);
        y = clamp(y + up, 0, h);
        bottom = clamp(bottom + up, 0, h);
        if (x >= right || y >= bottom)
            return 0;
        const uint32_t *a = integral.data() + y * (w + 1), *b = integral.data() + bottom * (w + 1);
        return int(b[right] - b[x] - a[right] + a[x]);
    }
};

class Atlas {
    int bg, wd, ht, up, margin = 6;
    vector<unsigned char> pixels;
    CTFontRef font = nullptr;
    CGContextRef ctx = nullptr;
    unordered_map<int, Glyph> cache;

  public:
    Atlas(NSString *name, double size, int bg, int fg, bool smooth) : bg(bg) {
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

// 只在当前工作进程复用本机字形，限制不同字号、背景叠加后的常驻内存。
static unique_ptr<Atlas> bank;
static string previous;
static Atlas &atlas(const Grid &g, double size) {
    NSString *font = g.opt[@"font"] ?: @"PingFangSC-Regular";
    bool smooth = g.smooth;
    string id = string([font UTF8String]) + "|" + to_string(size) + "|" + to_string(g.bg) + "|" +
                to_string(g.fg) + "|" + to_string(smooth);
    if (!bank || previous != id) {
        bank = make_unique<Atlas>(font, size, g.bg, g.fg, smooth);
        previous = id;
    }
    return *bank;
}

struct Result {
    double loss = 1e18, mae = 0, rmse = 0, maxerr = 0, edge = 0;
    Vec pred;
    Dict json(const Grid &g) const {
        Vec gray = pred;
        for (auto &v : gray)
            v = clamp(g.bg - g.sign * v, 0., 255.);
        return @{
            @"loss" : @(rnd(loss)),
            @"mae" : @(rnd(mae)),
            @"rmse" : @(rnd(rmse)),
            @"edge_rmse" : @(rnd(edge)),
            @"max_error" : @(rnd(maxerr)),
            @"simulated" : arrayOf(gray)
        };
    }
};

static double advance(char16_t c, const Glyph &a, const Layout &l) {
    if (c == u' ')
        return l.space;
    if (c < 128)
        return a.advance;
    return l.step;
}

static void addGlyph(const Grid &g, const Layout &l, const Glyph &a, int x, Vec &pred,
                     double factor = 1) {
    int i0 = max(0, g.col(x)), i1 = min(g.cols - 1, g.col(x + a.w - 1));
    for (int j = 0; j < g.rows; j++) {
        int y = g.top + g.b * j - l.baseline;
        for (int i = i0; i <= i1; i++) {
            int dx = g.left + i * g.b - x;
            pred[j * g.cols + i] += factor * a.sum(dx, y, dx + g.b, y + g.b) / sq(g.b);
        }
    }
}

static Result simulate(const Grid &g, const Layout &l, const Text &text, Atlas &a,
                       Vec *positions = nullptr) {
    Result r;
    r.pred.assign(g.count, 0.);
    double x = l.x, se = 0, edgeErr = 0;
    Vec edge(g.edges.size());
    for (char16_t c : text) {
        if (positions)
            positions->push_back(x);
        auto &ch = a.get(c, l.phase(x));
        int left = l.origin(x);
        addGlyph(g, l, ch, left, r.pred);
        for (size_t j = 0; j < edge.size(); j++) {
            auto e = g.edges[j];
            int col = e.x - left, row = e.y - l.baseline;
            edge[j] += ch.sum(col, row, col + 1, row + 1);
        }
        x += advance(c, ch, l);
    }
    if (positions)
        positions->push_back(x);
    for (int k = 0; k < g.count; k++) {
        double d = abs(g.obs[k] - r.pred[k]);
        se += g.weights[k] * sq(d);
        r.mae += d;
        r.rmse += d * d;
        r.maxerr = max(r.maxerr, d);
    }
    for (size_t j = 0; j < edge.size(); j++) {
        double diff = edge[j] - g.edges[j].value;
        r.edge += sq(diff);
        edgeErr += min(sq(diff), sq(90 * g.scale));
    }
    r.edge = sqrt(r.edge / max<size_t>(1, edge.size()));
    r.mae /= g.count;
    r.rmse = sqrt(r.rmse / g.count);
    // 超出采样范围的长句不能凭局部吻合取胜。标点可能只占字框左侧。
    double excess = max(0., x - g.end() - l.size * .78) + max(0., g.left - l.x - .72 * l.size);
    r.loss = sqrt((se + edgeErr / 36.) / g.weight + sq(excess * 1.7 * g.scale));
    return r;
}

static Vec sizes(const Grid &g) {
    if (g.opt[@"size"])
        return {g.at(@"size", 0)};
    if (g.opt[@"sizes"])
        return numbers(g.opt[@"sizes"]);
    Vec v;
    int sz = clamp(ir(g.size0 * (g.smooth ? 1. : 1.26)), 8, 48);
    for (int off : {0, -1, 1, -2, 2, -3, 3})
        if (sz + off >= 8 && sz + off <= 48)
            v.push_back(sz + off);
    return v;
}

static Vec rangeOf(const Grid &g, NSString *key, double lo, double hi, double delta) {
    if (g.opt[key])
        return {g.at(key, 0)};
    Vec r;
    for (double v = lo; v <= hi + 1e-6; v += delta)
        r.push_back(v);
    return r;
}

struct Match {
    Text text;
    Layout l{};
    Result r;
};
static NSDictionary *verify(const Grid &g, NSArray *candidates) {
    vector<Match> matches;
    for (NSString *s in candidates)
        matches.push_back({str(s), {}, {}});
    if (matches.empty())
        return @{};
    auto sample = [&](Match &m, Atlas &a, Layout l) {
        auto r = simulate(g, l, m.text, a);
        if (r.loss < m.r.loss) {
            m.l = l;
            m.r = std::move(r);
        }
    };
    // 每句同样的粗搜范围，再在入选的局部精调。最终按同一版式复算。
    Vec trials = sizes(g);
    if (!g.opt[@"size"] && !g.opt[@"sizes"]) {
        for (auto &m : matches) {
            double units = 0.;
            for (auto c : m.text)
                units += c == u' ' ? .30 : c < 128 ? .55 : 1.;
            int est = ir((g.end() - g.x0 - .32 * g.b) / units);
            for (int sz = est - 2; sz <= est + 2; sz++)
                if (sz >= 8 && sz <= 48 && find(trials.begin(), trials.end(), sz) == trials.end())
                    trials.push_back(sz);
        }
    }
    for (double size : trials) {
        auto &a = atlas(g, size);
        double bx = g.at(@"x", g.x0);
        Vec xs = rangeOf(g, @"x", max(0., round(bx) - min(8., ceil(g.b * .75))),
                         round(bx) + min(8., ceil(g.b * .75)), 1.);
        double center = round(g.center + .36 * size);
        Vec bs = rangeOf(g, @"baseline", center - 3, center + 3, 1.);
        for (auto &m : matches) {
            double units = 0;
            for (char16_t c : m.text)
                units += c == u' ' ? g.at(@"space", size * .3) / size
                         : c < 128 ? a.get(c, 0).advance / size
                                   : 1.;
            if (!g.opt[@"step"] &&
                abs(units * size - (g.end() - bx)) > max(size * 2 + 2 * g.b, units * size * .15) &&
                size != trials[0])
                continue;
            double high = min(.32, max(.06, size * .33 / max(1., units)));
            auto steps = rangeOf(g, @"step", size * .94, size * 1.075, high);
            if (!g.opt[@"step"])
                steps.push_back(size);
            for (double step : steps)
                for (double x : xs)
                    for (double b : bs) {
                        sample(m, a, {size, x, step, ir(b), g.at(@"space", size * .3)});
                    }
        }
    }
    for (auto &m : matches) {
        auto &a = atlas(g, m.l.size);
        for (int pass = 0; pass < 2; pass++) {
            Layout l = m.l;
            double radius = pass ? .34 : 1.4;
            auto xs = rangeOf(g, @"x", max(0., l.x - radius), l.x + radius, pass ? .085 : .35);
            auto steps = rangeOf(g, @"step", l.step - (pass ? .08 : .4), l.step + (pass ? .08 : .4),
                                 pass ? .01 : .05);
            Vec spaces = {l.space};
            if (m.text.find(u' ') != Text::npos)
                spaces = rangeOf(g, @"space", max(1., l.space - (pass ? .5 : 1.5)),
                                 l.space + (pass ? .5 : 1.5), pass ? .125 : .5);
            for (double x : xs)
                for (double sp : steps)
                    for (double space : spaces)
                        sample(m, a, {l.size, x, sp, l.baseline, space});
        }
    }
    // 局部精调可能错过另一句发现的版式。交叉回测，确保各自最佳误差不高于共用版式误差。
    vector<Layout> sharedLayouts;
    for (auto &m : matches)
        sharedLayouts.push_back(m.l);
    for (auto l : sharedLayouts) {
        auto &a = atlas(g, l.size);
        for (auto &m : matches)
            sample(m, a, l);
    }
    stable_sort(matches.begin(), matches.end(), [](auto &a, auto &b) { return a.r.loss < b.r.loss; });
    Layout best = matches.front().l;
    auto &a = atlas(g, best.size);
    vector<Layout> perturb = {best};
    for (double d : {-1., 1.}) {
        Layout l = best;
        l.x += d / 3.;
        perturb.push_back(l);
        l = best;
        l.step += d / (3. * max<size_t>(1, matches.front().text.size() - 1));
        perturb.push_back(l);
        l = best;
        l.baseline += ir(d);
        perturb.push_back(l);
    }
    vector<int> wins(matches.size());
    int ties = 0;
    for (auto l : perturb) {
        vector<pair<double, int>> losses;
        for (int i = 0; i < int(matches.size()); i++)
            losses.emplace_back(simulate(g, l, matches[i].text, a).loss, i);
        sort(losses.begin(), losses.end());
        if (losses.size() > 1 && losses[1].first - losses[0].first < .02)
            ties++;
        else
            wins[losses[0].second]++;
    }
    List rows = [NSMutableArray array];
    for (int i = 0; i < int(matches.size()); i++) {
        auto &m = matches[i];
        auto shared = simulate(g, best, m.text, a);
        [rows addObject:@{
            @"text" : ns(m.text),
            @"best_layout" : m.l.json(),
            @"best_loss" : @(rnd(m.r.loss)),
            @"wins" : @(wins[i]),
            @"shared" : shared.json(g)
        }];
    }
    return @{
        @"layout" : best.json(),
        @"smooth" : @(g.smooth),
        @"candidates" : rows,
        @"trials" : @(perturb.size()),
        @"ties" : @(ties)
    };
}

#include "search.hpp"

static Dict handle(Dict request, const char *dict) {
    Grid g(request);
    NSMutableDictionary *answer = [NSMutableDictionary dictionary];
    auto opts = g.opt;
    if ([opts[@"blind"] boolValue] || [opts[@"tests"] count]) {
        auto &a = atlas(g, g.at(@"size", round(g.size0)));
        lex.load(dict, a, opts[@"font"] ?: @"PingFangSC-Regular");
        List counts = [NSMutableArray array];
        for (int i = 1; i <= 4; i++)
            [counts addObject:@(lex.words[i].size())];
        answer[@"dictionary_counts"] = counts;
    }
    // 独立搜索和带候选拟合分别执行，不能把给定文字回填到独立结果。
    if ([opts[@"blind"] boolValue])
        answer[@"blind"] = search(g);
    if ([opts[@"candidates"] count]) {
        Dict result = verify(g, opts[@"candidates"]);
        if (!opts[@"smooth"]) {
            g.smooth = false;
            Dict alt = verify(g, opts[@"candidates"]);
            auto bestLoss = [](Dict r) { return [r[@"candidates"][0][@"best_loss"] doubleValue]; };
            if (bestLoss(alt) < bestLoss(result))
                swap(alt, result);
            g.smooth = [result[@"smooth"] boolValue];
            NSMutableDictionary *details = [result mutableCopy];
            details[@"other_render"] = @{
                @"smooth" : alt[@"smooth"],
                @"text" : alt[@"candidates"][0][@"text"],
                @"loss" : @(bestLoss(alt))
            };
            result = details;
        }
        answer[@"verification"] = result;
        if ([opts[@"tests"] count]) {
            List tests = [NSMutableArray array];
            for (Dict test in opts[@"tests"]) {
                Dict p = result[@"layout"];
                Layout l{[p[@"size"] doubleValue],
                         [p[@"x"] doubleValue],
                         [p[@"step"] doubleValue],
                         [p[@"baseline"] intValue],
                         [p[@"space"] doubleValue]};
                [tests addObject:substitution(g, l, test)];
            }
            answer[@"tests"] = tests;
        }
    }
    if (bank && bank->bytes() > 128u * 1024 * 1024)
        bank.reset();
    return answer;
}

int main(int argc, char **argv) {
    if (argc != 2)
        return 2;
    string line;
    while (getline(cin, line)) {
        @autoreleasepool {
            Dict reply;
            try {
                NSData *data = [NSData dataWithBytes:line.data() length:line.size()];
                id request = [NSJSONSerialization JSONObjectWithData:data options:0 error:nullptr];
                if (![request isKindOfClass:[NSDictionary class]])
                    throw invalid_argument("请求格式不正确");
                reply = handle(request, argv[1]);
            } catch (const exception &e) {
                reply = @{@"error" : [NSString stringWithUTF8String:e.what()]};
            }
            NSData *answer = [NSJSONSerialization dataWithJSONObject:reply options:0 error:nullptr];
            if (answer)
                cout.write((const char *)answer.bytes, answer.length);
            else
                cout << "{\"error\":\"计算结果无效\"}";
            cout << endl;
        }
    }
}
