"""Keep the illustrated guide aligned with the live route and portable returns."""
import struct
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from contract.flow_rules import ROLES
from contract.forwarding import DELIVER


class Guide(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stages = []
        self.outputs = {}
        self.assets = []
        self.step = None
        self.field = 0
        self.in_output = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"link", "script", "img", "source"}:
            self.assets.append(attrs.get("src", attrs.get("srcset", attrs.get("href"))))
        if tag == "article":
            self.step = attrs["id"]
            self.stages.append((self.step, attrs["data-role"]))
            self.outputs[self.step] = []
            self.field = 0
        elif tag == "dd" and self.step:
            self.field += 1
        elif tag == "code" and self.step and self.field == 2:
            self.in_output = True

    def handle_data(self, data):
        if self.in_output:
            self.outputs[self.step].append(data.rstrip("/"))

    def handle_endtag(self, tag):
        if tag == "article":
            self.step = None
        if tag == "code":
            self.in_output = False


class WorkflowGuideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide = Guide()
        cls.guide.feed((ROOT / "docs/workflow.html").read_text(encoding="utf-8"))
        cls.guide.close()

    def test_steps_match_dispatch_order_and_owner(self):
        self.assertEqual(self.guide.stages, list(ROLES.items()))

    def test_portable_return_names_are_visible(self):
        for stage, files in DELIVER.items():
            for filename in files:
                with self.subTest(stage=stage, filename=filename):
                    self.assertIn(filename.rstrip("?"), self.guide.outputs[stage])

    def test_all_assets_are_local_and_diagrams_fit_their_click_areas(self):
        assets = self.guide.assets
        for asset in assets:
            path = (ROOT / "docs" / asset).resolve()
            self.assertIn(ROOT / "docs", path.parents)
            self.assertTrue(path.is_file(), asset)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for variant, size in [("", (2350, 1980)), ("-mobile", (1075, 5220))]:
            name = f"assets/paper-relay-workflow{variant}.png"
            self.assertIn(name, assets)
            self.assertIn("docs/" + name, readme)
            with (ROOT / "docs" / name).open("rb") as png:
                header = png.read(24)
            self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", header[16:24]), size)
