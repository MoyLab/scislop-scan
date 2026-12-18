"""citation-audit.py / scan.py 的「核验未完成 ≠ 查无此文」回归测试（仅标准库）。

    python3 -m unittest discover -s tests -v
"""
import importlib.util
import os
import pathlib
import tempfile
import unittest
from unittest import mock

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ca = load("citation_audit", "citation-audit.py")
scan = load("scan", "scan.py")

ENTRY = {
    "idx": 1,
    "raw": "Smith, J. (2020). A Real Paper. NeurIPS.",
    "doi": "10.1000/xyz",
    "arxiv_id": "",
    "title_guess": "A Real Paper",
    "year_claimed": 2020,
    "authors_guess": "Smith",
    "is_non_paper": False,
}

PROBE = {
    "path": "ok.pdf",
    "pdfinfo": {"Pages": "10", "Producer": "x"},
    "bitmap_count": 0,
    "fonts": ["AAAAAA+Times"],
    "quick_flags": [],
    "errors": [],
    "prompt_injection": {"has_alert": False},
    "text_metrics": {
        "word_count": 4000, "distinct_figures": 1, "plus_minus_count": 1,
        "std_mentions": 1, "ci_mentions": 0, "seeds_mentions": 0,
        "qualitative_kw": 0, "ref_count_est": 25, "abstract_num_count": 2,
        "tortured_phrases": {"count": 0, "hits": []},
        "prose_slop": {"signals": []},
        "stat_consistency": {"checked": 0, "inconsistent": 0},
        "scislop_struct": {"section_count": 6, "macro_redundancy": 0.1, "endophoric_ref_per_1k": 5,
                           "orphan_section_ratio": 0.1, "citation_isolation_ratio": 0.2},
        "stopword_ratio": 0.32, "long_word_ratio": 0.15,
        "first_person_per_1k": 12, "sentence_count": 200,
    },
}


def cite_report(**counts):
    total = sum(counts.values())
    rows, i = [], 0
    for status, n in counts.items():
        for _ in range(n):
            i += 1
            rows.append({"idx": i, "status": status, "title_guess": f"ref{i}"})
    return {"path": "ok.pdf", "total_refs_parsed": 25, "audited_count": total,
            "elapsed_sec": 1.0, "counts": counts, "results": rows}


def citation_dim(score):
    return [d for d in score["dimensions"] if d["key"] == "citation_integrity"][0]


class TransientLookupTest(unittest.TestCase):
    def test_transport_failures_are_transient(self):
        for err in ("http_429", "http_503", "http_500", "http_403", "http_408",
                    "err:timed out", "err:retry_exhausted", "arxiv_err:EOF", "arxiv_empty"):
            self.assertTrue(ca._is_transient_lookup_error(err), err)

    def test_genuine_not_found_is_not_transient(self):
        for err in ("http_404", "http_410", "not_found", "arxiv_not_found", ""):
            self.assertFalse(ca._is_transient_lookup_error(err), err)

    def test_verify_one_marks_ratelimit_as_lookup_failed(self):
        with (
            mock.patch.object(ca, "lookup_doi", return_value=(None, "http_429")),
            mock.patch.object(ca, "lookup_arxiv", return_value=(None, "http_429")),
            mock.patch.object(ca, "search_by_title", return_value=(None, "http_429")),
        ):
            self.assertEqual(ca.verify_one(ENTRY)["status"], "LOOKUP_FAILED")

        with (
            mock.patch.object(ca, "lookup_doi", return_value=(None, "not_found")),
            mock.patch.object(ca, "lookup_arxiv", return_value=(None, "not_found")),
            mock.patch.object(ca, "search_by_title", return_value=(None, "not_found")),
        ):
            self.assertEqual(ca.verify_one(ENTRY)["status"], "UNVERIFIED")

    def test_lookup_doi_preserves_transient_error_over_404(self):
        def fake_get(url, timeout=10):
            if "api.openalex.org" in url:
                return None, "http_404"
            return None, "http_429"

        with (
            mock.patch.object(ca, "_http_get_json", side_effect=fake_get),
            mock.patch.object(ca, "lookup_arxiv", return_value=(None, "not_found")),
            mock.patch.object(ca, "search_by_title", return_value=(None, "http_404")),
        ):
            res = ca.verify_one(ENTRY)
            self.assertEqual(res["status"], "LOOKUP_FAILED")
            self.assertIn("http_429", res["note"])

    def test_openalex_key_env_and_round_robin(self):
        ca._reset_openalex_key_cache()
        try:
            with (
                mock.patch.object(ca, "_DEFAULT_OA_KEY_PATHS", ()),
                mock.patch.dict(os.environ, {"OPENALEX_API_KEY": "keyA, keyB", "OPENALEX_KEYS_FILE": ""}),
            ):
                u1 = ca._with_openalex_params("https://api.openalex.org/works/W1?select=title")
                u2 = ca._with_openalex_params("https://api.openalex.org/works/W2")
                u3 = ca._with_openalex_params("https://api.openalex.org/works/W3")
                self.assertIn("&api_key=keyA", u1)
                self.assertIn("?api_key=keyB", u2)
                self.assertIn("?api_key=keyA", u3)
        finally:
            ca._reset_openalex_key_cache()

    def test_openalex_key_file_loading_and_comments(self):
        ca._reset_openalex_key_cache()
        try:
            with tempfile.TemporaryDirectory() as td:
                kp = os.path.join(td, "keys.txt")
                with open(kp, "w", encoding="utf-8") as f:
                    f.write("# header comment\n\n  k1 # inline note\nk2\nk1\n")
                with (
                    mock.patch.object(ca, "_DEFAULT_OA_KEY_PATHS", (kp,)),
                    mock.patch.dict(os.environ, {"OPENALEX_API_KEY": "", "OPENALEX_KEYS_FILE": ""}),
                ):
                    self.assertEqual(ca._load_openalex_keys(force_reload=True), ["k1", "k2"])

            missing = os.path.join(td, "no_such_file.txt")
            with (
                mock.patch.object(ca, "_DEFAULT_OA_KEY_PATHS", (missing,)),
                mock.patch.dict(os.environ, {"OPENALEX_API_KEY": "", "OPENALEX_KEYS_FILE": ""}),
            ):
                self.assertEqual(ca._load_openalex_keys(force_reload=True), [])
        finally:
            ca._reset_openalex_key_cache()

    def test_sanitize_err_masks_api_key(self):
        cleaned = ca._sanitize_err("HTTP Error for https://api.openalex.org/works?api_key=secret123&select=title")
        self.assertNotIn("secret123", cleaned)
        self.assertIn("api_key=***", cleaned)


class CitationScoringTest(unittest.TestCase):
    def test_lookup_failed_is_not_punished(self):
        clean = citation_dim(scan.score_paper(PROBE, cite_report(VERIFIED=20)))
        throttled = citation_dim(scan.score_paper(
            PROBE, cite_report(VERIFIED=15, LOOKUP_FAILED=5)))
        self.assertEqual(throttled["score"], clean["score"])
        self.assertIn("未完成核验", throttled["evidence"])

    def test_lookup_failed_does_not_dilute_unverified_penalty(self):
        mixed = citation_dim(scan.score_paper(
            PROBE, cite_report(VERIFIED=14, UNVERIFIED=5, LOOKUP_FAILED=1)))
        # 分母去掉 1 条失败后仍是 19，惩罚应按 UNV=5 计，而不是被稀释成 5/20
        self.assertIn("5/19", mixed["evidence"])

    def test_partial_failure_cannot_be_pass(self):
        half = citation_dim(scan.score_paper(
            PROBE, cite_report(VERIFIED=10, LOOKUP_FAILED=10)))
        self.assertNotEqual(half["status"], "PASS")

    def test_preprint_self_cite_risk_penalizes_d3_moderately(self):
        rep = cite_report(VERIFIED=20)
        rep["citation_profile"] = {
            "total_academic": 20,
            "preprint_count": 4,
            "preprint_ratio": 0.2,
            "self_cite_count": 4,
            "preprint_self_cite_count": 3,
            "dominant_preprint_author": "Alice Doe",
            "dominant_preprint_count": 3,
            "preprint_self_cite_risk": True,
            "risk_reason": "本文作者自引未同行评审预印本 3 篇（占全篇学术引文 15%）",
        }
        out = scan.score_paper(PROBE, rep)
        d3 = citation_dim(out)
        self.assertEqual(d3["score"], 18)
        self.assertIn("preprint=4/20", d3["metrics"])
        self.assertTrue(any("[预印本自引核查]" in a for a in out["action_items"]))


class CitationParserAndProfileTest(unittest.TestCase):
    def test_arxiv_url_and_hal_id_extraction_and_broken_line_merge(self):
        txt = (
            "10 Conclusion\nWe finish here.\n\n"
            "References\n\n"
            "Some Author. Earlier paper. In NeurIPS, 2024. URL https://openreview.\nnet/forum?id=QaCCuDfBk2.\n\n"
            "Mahmoud Assran et al. Self-supervised learning from images with a joint-embedding predictive architecture, 2023. "
            "URL https://arxiv.org/abs/\n2301.08243.\n\n"
            "Danijar Hafner, Timothy Lillicrap, Ian Fischer, Ruben Villegas, David Ha, Honglak Lee, and James Davidson.\n\n"
            "Learning latent dynamics for planning from pixels. In ICML, pp. 2555-2565, 2019.\n\n"
            "Yongchao Huang. On the information bottleneck of vjepa. https://hal.science/hal-05622405, 2026c. HAL preprint, hal-05622405.\n\n"
            "A Symbols, Objectives, and Notation\nHere we list all symbols used in the appendix.\n"
        )
        refs = ca.parse_references(txt)
        self.assertEqual(len(refs), 4)
        self.assertFalse(any("Symbols, Objectives" in r["raw"] for r in refs))
        self.assertEqual(refs[1]["arxiv_id"], "2301.08243")
        self.assertIn("Learning latent dynamics", refs[2]["title_guess"])
        self.assertEqual(refs[3]["hal_id"], "hal-05622405")
        self.assertFalse(refs[3]["is_non_paper"])
        self.assertTrue(refs[3]["is_preprint"])

    def test_analyze_citation_profile_flags_self_and_anonymous_cluster_not_formal_pubs(self):
        # 显式自引与匿名密集预印本簇均应触发；全会议论文不触发
        preprint_refs = [
            {"raw": f"Yongchao Huang. Preprint {i}, 2026{chr(97+i)}. arXiv:2601.0000{i}.", "first_author": "Yongchao Huang", "is_non_paper": False, "is_preprint": True}
            for i in range(4)
        ] + [
            {"raw": f"Other Researcher {j}. Formal paper, 2024. In ICML, 2024.", "first_author": f"Other Researcher {j}", "is_non_paper": False, "is_preprint": False}
            for j in range(12)
        ]
        prof_named = ca.analyze_citation_profile(preprint_refs, paper_authors=["Yongchao Huang"])
        self.assertTrue(prof_named["preprint_self_cite_risk"])
        self.assertEqual(prof_named["preprint_self_cite_count"], 4)

        prof_anon = ca.analyze_citation_profile(preprint_refs, paper_authors=[])
        self.assertTrue(prof_anon["preprint_self_cite_risk"])
        self.assertEqual(prof_anon["dominant_preprint_author"], "Yongchao Huang")
        self.assertTrue(prof_anon["has_consecutive_preprint_cluster"])

        formal_only = [
            {"raw": f"Yongchao Huang. Accepted work {j}. In Proceedings of ICML, 2024.", "first_author": "Yongchao Huang", "is_non_paper": False, "is_preprint": False}
            for j in range(10)
        ]
        prof_formal = ca.analyze_citation_profile(formal_only, paper_authors=["Yongchao Huang"])
        self.assertFalse(prof_formal["preprint_self_cite_risk"])

        # 大型综述/工程论文中偶发自引几篇团队前作（占比 < 10%）不得误报
        large_human_survey = [
            {"raw": f"Alice Doe. Prior arXiv {i}, 2021. arXiv:2101.0000{i}.", "first_author": "Alice Doe", "is_non_paper": False, "is_preprint": True}
            for i in range(4)
        ] + [
            {"raw": f"Researcher {j}. Published work {j}. In NeurIPS, 2023.", "first_author": f"Researcher {j}", "is_non_paper": False, "is_preprint": False}
            for j in range(60)
        ]
        # Note: dominant_preprint_count=4, ratio=4/64=6.25% < 12%, self_pre_ratio=6.25% < 12%
        prof_large = ca.analyze_citation_profile(large_human_survey, paper_authors=["Alice Doe"])
        self.assertFalse(prof_large["preprint_self_cite_risk"])
        # 假作者 metadata（如 "Federated Learning" / "Regular Article"）必须被过滤
        cleaned_authors = ca.extract_paper_authors("", "Federated Learning\nRegular Article\nAlice Doe, Bob Smith\nAbstract\nWe study...")
        self.assertEqual(cleaned_authors, ["Alice Doe", "Bob Smith"])


if __name__ == "__main__":
    unittest.main()
