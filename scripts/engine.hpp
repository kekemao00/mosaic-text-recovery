// 两个渲染后端共用全部采样、排版、排序和替换计算。
#pragma once
#include "vendor/json.hpp"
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
using Dict = nlohmann::json;

static double sq(double v) { return v * v; }
static double rnd(double v) { return round(v * 10000.) / 10000.; }
static int ir(double v) { return int(lround(v)); }
// 检索以一个基本多文种平面字符为一格。词典允许包含其他字符，但不参与排名。
static string ns(const Text &s) {
    string out;
    for (char16_t c : s) {
        if (c < 0x80) {
            out.push_back(char(c));
            continue;
        }
        if (c >= 0x800) {
            out.push_back(char(0xe0 | (c >> 12)));
            out.push_back(char(0x80 | ((c >> 6) & 63)));
        } else {
            out.push_back(char(0xc0 | (c >> 6)));
        }
        out.push_back(char(0x80 | (c & 63)));
    }
    return out;
}

static Text str(const string &s) {
    Text out;
    for (size_t i = 0; i < s.size();) {
        unsigned char c = s[i++];
        if (c < 128) {
            out.push_back(c);
            continue;
        }
        if (c < 0xc2 || c > 0xf4)
            throw invalid_argument("需要有效的 UTF-8 编码");
        int n = c < 0xe0 ? 1 : c < 0xf0 ? 2 : 3;
        unsigned value = c & (63 >> n);
        for (int j = 0; j < n; j++) {
            if (i >= s.size() || (s[i] & 0xc0) != 0x80)
                throw invalid_argument("需要有效的 UTF-8 编码");
            value = (value << 6) | (s[i++] & 63);
        }
        if ((n == 2 && value < 0x800) || (n == 3 && value < 0x10000) ||
            (value >= 0xd800 && value < 0xe000) || value > 0x10ffff)
            throw invalid_argument("需要有效的 UTF-8 编码");
        out.push_back(value > 0xffff ? u'\ufffd' : char16_t(value));
    }
    return out;
}
static Vec arrayOf(Vec v) {
    for (double &n : v)
        n = rnd(n);
    return v;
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
    Grid(const Dict &r) : opt(r.at("options")) {
        b = r["block"].get<int>();
        cols = r["cols"].get<int>();
        rows = r["rows"].get<int>();
        left = r["box"][0].get<int>();
        top = r["box"][1].get<int>();
        bg = r["bg"].get<int>();
        fg = r["fg"].get<int>();
        sign = bg > fg ? 1 : -1;
        scale = abs(bg - fg) / 212.;
        count = rows * cols;
        obs = r["values"].get<Vec>();
        weights = r["coverage"].get<Vec>();
        if (b < 3 || b > 32 || rows < 1 || rows > 18 || cols < 1 || cols > 640 ||
            int(obs.size()) != count || int(weights.size()) != count || scale < 0.1)
            throw invalid_argument("不支持的网格或对比度");
        smooth = opt.value("smooth", true);
        bubble = r["estimate"]["bubble"].is_array();
        size0 = r["estimate"]["size"].get<double>();
        x0 = r["estimate"]["x"].get<double>();
        baseline0 = r["estimate"]["baseline"].get<double>();
        center = r["estimate"]["center"].get<double>();
        mean.resize(rows);
        for (int k = 0; k < count; k++) {
            obs[k] = sign * (bg - obs[k]);
            weights[k] = clamp(weights[k] * 1.7, .20, 1.);
            weight += weights[k];
            mean[k / cols] += obs[k] / cols;
        }
        if (!opt.value("ignore_edges", false))
            for (const auto &e : r["edges"])
                edges.push_back(
                    {e[0].get<int>(), e[1].get<int>(), double(sign * (bg - e[2].get<int>()))});
    }
    int end() const { return left + b * cols; }
    int col(int x) const { return int(floor(double(x - left) / b)); }
    double at(const char *key, double d) const { return opt.value(key, d); }
};

struct Layout {
    double size, x, step;
    int baseline;
    double space;
    int phase(double pos) const { return (ir(pos * 3) % 3 + 3) % 3; }
    int origin(double pos) const { return int(floor(ir(pos * 3) / 3.)); }
    double pos(int k) const { return x + step * k; }
    Dict json() const {
        return {{"size", rnd(size)}, {"x", rnd(x)}, {"step", rnd(step)},
                {"baseline", baseline}, {"space", rnd(space)}};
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

#ifdef __OBJC__
#include "coretext.hpp"
#else
#include "freetype.hpp"
#endif

// 只在当前工作进程复用本机字形，限制不同字号、背景叠加后的常驻内存。
static unique_ptr<Atlas> bank;
static string previous;
static Atlas &atlas(const Grid &g, double size) {
    string font = g.opt.at("font");
    bool smooth = g.smooth;
    string id = font + "|" + to_string(size) + "|" + to_string(g.bg) + "|" +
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
        return {{"loss", rnd(loss)}, {"mae", rnd(mae)}, {"rmse", rnd(rmse)},
                {"edge_rmse", rnd(edge)}, {"max_error", rnd(maxerr)}, {"simulated", arrayOf(std::move(gray))}};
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
    if (g.opt.contains("size"))
        return {g.at("size", 0)};
    if (g.opt.contains("sizes"))
        return g.opt["sizes"].get<Vec>();
    Vec v;
    int sz = clamp(ir(g.size0 * (g.smooth ? 1. : 1.26)), 8, 48);
    for (int off : {0, -1, 1, -2, 2, -3, 3})
        if (sz + off >= 8 && sz + off <= 48)
            v.push_back(sz + off);
    return v;
}

static Vec rangeOf(const Grid &g, const char *key, double lo, double hi, double delta) {
    if (g.opt.contains(key))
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
static Dict verify(const Grid &g, const Dict &candidates) {
    vector<Match> matches;
    for (const auto &s : candidates)
        matches.push_back({str(s.get<string>()), {}, {}});
    if (matches.empty())
        return Dict::object();
    auto sample = [&](Match &m, Atlas &a, Layout l) {
        auto r = simulate(g, l, m.text, a);
        if (r.loss < m.r.loss) {
            m.l = l;
            m.r = std::move(r);
        }
    };
    // 每句同样的粗搜范围，再在入选的局部精调。最终按同一版式复算。
    Vec trials = sizes(g);
    if (!g.opt.contains("size") && !g.opt.contains("sizes")) {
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
        double bx = g.at("x", g.x0);
        Vec xs = rangeOf(g, "x", max(0., round(bx) - min(8., ceil(g.b * .75))),
                         round(bx) + min(8., ceil(g.b * .75)), 1.);
        double center = round(g.center + .36 * size);
        Vec bs = rangeOf(g, "baseline", center - 3, center + 3, 1.);
        for (auto &m : matches) {
            double units = 0;
            for (char16_t c : m.text)
                units += c == u' ' ? g.at("space", size * .3) / size
                         : c < 128 ? a.get(c, 0).advance / size
                                   : 1.;
            if (!g.opt.contains("step") &&
                abs(units * size - (g.end() - bx)) > max(size * 2 + 2 * g.b, units * size * .15) &&
                size != trials[0])
                continue;
            double high = min(.32, max(.06, size * .33 / max(1., units)));
            auto steps = rangeOf(g, "step", size * .94, size * 1.075, high);
            if (!g.opt.contains("step"))
                steps.push_back(size);
            for (double step : steps)
                for (double x : xs)
                    for (double b : bs) {
                        sample(m, a, {size, x, step, ir(b), g.at("space", size * .3)});
                    }
        }
    }
    for (auto &m : matches) {
        auto &a = atlas(g, m.l.size);
        for (int pass = 0; pass < 2; pass++) {
            Layout l = m.l;
            double radius = pass ? .34 : 1.4;
            auto xs = rangeOf(g, "x", max(0., l.x - radius), l.x + radius, pass ? .085 : .35);
            auto steps = rangeOf(g, "step", l.step - (pass ? .08 : .4), l.step + (pass ? .08 : .4),
                                 pass ? .01 : .05);
            Vec spaces = {l.space};
            if (m.text.find(u' ') != Text::npos)
                spaces = rangeOf(g, "space", max(1., l.space - (pass ? .5 : 1.5)),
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
    Dict rows = Dict::array();
    for (int i = 0; i < int(matches.size()); i++) {
        auto &m = matches[i];
        auto shared = simulate(g, best, m.text, a);
        rows.push_back({{"text", ns(m.text)}, {"best_layout", m.l.json()},
                        {"best_loss", rnd(m.r.loss)}, {"wins", wins[i]}, {"shared", shared.json(g)}});
    }
    return {{"layout", best.json()}, {"smooth", g.smooth}, {"candidates", std::move(rows)},
            {"trials", perturb.size()}, {"ties", ties}};
}

#include "search.hpp"

static Dict handle(const Dict &request, const char *dict) {
    Grid g(request);
    Dict answer = Dict::object();
    const auto &opts = g.opt;
    const bool tests = opts.contains("tests") && !opts["tests"].empty();
    if (opts.at("blind").get<bool>() || tests) {
        auto &a = atlas(g, g.at("size", round(g.size0)));
        lex.load(dict, a, opts.at("font").get<string>());
        for (int i = 1; i <= 4; i++)
            answer["dictionary_counts"].push_back(lex.words[i].size());
    }
    // 独立搜索和带候选拟合分别执行，不能把给定文字回填到独立结果。
    if (opts.at("blind").get<bool>())
        answer["blind"] = search(g);
    if (!opts.at("candidates").empty()) {
        Dict result = verify(g, opts["candidates"]);
        if (!opts.contains("smooth")) {
            g.smooth = false;
            Dict alt = verify(g, opts["candidates"]);
            auto bestLoss = [](const Dict &r) { return r["candidates"][0]["best_loss"].get<double>(); };
            if (bestLoss(alt) < bestLoss(result))
                swap(alt, result);
            g.smooth = result["smooth"].get<bool>();
            result["other_render"] = {{"smooth", alt["smooth"]}, {"text", alt["candidates"][0]["text"]},
                                      {"loss", bestLoss(alt)}};
        }
        if (tests) {
            const auto &p = result["layout"];
            Layout l{p["size"].get<double>(), p["x"].get<double>(), p["step"].get<double>(),
                     p["baseline"].get<int>(), p["space"].get<double>()};
            for (const auto &test : opts["tests"])
                answer["tests"].push_back(substitution(g, l, test));
        }
        answer["verification"] = std::move(result);
    }
    if (bank && bank->bytes() > 128u * 1024 * 1024)
        bank.reset();
    return answer;
}

static string processLine(const string &line, const char *dict) {
    try {
        return handle(Dict::parse(line), dict).dump();
    } catch (const exception &e) {
        return Dict({{"error", e.what()}}).dump(-1, ' ', false, Dict::error_handler_t::replace);
    }
}
