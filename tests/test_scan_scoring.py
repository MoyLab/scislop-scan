"""scan.py 评分地板、flag 对齐与渲染容错测试（仅标准库，不联网）.

    python3 -m unittest discover -s tests -v
"""
import importlib.util
import pathlib
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scan = load("scan", "scan.py")
probe = load("slop_probe", "slop-probe.py")


def _base_probe(**overrides):
    res = {
        "path": "sample.pdf",
        "pdfinfo": {"Pages": "10", "Producer": "PyMuPDF"},
        "bitmap_count": 2,
        "fonts": ["AAAAAA+Times"],
        "font_count": 1,
        "quick_flags": [],
        "errors": [],
        "prompt_injection": {"has_alert": False},
        "text_metrics": {
            "word_count": 4000,
            "distinct_figures": 4,
            "plus_minus_count": 5,
            "std_mentions": 2,
            "ci_mentions": 0,
            "seeds_mentions": 3,
            "qualitative_mentions": 1,
            "ref_count_est": 25,
            "abstract_num_count": 2,
            "tortured_phrases": {"count": 0, "hits": []},
            "prose_slop": {"signals": []},
            "stat_consistency": {"checked": 0, "consistent": 0, "inconsistent": 0},
            "scislop_struct": {
                "section_count": 6,
                "macro_redundancy": 0.1,
                "endophoric_ref_per_1k": 5.0,
                "orphan_section_ratio": 0.1,
                "citation_isolation_ratio": 0.2,
            },
            "stopword_ratio": 0.32,
            "long_word_ratio": 0.15,
            "first_person_per_1k": 10.0,
        },
    }
    res.update(overrides)
    return res


def _dim(scored, key):
    return [d for d in scored["dimensions"] if d["key"] == key][0]


class ScanScoringFloorTest(unittest.TestCase):
    def test_unparseable_pdf_scores_na_unreadable(self):
        bad = {"path": "empty.pdf", "errors": ["PyMuPDF open failed: empty file"]}
        out = scan.score_paper(bad, cite_res=None, paper_type="auto")
        self.assertIsNone(out["total_score"])
        self.assertEqual(out["grade"], "N/A")
        self.assertEqual(out["score_status"], "UNREADABLE")
        self.assertEqual(out["risk_level"], "ALERT")
        self.assertEqual(out["security_gate"]["status"], "ALERT")
        self.assertTrue(any(rf.startswith("UNREADABLE_PDF:") for rf in out["red_flags"]))
        for d in out["dimensions"]:
            self.assertIsNone(d["score"])
            self.assertEqual(d["status"], "N/A")

    def test_short_text_pdf_scores_na_insufficient_text(self):
        short = {
            "path": "short.pdf",
            "pdfinfo": {"Pages": "1"},
            "bitmap_count": 0,
            "fonts": [],
            "font_count": 0,
            "quick_flags": [],
            "errors": [],
            "prompt_injection": {"has_alert": False},
            "text_metrics": {
                "word_count": 100,
                "distinct_figures": 0,
                "plus_minus_count": 0,
                "seeds_mentions": 0,
                "qualitative_mentions": 0,
                "ref_count_est": 0,
                "abstract_num_count": 0,
                "tortured_phrases": {"count": 0, "hits": []},
                "prose_slop": {},
                "stat_consistency": {"checked": 0, "consistent": 0, "inconsistent": 0},
                "scislop_struct": {},
                "stopword_ratio": None,
                "long_word_ratio": None,
            },
        }
        out = scan.score_paper(short, cite_res=None, paper_type="auto")
        self.assertIsNone(out["total_score"])
        self.assertEqual(out["grade"], "N/A")
        self.assertEqual(out["score_status"], "INSUFFICIENT_TEXT")
        self.assertEqual(out["risk_level"], "WATCH")

    def test_bare_text_empirical_draft_penalized_not_grade_a(self):
        bare = _base_probe(bitmap_count=0)
        bare["text_metrics"].update({
            "word_count": 1000,
            "distinct_figures": 0,
            "plus_minus_count": 0,
            "std_mentions": 0,
            "seeds_mentions": 0,
            "qualitative_mentions": 0,
        })
        bare["quick_flags"] = probe.quick_flags(bare)
        self.assertIn("zero_bitmaps_and_few_figures", bare["quick_flags"])
        self.assertIn("few_figures", bare["quick_flags"])

        out = scan.score_paper(bare, cite_res=None, paper_type="auto")
        self.assertEqual(_dim(out, "empirical_assets")["score"], 4)
        self.assertNotEqual(out["risk_level"], "CLEAR")
        self.assertLess(out["total_score"], 90)

    def test_vector_figures_are_counted_as_visual_assets(self):
        vec = _base_probe(bitmap_count=0, vector_figure_count=3)
        vec["text_metrics"].update({
            "distinct_figures": 3,
            "qualitative_mentions": 0,
            "plus_minus_count": 5,
        })
        vec["quick_flags"] = probe.quick_flags(vec)
        self.assertNotIn("zero_bitmaps_and_few_figures", vec["quick_flags"])
        self.assertNotIn("few_figures", vec["quick_flags"])
        out = scan.score_paper(vec, cite_res=None, paper_type="auto")
        d1 = _dim(out, "empirical_assets")
        self.assertEqual(d1["score"], 20)
        self.assertIn("矢量图", d1["evidence"])
        self.assertIn("vector_figs=3", d1["metrics"])

    def test_zero_bitmaps_without_vector_figures_still_penalized(self):
        bare = _base_probe(bitmap_count=0, vector_figure_count=0)
        bare["text_metrics"].update({
            "distinct_figures": 3,
            "qualitative_mentions": 1,
            "plus_minus_count": 5,
        })
        bare["quick_flags"] = probe.quick_flags(bare)
        out = scan.score_paper(bare, cite_res=None, paper_type="auto")
        self.assertEqual(_dim(out, "empirical_assets")["score"], 10)

    def test_theory_paper_still_exempt_from_bitmap_penalty(self):
        theory = _base_probe(bitmap_count=0)
        theory["text_metrics"].update({
            "word_count": 2000,
            "distinct_figures": 0,
            "plus_minus_count": 0,
            "std_mentions": 0,
            "seeds_mentions": 0,
            "qualitative_mentions": 0,
        })
        theory["quick_flags"] = probe.quick_flags(theory)
        out = scan.score_paper(theory, cite_res=None, paper_type="theory")
        d1 = _dim(out, "empirical_assets")
        self.assertEqual(d1["score"], 20)
        self.assertEqual(d1["status"], "PASS")

    def test_render_markdown_mixed_scored_and_unreadable(self):
        good = scan.score_paper(_base_probe(path="good.pdf"), cite_res=None, paper_type="auto")
        bad = scan.score_paper({"path": "bad.pdf", "errors": ["empty file"]}, cite_res=None, paper_type="auto")
        md = scan.render_markdown({
            "generated_at": "2026-12-09T17:20:00",
            "paper_type": "auto",
            "cite_mode_desc": "离线跳过联网核验",
            "cross_paper": None,
            "papers": [good, bad],
        })
        self.assertIn(f"平均健康度评分：**{float(good['total_score'])}/100**", md)
        self.assertIn("另 1 篇无法解析或内容不足未计入均分", md)
        self.assertIn("Score: N/A (UNREADABLE · ALERT)", md)
        self.assertIn("Security Gate: `ALERT`", md)

    def test_render_markdown_includes_deep_audits_without_changing_score(self):
        good = scan.score_paper(_base_probe(path="demo_paper.pdf"), cite_res=None, paper_type="auto")
        orig_score = good["total_score"]
        orig_grade = good["grade"]
        deep = [
            {
                "module": "logic_ast",
                "status": "ALERT",
                "summary": "发现 1 项逻辑断层。",
                "findings": [
                    {
                        "rule_id": "NON_SEQUITUR",
                        "severity": "HIGH",
                        "section": "introduction",
                        "sent_ids": ["S4", "S5"],
                        "message": "S4->S5 缺少前提|桥接",
                    }
                ],
                "meta": {"paper_id": "demo_paper"},
            },
            {
                "module": "claim_evidence",
                "status": "WARN",
                "summary": "1 项主张缺表支撑。",
                "findings": [],
                "meta": {"paper_id": "demo_paper"},
            },
        ]
        scan.attach_deep_audits([good], deep)
        self.assertEqual(good["total_score"], orig_score)
        self.assertEqual(good["grade"], orig_grade)
        md = scan.render_markdown({
            "generated_at": "2026-12-15T19:55:00",
            "paper_type": "auto",
            "cite_mode_desc": "离线跳过联网核验",
            "cross_paper": None,
            "papers": [good],
        })
        self.assertIn("v2 深度语义审计附表（独立诊断模块，不影响 100 分制）", md)
        self.assertIn("`logic_ast`", md)
        self.assertIn("`NON_SEQUITUR`", md)
        self.assertIn("前提\\|桥接", md)
        self.assertIn("`claim_evidence`", md)

    def test_math_high_hint_without_ndld_resonance_has_zero_penalty(self):
        p = _base_probe()
        p["text_metrics"]["narrative_ndld"] = {"risk_tier": "LOW", "score": 0.20}
        p["math_fingerprint"] = {
            "unique_sub_sym_per_1k": 7.0,
            "unique_greek_per_10p": 5.0,
            "complex_sub_per_1k": 10.0,
            "n_eq_detected": 8,
            "eq_orphan_strict_ratio": 0.75,
        }
        out = scan.score_paper(p, cite_res=None, paper_type="auto")
        self.assertEqual(out["math_fingerprint"]["risk_tier"], "HIGH_HINT")
        self.assertFalse(out["math_fingerprint"]["double_resonance"])
        self.assertEqual(_dim(out, "structural_coherence")["score"], 15)
        self.assertEqual(out["risk_level"], "CLEAR")

    def test_math_ndld_double_resonance_penalizes_d4_and_forces_watch(self):
        p = _base_probe()
        p["text_metrics"]["narrative_ndld"] = {"risk_tier": "REVIEW", "score": 0.63}
        p["math_fingerprint"] = {
            "unique_sub_sym_per_1k": 7.0,
            "unique_greek_per_10p": 5.0,
            "complex_sub_per_1k": 10.0,
            "n_eq_detected": 8,
            "eq_orphan_strict_ratio": 0.75,
        }
        out = scan.score_paper(p, cite_res=None, paper_type="auto")
        self.assertEqual(out["math_fingerprint"]["risk_tier"], "HIGH_HINT")
        self.assertTrue(out["math_fingerprint"]["double_resonance"])
        d4 = _dim(out, "structural_coherence")
        self.assertEqual(d4["score"], 10)
        self.assertIn("-5分", d4["evidence"])
        self.assertEqual(out["risk_level"], "WATCH")
        md = scan.render_markdown({
            "generated_at": "2026-12-18T13:00:00",
            "paper_type": "auto",
            "cite_mode_desc": "离线跳过联网核验",
            "cross_paper": None,
            "papers": [out],
        })
        self.assertIn("已联动计入结构维扣分并触发 WATCH", md)


if __name__ == "__main__":
    unittest.main()
