"""纯矢量图件探测回归测试（需要 PyMuPDF；未安装时自动跳过）.

    python3 -m unittest tests.test_vector_figures -v
"""
import importlib.util
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"

try:
    import pymupdf as fitz  # type: ignore
except ImportError:
    try:
        import fitz  # type: ignore
    except ImportError:
        fitz = None


def _load_vf():
    spec = importlib.util.spec_from_file_location("vector_figures", SCRIPTS / "vector_figures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _draw_plot(page, rect, curves=True):
    s = page.new_shape()
    s.draw_line((rect.x0, rect.y1), (rect.x1, rect.y1))
    s.draw_line((rect.x0, rect.y0), (rect.x0, rect.y1))
    s.finish(color=(0, 0, 0), width=1)
    s.commit()
    if curves:
        for k, col in enumerate(((0.8, 0.1, 0.1), (0.1, 0.2, 0.8))):
            s = page.new_shape()
            n = 30
            pts = [fitz.Point(rect.x0 + rect.width * i / n,
                              rect.y1 - rect.height * (0.3 + 0.4 * i / n + 0.1 * math.sin(i * 0.6 + k)))
                   for i in range(n + 1)]
            for a, b in zip(pts, pts[1:]):
                s.draw_line(a, b)
            s.finish(color=col, width=1.1)
            s.commit()


@unittest.skipUnless(fitz is not None, "PyMuPDF not installed")
class VectorFigureDetectorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vf = _load_vf()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _pdf(self, name, build):
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        build(page)
        path = self.dir / name
        doc.save(str(path))
        doc.close()
        return str(path)

    def test_line_plot_with_caption_counts_one(self):
        def build(p):
            _draw_plot(p, fitz.Rect(90, 220, 520, 520))
            p.insert_text((90, 540), "Figure 1: Training and validation curves.", fontsize=10)
        r = self.vf.detect_vector_figures(self._pdf("line.pdf", build))
        self.assertTrue(r["available"])
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["pages"][0]["captions"], ["Figure 1"])

    def test_bar_chart_with_grid_counts_one_via_caption(self):
        def build(p):
            r = fitz.Rect(90, 200, 520, 470)
            s = p.new_shape()
            s.draw_line((r.x0, r.y1), (r.x1, r.y1))
            s.draw_line((r.x0, r.y0), (r.x0, r.y1))
            for i in range(1, 4):
                y = r.y0 + r.height * i / 4
                s.draw_line((r.x0, y), (r.x1, y))
            s.finish(color=(0, 0, 0), width=0.8)
            s.commit()
            for i in range(4):
                h = r.height * (0.25 + 0.12 * i)
                s = p.new_shape()
                s.draw_rect(fitz.Rect(r.x0 + 30 + i * 90, r.y1 - h, r.x0 + 80 + i * 90, r.y1))
                s.finish(color=(0, 0, 0), fill=(0.2, 0.4, 0.8))
                s.commit()
            p.insert_text((90, 492), "Figure 1: Accuracy comparison across methods.", fontsize=10)
        r = self.vf.detect_vector_figures(self._pdf("bars.pdf", build))
        self.assertEqual(r["count"], 1)

    def test_table_grid_not_counted(self):
        def build(p):
            p.insert_text((90, 150), "Table 1: Results on the benchmark.", fontsize=10)
            s = p.new_shape()
            x0, y0, x1, y1 = 90, 160, 520, 330
            for i in range(6):
                y = y0 + (y1 - y0) * i / 5
                s.draw_line((x0, y), (x1, y))
            for j in range(4):
                x = x0 + (x1 - x0) * j / 3
                s.draw_line((x, y0), (x, y1))
            s.finish(color=(0, 0, 0), width=0.8)
            s.commit()
        r = self.vf.detect_vector_figures(self._pdf("table.pdf", build))
        self.assertEqual(r["count"], 0)

    def test_decorative_rules_and_rounded_box_not_counted(self):
        def build(p):
            s = p.new_shape()
            s.draw_line((50, 40), (545, 40))
            s.draw_line((50, 800), (545, 800))
            s.finish(color=(0, 0, 0), width=0.6)
            s.commit()
            s = p.new_shape()
            s.draw_rect(fitz.Rect(50, 100, 545, 190), radius=0.05)
            s.finish(color=(0.5, 0.5, 0.5), width=1)
            s.commit()
        r = self.vf.detect_vector_figures(self._pdf("decor.pdf", build))
        self.assertEqual(r["count"], 0)

    def test_diagram_boxes_and_arrows_counts_one(self):
        def build(p):
            s = p.new_shape()
            for x in (80, 230, 380):
                s.draw_rect(fitz.Rect(x, 160, x + 110, 220))
            s.finish(color=(0, 0, 0), width=1)
            s.commit()
            s = p.new_shape()
            s.draw_line((190, 190), (228, 190))
            s.draw_line((340, 190), (378, 190))
            s.finish(color=(0, 0, 0), width=1)
            s.commit()
            p.insert_text((90, 250), "Figure 2: Overview of the proposed pipeline.", fontsize=10)
        r = self.vf.detect_vector_figures(self._pdf("diagram.pdf", build))
        self.assertEqual(r["count"], 1)

    def test_uncaptioned_curve_fallback(self):
        def build(p):
            _draw_plot(p, fitz.Rect(90, 220, 520, 520))
        r = self.vf.detect_vector_figures(self._pdf("nocap.pdf", build))
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["pages"][0]["captions"], [])

    def test_body_sentence_starting_with_figure_is_not_a_caption(self):
        def build(p):
            p.insert_text((90, 120), "Figure 1 shows the results of our approach in detail.", fontsize=10)
            s = p.new_shape()
            s.draw_rect(fitz.Rect(90, 140, 400, 260))
            s.finish(color=(0, 0, 0), width=1)
            s.commit()
        r = self.vf.detect_vector_figures(self._pdf("bodytext.pdf", build))
        self.assertEqual(r["count"], 0)

    def test_bad_file_degrades_without_raising(self):
        bad = self.dir / "broken.pdf"
        bad.write_bytes(b"not a pdf")
        r = self.vf.detect_vector_figures(str(bad))
        self.assertFalse(r["available"])
        self.assertEqual(r["count"], 0)

    def test_dense_paths_downsampled_without_losing_figure(self):
        def build(p):
            for i in range(2500):
                x = 95 + (i % 80) * 5.0
                y = 225 + (i // 80) * 9.0
                s = p.new_shape()
                s.draw_line((x, y), (x + 3.0, y + 3.0))
                s.finish(color=(0.1, 0.2, 0.8), width=0.6)
                s.commit()
            p.insert_text((90, 540), "Figure 1: Dense scatter plot.", fontsize=10)

        pdf_path = self._pdf("dense.pdf", build)
        with patch.object(self.vf, "MAX_PATHS_PER_PAGE", 400), \
             patch.object(self.vf, "_path_features", wraps=self.vf._path_features) as spy:
            r = self.vf.detect_vector_figures(pdf_path)
        self.assertLessEqual(spy.call_count, 400)
        self.assertTrue(r["available"])
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["pages"][0]["captions"], ["Figure 1"])


if __name__ == "__main__":
    unittest.main()
