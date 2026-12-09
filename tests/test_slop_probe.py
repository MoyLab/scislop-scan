"""slop-probe.py 批处理容错回归测试（仅标准库，不联网、不需要真实 PDF）。

    python3 -m unittest discover -s tests -v
"""
import importlib.util
import pathlib
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "slop-probe.py"


def load_probe():
    spec = importlib.util.spec_from_file_location("slop_probe", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BatchRobustnessTest(unittest.TestCase):
    def setUp(self):
        self.mod = load_probe()
        self.ok = {
            "path": "good.pdf",
            "pdfinfo": {"Producer": "PyMuPDF", "CreationDate": "D:20251209143000+08'00'"},
            "fonts": ["ABCDEF+Arial"],
        }
        # 解析失败时 probe_pdf 只返回 {"path", "errors"}，没有 pdfinfo/fonts
        self.bad = {"path": "broken.pdf", "errors": ["pdfinfo failed (and PyMuPDF unavailable)"]}

    def test_cross_compare_skips_unparseable(self):
        out = self.mod.cross_compare([self.ok, dict(self.ok, path="good2.pdf"), self.bad])
        self.assertTrue(out["producer_identical"])
        self.assertEqual(out["font_subset_overlap_count"], 1)
        self.assertNotIn("broken.pdf", " ".join(out["creation_date_sorted"]))

    def test_cross_compare_needs_two_parseable(self):
        self.assertIsNone(self.mod.cross_compare([self.ok, self.bad]))
        self.assertIsNone(self.mod.cross_compare([self.bad, dict(self.bad, path="empty.pdf")]))

    def test_classify_level_alerts_on_parse_error(self):
        self.assertEqual(self.mod.classify_level({"errors": ["boom"], "quick_flags": []}), "ALERT")


if __name__ == "__main__":
    unittest.main()
