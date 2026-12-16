"""在相同像素上核对浏览器与命令行的自动取样、位置和边缘数据。"""

import json
import random
import subprocess
import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from detect import detect
from selftest import sample

sys.path.pop(0)

SCAN = """
const {scanGrid} = require('./web/grid.js');
const data = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(data.map((args) => scanGrid(...args))));
"""


class GridTests(unittest.TestCase):
    def test_browser_samples_and_all_block_sizes(self):
        import tempfile

        items, expected = [], []

        def add(im, config=None):
            parts = [part for part, _ in detect(im, {"regions": [config]} if config else {})]
            expected.append(parts)
            items.append([list(im.tobytes()), im.width, im.height, config])
            if parts and not config:
                add(im, {key: parts[0][key] for key in ("box", "block", "bg", "fg")})

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for face in (None, (str(ROOT / "assets/NotoSansSC-Regular.otf"), 0)):
                sample(root, face)
                for fp in sorted(root.glob("*.png")):
                    with Image.open(fp) as img:
                        add(img.convert("L"))

        rng = random.Random(222)
        for b in range(3, 33):
            image = Image.new("L", (16 * b, 6 * b), 255)
            for i in range(2, 14):
                for j in range(1, 5):
                    image.paste(rng.randint(35, 240), (b * i, b * j, b * (i + 1), b * (j + 1)))
            add(image)
        proc = subprocess.run(
            ["node", "-e", SCAN],
            input=json.dumps(items),
            capture_output=True,
            encoding="utf-8",
            cwd=ROOT,
            check=True,
            timeout=60,
        )
        for i, (want, actual) in enumerate(zip(expected, json.loads(proc.stdout), strict=True)):
            with self.subTest(example=i):
                self.assertEqual(want, actual)
