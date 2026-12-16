// 字典只提供检索范围与频率。频率不参与整句的色块误差或同词替换排名。
struct Word {
    Text text;
    int freq;
    array<int, 4> ids{};
    double prior = 0.;
};
struct Lexicon {
    vector<Word> words[5];
    vector<char16_t> chars;
    array<int, 65536> ids{};
    string loaded;
    void load(const char *path, Atlas &atlas, NSString *font) {
        string key = string(path) + "|" + [font UTF8String];
        if (key == loaded)
            return;
        loaded.clear();
        chars.clear();
        ids.fill(-1);
        for (auto &v : words)
            v.clear();
        ifstream f(path);
        if (!f)
            throw runtime_error("无法读取词典");
        string line;
        unordered_map<Text, int> counts;
        while (getline(f, line)) {
            auto pos = line.find_first_of(" \t\r");
            string word = line.substr(0, pos);
            if (word.empty() || word.size() > 12)
                continue;
            @autoreleasepool {
                NSString *s = [NSString stringWithUTF8String:word.c_str()];
                if (!s)
                    throw invalid_argument("词典需要 UTF-8 编码");
                Text t = str(s);
                if (t.size() <= 4 && !t.empty() && all_of(t.begin(), t.end(), han)) {
                    int freq = pos == string::npos ? 1 : int(clamp(atof(line.c_str() + pos), 1., 1e9));
                    counts[t] = max(freq, counts[t]);
                }
            }
        }
        if (counts.empty())
            throw invalid_argument("词典缺少一至四字的中文词条");
        for (auto &item : counts) {
            for (auto c : item.first)
                if (ids[c] == -1) {
                    if (!atlas.supports(c)) {
                        ids[c] = -2;
                        continue;
                    }
                    ids[c] = int(chars.size());
                    chars.push_back(c);
                }
        }
        for (char16_t c : Text(u"，。！？、：；（）“”　")) {
            if (!atlas.supports(c))
                continue;
            ids[c] = int(chars.size());
            chars.push_back(c);
            counts[Text(1, c)] = (c == u'，' || c == u'。') ? 60000 : 3000;
        }
        for (char16_t c : chars)
            counts.try_emplace(Text(1, c), 1);
        double total = 0;
        for (auto &[t, freq] : counts) {
            Word w{t, freq};
            bool valid = true;
            for (size_t k = 0; k < t.size(); k++) {
                w.ids[k] = ids[t[k]];
                if (w.ids[k] < 0)
                    valid = false;
            }
            if (valid) {
                words[t.size()].push_back(w);
                total += freq;
            }
        }
        for (auto &v : words) {
            for (auto &w : v)
                w.prior = log(total / w.freq);
            sort(v.begin(), v.end(), [](const Word &a, const Word &b) {
                return a.freq != b.freq ? a.freq > b.freq : a.text < b.text;
            });
        }
        loaded = key;
    }
} lex;

struct Slot {
    int first, last, per;
    vector<float> values;
    vector<pair<int, int>> edges;
    Slot(const Grid &g, const Layout &l, double pos, Atlas &a, const vector<char16_t> &chars) {
        int left = l.origin(pos), phase = l.phase(pos);
        first = clamp(g.col(left), 0, g.cols);
        last = clamp(g.col(left + int(ceil(l.size)) + 1) + 1, first, g.cols);
        per = (last - first) * g.rows + 1;
        values.resize(size_t(per) * chars.size());
        for (size_t k = 0; k < g.edges.size(); k++)
            if (g.edges[k].x >= left && g.edges[k].x < l.origin(pos + l.step))
                edges.emplace_back(k, g.edges[k].x - left);
        for (size_t id = 0; id < chars.size(); id++) {
            auto &ch = a.get(chars[id], phase);
            float *dst = values.data() + id * per;
            for (int i = first; i < last; i++) {
                int dx = g.left + i * g.b - left;
                for (int j = 0; j < g.rows; j++) {
                    int dy = g.top + j * g.b - l.baseline;
                    *dst++ = float(ch.sum(dx, dy, dx + g.b, dy + g.b) / sq(g.b));
                }
            }
            double err = 0;
            for (auto [k, x] : edges) {
                int y = g.edges[k].y - l.baseline;
                err += min(sq(ch.sum(x, y, x + 1, y + 1) - g.edges[k].value), sq(85 * g.scale));
            }
            *dst = float(err / 36.);
        }
    }
    const float *get(int k) const { return values.data() + size_t(k) * per; }
};

struct Replacement {
    vector<unique_ptr<Slot>> slots;
    vector<int> indices;
    Vec base;
    int first, last;
    Replacement(const Grid &g, const Layout &l, Atlas &a, const Vec &pos, int at, int len,
                const Vec &pred, const Text &original)
        : base(pred) {
        for (int i = at; i < at + len; i++) {
            slots.emplace_back(make_unique<Slot>(g, l, pos[i], a, lex.chars));
            auto &ch = a.get(original[i], l.phase(pos[i]));
            addGlyph(g, l, ch, l.origin(pos[i]), base, -1);
        }
        first = max(0, g.col(l.origin(pos[at])));
        last = min(g.cols, g.col(l.origin(pos[at + len]) - 1) + 1);
        for (int col = first; col < last; col++)
            for (int j = 0; j < g.rows; j++)
                indices.push_back(j * g.cols + col);
        if (indices.empty())
            throw invalid_argument("替换词未覆盖采样区");
    }
    void delta(const Grid &g, const Word &w, Vec &trial, const Vec &ref) const {
        for (int k : indices)
            trial[k] += base[k] - ref[k];
        for (size_t i = 0; i < slots.size(); i++) {
            auto &slot = *slots[i];
            auto p = slot.get(w.ids[i]);
            for (int col = slot.first; col < min(slot.last, last); col++)
                for (int j = 0; j < g.rows; j++)
                    trial[j * g.cols + col] += *p++;
        }
    }
};

static Dict substitution(const Grid &g, Layout l, Dict request) {
    Text text = str(request[@"text"]), word = str(request[@"word"]);
    auto &a = atlas(g, l.size);
    Vec pos;
    auto ref = simulate(g, l, text, a, &pos).pred;
    int len = int(word.size());
    vector<Replacement> spans;
    List starts = [NSMutableArray array];
    set<int> active;
    for (size_t i = 0; (i = text.find(word, i)) != Text::npos; i += len) {
        [starts addObject:@(i + 1)];
        spans.emplace_back(g, l, a, pos, int(i), len, ref, text);
        active.insert(spans.back().indices.begin(), spans.back().indices.end());
    }
    if (spans.empty())
        throw invalid_argument("替换词不在句中");
    // 只用所有待测位置以外的色块估计系统偏差，避免以待测词反校准自身。
    Vec diffs;
    for (int i = 0; i < g.count; i++)
        if (!active.count(i) && ref[i] > 8. * g.scale && g.weights[i] > .5)
            diffs.push_back(g.obs[i] - ref[i]);
    double bias = diffs.size() < 4 ? 0.
                                   : clamp(accumulate(diffs.begin(), diffs.end(), 0.) / diffs.size(),
                                           -6. * g.scale, 6. * g.scale);
    const auto &dict = lex.words[len];
    size_t target = 0;
    while (target < dict.size() && dict[target].text != word)
        target++;
    Word extra{word, 0};
    for (int i = 0; i < len; i++)
        if ((extra.ids[i] = lex.ids[word[i]]) < 0)
            throw invalid_argument("替换词含词典未收录字符，可以补充自定义词典");
    size_t total = dict.size() + (target == dict.size());
    vector<Vec> scores(spans.size() + (spans.size() > 1), Vec(total));
    Vec trial = ref;
    auto error = [&](const auto &indices) {
        double s = 0;
        for (int i : indices)
            s += sq(trial[i] + bias - g.obs[i]);
        return s;
    };
    for (size_t j = 0; j < total; j++) {
        const Word &w = j == dict.size() ? extra : dict[j];
        for (size_t i = 0; i < spans.size(); i++) {
            auto &span = spans[i];
            for (int k : span.indices)
                trial[k] = ref[k];
            span.delta(g, w, trial, ref);
            scores[i][j] = error(span.indices);
        }
        if (spans.size() > 1) {
            for (int i : active)
                trial[i] = ref[i];
            for (auto &span : spans)
                span.delta(g, w, trial, ref);
            scores.back()[j] = error(active);
        }
    }
    List results = [NSMutableArray array];
    for (auto &row : scores) {
        vector<int> ids(total);
        iota(ids.begin(), ids.end(), 0);
        int take = min<int>(int(total), 5);
        partial_sort(ids.begin(), ids.begin() + take, ids.end(),
                     [&](int x, int y) { return row[x] != row[y] ? row[x] < row[y] : x < y; });
        List top = [NSMutableArray array];
        for (int i = 0; i < take; i++) {
            int j = ids[i];
            auto &w = j == int(dict.size()) ? extra : dict[j];
            [top addObject:@{@"word" : ns(w.text), @"sse" : @(rnd(row[j]))}];
        }
        int rank =
            1 + int(count_if(row.begin(), row.end(), [&](double v) { return v < row[target] - 1e-6; }));
        int ties = int(
            count_if(row.begin(), row.end(), [&](double v) { return abs(v - row[target]) <= 1e-6; }));
        [results addObject:@{
            @"rank" : @(rank),
            @"tied" : @(ties),
            @"sse" : @(rnd(row[target])),
            @"top" : top
        }];
    }
    return @{
        @"text" : ns(text),
        @"word" : ns(word),
        @"starts" : starts,
        @"results" : results,
        @"bias" : @(rnd(bias)),
        @"layout" : l.json(),
        @"tested" : @(total),
        @"added" : @(target == dict.size()),
        @"controls" : @(diffs.size())
    };
}

struct Proposal {
    Layout l;
    int n;
    double score;
};
static bool lessScore(const Proposal &a, const Proposal &b) { return a.score < b.score; }

// 先匹配常用字的平均墨量，再只用一小组常用字比较接近的版式。
static vector<Proposal> calibrate(const Grid &g) {
    vector<Proposal> out;
    auto &singles = lex.words[1];
    if (singles.empty())
        throw invalid_argument("没有可用的字形");
    vector<char16_t> common;
    for (auto &w : singles) {
        if (han(w.text[0]))
            common.push_back(w.text[0]);
        if (common.size() >= 300)
            break;
    }
    if (common.empty())
        throw invalid_argument("所选字体无法显示词典中的中文");
    vector<char16_t> pool = common;
    for (auto &w : singles)
        if (!han(w.text[0]))
            pool.push_back(w.text[0]);
    for (double size : sizes(g)) {
        Atlas &a = atlas(g, size);
        Glyph avg = a.get(common[0], 0);
        fill(avg.integral.begin(), avg.integral.end(), 0);
        int take = min<int>(100, common.size());
        for (int i = 0; i < take; i++) {
            auto &test = a.get(common[i], 0);
            for (size_t k = 0; k < avg.integral.size(); k++)
                avg.integral[k] += test.integral[k];
        }
        for (auto &val : avg.integral)
            val = (val + take / 2) / take;
        double dx = min(6., ceil(g.b * .6));
        Vec xs = rangeOf(g, @"x", max(0., round(g.x0) - dx), round(g.x0) + dx, 1.);
        double center = round(g.center + .36 * size);
        Vec bs = rangeOf(g, @"baseline", center - 3, center + 3, 1.);
        Vec steps = rangeOf(g, @"step", size * .955, size * 1.065, .015 * size);
        if (!g.opt[@"step"]) {
            steps.push_back(size);
            steps.push_back(size + .5);
            sort(steps.begin(), steps.end());
            steps.erase(
                unique(steps.begin(), steps.end(), [](double a, double b) { return abs(a - b) < 1e-6; }),
                steps.end());
        }
        vector<Proposal> rough;
        Vec pred(g.count);
        for (double x : xs)
            for (double sp : steps) {
                int near = ir((g.end() - x - .22 * g.b) / sp);
                for (int n = max(1, near - 1); n <= near + 1; n++) {
                    // 裁掉的末尾不能提供“免费”的额外字位。
                    if (x + (n - 1) * sp >= g.end() - min(.15 * size, 1.5))
                        continue;
                    if (g.opt[@"length"] && n != int(g.at(@"length", 0)))
                        continue;
                    if (n > 48 || abs(x + n * sp - g.end()) > size * 1.03 + g.b * .45)
                        continue;
                    for (double base : bs) {
                        Layout l{size, x, sp, ir(base), g.at(@"space", size * .3)};
                        fill(pred.begin(), pred.end(), 0.);
                        for (int i = 0; i < n; i++)
                            addGlyph(g, l, avg, l.origin(l.pos(i)), pred);
                        double err = 0.;
                        for (int j = 0; j < g.rows; j++) {
                            double res = 0.;
                            for (int i = 0; i < g.cols; i++) {
                                int k = j * g.cols + i;
                                double diff = (pred[k] - g.obs[k]) / g.scale;
                                res += diff;
                                err += g.weights[k] *
                                       min(10., sq(diff / (8. + abs(g.mean[j]) / g.scale * .34)));
                            }
                            err += sq(res / (g.cols * 5. + 10.));
                        }
                        double over = max(0., x + n * sp - g.end() - .2 * size);
                        err += sq(over / (.17 * size));
                        err += sq((x - g.x0) / (g.b * .47)) + .5 * sq((base - g.baseline0) / 1.4) +
                               sq((sp - size) / (size * .053)) +
                               .45 * sq((size - g.size0 * (g.smooth ? 1. : 1.26)) / 1.9);
                        rough.push_back({l, n, err});
                    }
                }
            }
        if (rough.empty())
            continue;
        int limit = min<int>(rough.size(), 12);
        partial_sort(rough.begin(), rough.begin() + limit, rough.end(), lessScore);
        for (int ix = 0; ix < limit; ix++) {
            auto proposal = rough[ix];
            auto l = proposal.l;
            double error = 0;
            for (int i = 0; i < proposal.n; i++) {
                Slot slot(g, l, l.pos(i), a, pool);
                int left = l.origin(l.pos(i)), right = l.origin(l.pos(i + 1));
                double best = 1e20;
                for (int id = 0; id < int(pool.size()); id++) {
                    auto src = slot.get(id);
                    double err = src[slot.per - 1] / sq(4 * g.scale);
                    for (int col = slot.first; col < slot.last; col++) {
                        int x = g.left + col * g.b;
                        int outside = (i ? max(0, left - x) : 0) +
                                      (i + 1 < proposal.n ? max(0, x + g.b - right) : 0);
                        double frac = min(1., double(outside) / g.b);
                        for (int j = 0; j < g.rows; j++) {
                            int k = j * g.cols + col;
                            if (x < right)
                                err += g.weights[k] * sq((*src - g.obs[k] + g.mean[j] * frac) /
                                                         (4 * g.scale + frac * abs(g.mean[j]) * .66));
                            src++;
                        }
                    }
                    best = min(best, err);
                }
                error += min(best, 90.);
            }
            proposal.score = proposal.score * .45 + error;
            out.push_back(proposal);
        }
    }
    stable_sort(out.begin(), out.end(), lessScore);
    return out;
}

struct Token {
    const Word *w;
    double pixel, weighted;
};
static bool byPixel(const Token &a, const Token &b) {
    return a.pixel != b.pixel ? a.pixel < b.pixel : a.w->text < b.w->text;
}
static bool byWeight(const Token &a, const Token &b) {
    return a.weighted != b.weighted ? a.weighted < b.weighted : byPixel(a, b);
}

static vector<Token> rankWindow(const Grid &g, const Proposal &p, const vector<unique_ptr<Slot>> &slots,
                                int start, int len, double prior) {
    Layout l = p.l;
    int left = l.origin(l.pos(start)), right = l.origin(l.pos(start + len));
    int first = max(0, g.col(left)), last = min(g.cols, g.col(right - 1) + 1);
    auto &words = lex.words[len];
    if (words.empty() || first >= last)
        return {};
    int count = (last - first) * g.rows;
    vector<float> obs(count), wt(count), pred(count);
    for (int i = first; i < last; i++) {
        int x = g.left + i * g.b;
        double missing =
            (start ? max(0, left - x) : 0) + (start + len < p.n ? max(0, x + g.b - right) : 0);
        double frac = clamp(missing / g.b, 0., 1.);
        for (int j = 0; j < g.rows; j++) {
            int k = j * g.cols + i, id = (i - first) * g.rows + j;
            obs[id] = g.obs[k] - frac * g.mean[j];
            double noise = clamp(abs(g.mean[j]) * .032, 1.45 * g.scale, 3. * g.scale) +
                           frac * (5. * g.scale + abs(g.mean[j]) * .55);
            wt[id] = g.weights[k] / sq(noise);
        }
    }
    vector<Token> ranked;
    ranked.reserve(words.size());
    int offset[4], elements[4];
    for (int j = 0; j < len; j++) {
        auto &s = *slots[start + j];
        offset[j] = (s.first - first) * g.rows;
        elements[j] = max(0, (min(last, s.last) - s.first) * g.rows);
    }
    for (auto &w : words) {
        fill(pred.begin(), pred.end(), 0.f);
        double err = 0;
        for (int j = 0; j < len; j++) {
            auto &s = *slots[start + j];
            auto src = s.get(w.ids[j]);
            for (int k = 0; k < elements[j]; k++)
                pred[offset[j] + k] += src[k];
            err += src[s.per - 1] / sq(2.5 * g.scale);
        }
        for (int i = 0; i < count; i++)
            err += sq(pred[i] - obs[i]) * wt[i];
        ranked.push_back({&w, err, err + prior * w.prior});
    }
    return ranked;
}

struct State {
    Text text;
    double score, prior;
};
static void prune(vector<State> &items, int limit) {
    sort(items.begin(), items.end(), [](const State &a, const State &b) {
        return a.score != b.score ? a.score < b.score : a.text < b.text;
    });
    set<Text> seen;
    vector<State> best;
    for (auto &item : items)
        if (seen.insert(item.text).second) {
            best.push_back(std::move(item));
            if (int(best.size()) == limit)
                break;
        }
    items = std::move(best);
}

static NSArray *tokenList(const vector<Token> &tokens, int n) {
    List rows = [NSMutableArray array];
    for (int k = 0; k < n; k++) {
        auto &t = tokens[k];
        [rows addObject:@{
            @"text" : ns(t.w->text),
            @"pixel_cost" : @(rnd(t.pixel)),
            @"freq" : @(t.w->freq),
            @"combined_cost" : @(rnd(t.weighted))
        }];
    }
    return rows;
}

static Dict search(Grid g) {
    auto proposals = calibrate(g);
    if (!g.opt[@"smooth"]) {
        Grid other = g;
        other.smooth = false;
        auto alt = calibrate(other);
        if (!alt.empty() &&
            (proposals.empty() || alt.front().score + (g.bubble ? 8. : 0.) < proposals.front().score)) {
            proposals.swap(alt);
            g.smooth = false;
        }
    }
    if (proposals.empty())
        return @{@"reason" : @"版式不匹配或超过 48 个全角字，请分段或指定参数"};
    auto p = proposals[0];
    auto l = p.l;
    double prior = g.at(@"prior", 1.8);
    int top = int(g.at(@"top", 5));
    auto &a = atlas(g, l.size);
    List windows = [NSMutableArray array];
    vector<unique_ptr<Slot>> slots(p.n);
    vector<vector<Token>> choices(p.n);
    for (int i = 0; i < p.n; i++) {
        for (int len = 1; len <= 4 && len + i <= p.n; len++) {
            int next = i + len - 1;
            if (!slots[next])
                slots[next] = make_unique<Slot>(g, l, l.pos(next), a, lex.chars);
            auto ranked = rankWindow(g, p, slots, i, len, prior);
            if (ranked.empty())
                continue;
            int n = min<int>(top, ranked.size());
            int keep = min<int>(max(top, 18), ranked.size());
            partial_sort(ranked.begin(), ranked.begin() + keep, ranked.end(), byPixel);
            auto raw = tokenList(ranked, n);
            set<Text> seen;
            for (int j = 0; j < min(keep, 6); j++) {
                seen.insert(ranked[j].w->text);
                choices[i].push_back(ranked[j]);
            }
            partial_sort(ranked.begin(), ranked.begin() + keep, ranked.end(), byWeight);
            auto weighted = tokenList(ranked, n);
            for (int j = 0; j < keep; j++)
                if (seen.insert(ranked[j].w->text).second)
                    choices[i].push_back(ranked[j]);
            [windows addObject:@{
                @"at" : @(i + 1),
                @"length" : @(len),
                @"raw" : raw,
                @"ranked" : weighted
            }];
        }
        slots[i].reset();
    }
    // 束搜索只结算已封闭的色块。跨字、跨词的块在下一个词补全后再比较。
    vector<vector<State>> beams(p.n + 1);
    beams[0].push_back({u"", 0, 0});
    for (int i = 0; i < p.n; i++) {
        prune(beams[i], 20);
        for (auto &left : beams[i])
            for (auto &choice : choices[i]) {
                auto text = left.text + choice.w->text;
                int n = int(text.size());
                auto r = simulate(g, l, text, a);
                int upto = n == p.n ? g.cols : clamp(g.col(l.origin(l.pos(n))), 0, g.cols);
                double cost = 0.;
                for (int j = 0; j < g.rows; j++) {
                    double variance = sq(clamp(abs(g.mean[j]) * .032, 1.45 * g.scale, 3. * g.scale));
                    for (int k = j * g.cols; k < j * g.cols + upto; k++)
                        cost += g.weights[k] * sq(r.pred[k] - g.obs[k]) / variance;
                }
                // 以同字数路径比较时，未覆盖的露出笔画项是相同的常数。
                cost += sq(r.edge) * g.edges.size() / (36. * sq(2.5 * g.scale));
                double language = left.prior + choice.w->prior;
                beams[n].push_back({std::move(text), cost + prior * language, language});
            }
    }
    prune(beams.back(), top);
    List phrases = [NSMutableArray array], layouts = [NSMutableArray array];
    for (auto &state : beams.back()) {
        auto r = simulate(g, l, state.text, a);
        NSMutableDictionary *row = [r.json(g) mutableCopy];
        row[@"text"] = ns(state.text);
        row[@"prior_cost"] = @(rnd(state.prior));
        row[@"combined_cost"] = @(rnd(state.score));
        [phrases addObject:row];
    }
    for (int j = 0; j < min<int>(5, proposals.size()); j++) {
        auto &q = proposals[j];
        [layouts addObject:@{@"layout" : q.l.json(), @"length" : @(q.n), @"cost" : @(rnd(q.score))}];
    }
    return @{
        @"layout" : l.json(),
        @"smooth" : @(g.smooth),
        @"length" : @(p.n),
        @"alternatives" : layouts,
        @"prior" : @(prior),
        @"phrases" : phrases,
        @"windows" : windows
    };
}
