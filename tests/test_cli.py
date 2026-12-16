"""用随包合成图从命令行检查报告、缓存和候选的独立性。"""

import csv
import hashlib
import json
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
            text=True,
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
        name = "=2+2&<b>.png"
        (folder / name).write_bytes((INPUT / "weather.png").read_bytes())
        (folder / "link.png").symlink_to(INPUT / "weather.png")
        (folder / ".hidden.png").write_bytes(b"hidden")
        rows = self.call(folder, "--recursive", "--mode", "scan")
        self.assertEqual(list(rows), [name])
        (self.out / "old.png").write_bytes(b"old")
        again = self.call(folder, "--recursive", "--mode", "scan")
        self.assertEqual(list(again), [name])
        for path in ("index.html", rows[name]["path"]):
            html = (self.out / path).read_text(encoding="utf-8")
            self.assertIn("=2+2&amp;&lt;b&gt;.png", html)
            self.assertNotIn(name, html)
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

    @unittest.skipUnless(sys.platform == "darwin", "整句复核使用 macOS CoreText")
    def test_candidates_do_not_change_blind_search(self):
        name = "weather.png"
        path = INPUT / name
        independent = self.detail(self.call(path)[name])["regions"][0]
        self.assertNotIn("verification", independent)
        row = self.call(path, "--config", REVIEW, "--resume")[name]
        self.assertFalse(row["cached"])
        combined = self.detail(row)["regions"][0]
        self.assertEqual(combined["blind"], independent["blind"])
        self.assertEqual(combined["tests"][0]["starts"], [3, 7])
        self.assertEqual(len(combined["verification"]["candidates"]), 4)
        verified = self.detail(self.call(path, "--mode", "verify", "--config", REVIEW)[name])
        self.assertNotIn("blind", verified["regions"][0])
        self.assertEqual(verified["regions"][0]["verification"], combined["verification"])
