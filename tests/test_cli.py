"""用随包合成图从命令行检查报告、缓存和候选的独立性。"""

import csv
import hashlib
import html
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "scripts/recover.py"
INPUT = ROOT / "examples/input"
REVIEW = ROOT / "examples/review.json"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.out = self.work / "报告 01"

    def call(self, source, *extra, expected=0):
        proc = subprocess.run(
            [sys.executable, str(ENTRY), str(source), "-o", str(self.out), *map(str, extra)],
            check=False,
            capture_output=True,
            encoding="utf-8",
            cwd=self.work,
            timeout=240,
        )
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        if expected != 2:
            lines = (self.out / "summary.jsonl").read_text(encoding="utf-8").splitlines()
            return {row["source"]: row for row in map(json.loads, lines)}

    def detail(self, row):
        return read_json((self.out / row["path"]).with_name("result.json"))

    def test_assets(self):
        for name, cfg in read_json(REVIEW)["files"].items():
            self.assertEqual(hashlib.sha256((INPUT / name).read_bytes()).hexdigest(), cfg["source_sha256"])
        for name, digest in [
            ("NotoSansSC-Regular.otf", "faa6c9df652116dde789d351359f3d7e5d2285a2b2a1f04a2d7244df706d5ea9"),
            ("NotoSansSC-LICENSE.txt", "6a73f9541c2de74158c0e7cf6b0a58ef774f5a780bf191f2d7ec9cc53efe2bf2"),
            ("jieba.txt", "7197c3211ddd98962b036cdf40324d1ea2bfaa12bd028e68faa70111a88e12a8"),
            (
                "jieba-LICENSE.txt",
                "18ba0984839f85853b29fadaf992f7dba8fd0ca0fbeae34de2b8735222dc7a37",
            ),
        ]:
            self.assertEqual(hashlib.sha256((ROOT / "assets" / name).read_bytes()).hexdigest(), digest)

    def test_cache_corruption_is_local(self):
        args = [INPUT, "--mode", "scan", "--jobs", "2", "--resume"]
        rows = self.call(*args)
        self.assertEqual(set(rows), {"weather.png", "weekend.png"})
        self.assertTrue(all(row["statuses"] == ["located"] for row in rows.values()))
        result = (self.out / rows["weather.png"]["path"]).with_name("result.json")
        result.write_bytes(result.read_bytes() + b" ")
        cached = self.call(*args)
        self.assertFalse(cached["weather.png"]["cached"])
        self.assertTrue(cached["weekend.png"]["cached"])

    def test_web_build_with_legacy_console_encoding(self):
        page = self.work / "离线 复核.html"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools/build_web.py"), "--out", str(page)],
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},
            check=False,
            capture_output=True,
            encoding="utf-8",
            timeout=90,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = page.read_bytes()
        self.assertEqual(proc.stdout.strip(), f"{page} {len(data)} 字节 {hashlib.sha256(data).hexdigest()}")
        self.assertIn(b"connect-src 'none'", data)
        self.assertNotIn(b"@@WASM@@", data)

    def test_unrelated_output_is_untouched(self):
        self.out.mkdir()
        note = self.out / "保留.txt"
        note.write_bytes(b"unchanged")
        self.call(INPUT, "--mode", "scan", expected=2)
        self.assertEqual(list(self.out.iterdir()), [note])
        self.assertEqual(note.read_bytes(), b"unchanged")

    def test_unsafe_names_and_recursive_scan(self):
        folder = self.work / "输入"
        folder.mkdir()
        self.out = folder / "结果"
        name = "=2+2&测试.png" if os.name == "nt" else "=2+2&<b>.png"
        (folder / name).write_bytes((INPUT / "weather.png").read_bytes())
        if os.name != "nt":
            (folder / "link.png").symlink_to(INPUT / "weather.png")
        (folder / ".hidden.png").write_bytes(b"hidden")
        rows = self.call(folder, "--recursive", "--mode", "scan")
        self.assertEqual(list(rows), [name])
        (self.out / "old.png").write_bytes(b"old")
        again = self.call(folder, "--recursive", "--mode", "scan")
        self.assertEqual(list(again), [name])
        for path in ("index.html", rows[name]["path"]):
            page = (self.out / path).read_text(encoding="utf-8")
            self.assertIn(html.escape(name), page)
            self.assertNotIn(name, page)
        with (self.out / "summary.csv").open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(next(csv.DictReader(stream))["文件"], "'" + name)

    def test_bad_config_and_empty_candidates(self):
        conf = self.work / "复核.json"
        for invalid in ['{"defaults":{"top":true}}', '{"files":[]}', '["非法配置"]']:
            conf.write_text(invalid, encoding="utf-8")
            self.call(INPUT, "--config", conf, expected=2)
            self.assertFalse(self.out.exists())
        rows = self.call(INPUT, "--mode", "verify")
        self.assertTrue(all(row["statuses"] == ["pending"] for row in rows.values()))

    def test_candidates_do_not_change_blind_search(self):
        name = "weather.png"
        path = INPUT / name
        independent = self.detail(self.call(path)[name])["regions"][0]
        self.assertNotIn("verification", independent)
        row = self.call(path, "--config", REVIEW, "--resume")[name]
        self.assertFalse(row["cached"])
        combined = self.detail(row)["regions"][0]
        self.assertTrue(independent["blind"]["phrases"])
        self.assertEqual(combined["blind"], independent["blind"])
        self.assertEqual(combined["tests"][0]["starts"], [3, 7])
        self.assertEqual(len(combined["verification"]["candidates"]), 4)
        verified = self.detail(self.call(path, "--mode", "verify", "--config", REVIEW)[name])
        self.assertNotIn("blind", verified["regions"][0])
        self.assertEqual(verified["regions"][0]["verification"], combined["verification"])

    def test_lock_and_lf(self):
        sys.path.insert(0, str(ENTRY.parent))
        try:
            from recover import open_out
        finally:
            sys.path.pop(0)
        with open_out(self.out):
            self.call(INPUT, "--mode", "scan", expected=2)
        row = self.call(INPUT, "--mode", "scan")["weather.png"]
        path = (self.out / row["path"]).with_name("result.json")
        self.assertNotIn(b"\r", path.read_bytes())
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(), path.with_suffix(".sha256").read_text().strip()
        )

    def test_portable_font_fingerprint_and_errors(self):
        name = "weather.png"
        path = INPUT / name
        args = [path, "--mode", "verify", "--config", REVIEW, "--resume"]
        self.call(*args, "--engine", "coretext", "--font-index", 1, expected=2)
        self.call(*args, "--font-file", self.work / "缺失.ttf", expected=2)
        font = self.work / "字体 副本.otf"
        font.write_bytes((ROOT / "assets/NotoSansSC-Regular.otf").read_bytes())
        args.extend(["--font-file", font])
        first = self.detail(self.call(*args)[name])
        self.assertEqual(first["runtime"]["engine"], "portable")
        self.assertNotIn(str(font), json.dumps(first, ensure_ascii=False))
        self.assertEqual(first["regions"][0]["verification"]["candidates"][0]["text"], "今天有风明天有风")
        self.assertTrue(self.call(*args)[name]["cached"])
        # 同一路径但内容变化时必须重新计算，不能复用旧结果。
        font.write_bytes(b"bad font")
        invalid = self.call(*args, expected=1)[name]
        self.assertFalse(invalid["cached"])
        self.assertIn("字体", invalid["error"])

    def test_portable_parallel_manual_and_custom_dictionary(self):
        source = self.work / "输入"
        source.mkdir()
        for name in ["甲.png", "乙.png"]:
            (source / name).write_bytes((INPUT / "weather.png").read_bytes())
        lexicon = self.work / "小词典.txt"
        lexicon.write_text("今天 20\n有风 10\n明天 8\n有雨 6\n", encoding="utf-8")
        conf = self.work / "复核.json"
        defaults = read_json(REVIEW)["files"]["weather.png"]
        defaults.pop("source_sha256")
        defaults["length"] = 8
        conf.write_text(json.dumps({"defaults": defaults}), encoding="utf-8")
        args = [source, "--jobs", 2, "--engine", "portable", "--lexicon", lexicon, "--config", conf]
        rows = self.call(*args)
        self.assertEqual(len(rows), 2)
        for row in rows.values():
            part = self.detail(row)["regions"][0]
            self.assertEqual(part["dictionary_counts"][1], 4)
            self.assertEqual(part["tests"][0]["tested"], 4)
            self.assertEqual(part["blind"]["length"], 8)
        plan = self.out / "review-template.json"
        manual = self.call(*args[:-1], plan)
        self.assertTrue(all(self.detail(v)["regions"][0]["source"] == "manual" for v in manual.values()))
