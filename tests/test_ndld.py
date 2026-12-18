"""NDLD v0.6 可解释叙事逻辑链模块及 slop-probe / scan 集成单元测试（纯标准库）.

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


ndld = load("ndld", "ndld.py")
probe = load("slop_probe", "slop-probe.py")
scan = load("scan", "scan.py")


_HUMAN_BODY_TAIL = (
    "\n\n4. Experiments\n"
    + " ".join([
        "We train ResNet-50 on ImageNet with synchronized workers using standard momentum schedules and cosine decay.",
        "Gradient communication requires 18 milliseconds under full precision, whereas Fisher quantization cuts delay to 5.4 milliseconds.",
        "Across three random seeds, validation accuracy stays at 76.2 plus or minus 0.1 percent across compression budgets.",
        "When network throughput drops to 1Gbps, our allocator shifts extra precision bits toward sensitive early stages.",
        "We also profile GPU memory overhead and observe less than two percent runtime cost across all batch sizes.",
    ] * 8)
    + "\n\n5. Conclusion\n"
    "We presented an adaptive Fisher gradient allocator that preserves convergence while cutting distributed bandwidth."
)

HUMAN_TEXT = (
    "Abstract\n"
    "Gradient compression reduces communication bandwidth in distributed stochastic gradient descent across "
    "heterogeneous clusters. However, uniform gradient sparsification drops small magnitude coordinates uniformly "
    "across layers, which slows gradient convergence on deep residual networks with uneven parameter variance. "
    "We present an adaptive layer-wise gradient compression scheme using diagonal Fisher sensitivity traces, "
    "cutting communication volume by 3.4x while preserving validation accuracy on ImageNet.\n\n"
    "1. Introduction\n"
    "Distributed gradient training across multiple GPU workers frequently saturates datacenter interconnect links "
    "during parameter synchronization. Because gradient tensors vary substantially across convolutional blocks, "
    "allocating identical compression bit-widths to every gradient tensor introduces persistent quantization bias. "
    "Specifically, early residual layers accumulate sharper gradient curvature changes than final classification heads. "
    "Therefore, prior gradient quantization methods that apply uniform bit-widths across layers often degrade validation "
    "accuracy under tight bandwidth budgets. To resolve this gradient precision mismatch, we compute lightweight "
    "diagonal Fisher traces during gradient synchronization rounds and dynamically assign layer bit-widths. "
    "Our adaptive gradient allocator preserves critical early layer updates without adding extra communication rounds. "
    "This bit-allocation schedule solves a convex knapsack objective using running Fisher variance statistics per tensor. "
    "Estimating diagonal sensitivity directly from local gradient squares avoids second-order Hessian vector products. "
    "Figure 1 illustrates the gradient bandwidth savings across ResNet-50 and BERT-base under 10Gbps network links. "
    "We further analyze gradient convergence stability across batch sizes and heterogeneous GPU topologies in Section 4. "
    "Empirical gradient measurements confirm that adaptive bit-width scaling keeps validation accuracy within 0.2 percent "
    "on image classification benchmarks. Although high compression ratios typically amplify gradient noise during early warmup, "
    "our dynamic schedule gradually tightens quantization thresholds as gradient variance stabilizes.\n\n"
    "2. Related Work\n"
    "QSGD and TernGrad apply uniform stochastic gradient rounding per bucket, whereas our adaptive gradient scheme "
    "varies layer precision dynamically using Fisher curvature traces. Although PowerSGD compresses dense gradient "
    "matrices via low-rank projections, matrix factorization struggles when gradient tensor shapes vary across "
    "mobile edge devices. Unlike static quantization schedules, error-feedback schemes accumulate residual gradients "
    "locally, while our orthogonal bit-allocation budget lowers residual gradient magnitude across layers.\n\n"
    " 3. Methodology\n"
    "We track running gradient second moments per convolutional operator and solve a greedy bit allocation problem "
    "every fifty synchronization steps across all active workers."
    + _HUMAN_BODY_TAIL
)

UNGROUNDED_DRAFT_TEXT = (
    "Abstract\n"
    "Software license compliance verification requires inspecting distributed supply chains in modern repositories. "
    "In 2020, Smith et al. (2020) studied simple keyword rules on source headers. In 2021, Doe et al. (2021) analyzed AST fragments. "
    "This is very important for downstream engineering reliability. These issues limit automated governance at scale.\n\n"
    "1. Introduction\n"
    "In 2022, Lee et al. (2022) proposed static rule parsing for build files. In 2023, Wang et al. (2023) extended regex matchers. "
    "In 2024, Chen et al. (2024) evaluated cloud containers. These challenges motivate the proposed ecosystem in software audits. "
    "This demonstrates why the complete architecture requires the underlying verification engine. "
    "These aspects affect the resulting pipeline across distributed teams. These cases show that the concrete mechanism works well. "
    "This allows the associated framework to run relevant actions automatically. Such findings confirm the existing behavior. "
    "These factors influence the relevant terms across repositories.\n\n"
    "2. Related Work\n"
    "In 2019, Kim et al. (2019) built header scanners for packages. In 2020, Liu et al. (2020) parsed dependency graphs. "
    "In 2021, Zhang et al. (2021) cataloged package manifests.\n\n"
    "3. Methodology\n"
    "We apply the proposed validator to check these elements in open source projects and report the resulting outputs."
)

_FLUENT_BODY_TAIL = (
    "\n\n4. Experiments\n"
    + " ".join([
        "We evaluate our adaptive regularization schedule across five image classification datasets with standard data augmentation pipelines.",
        "Each experiment runs across four random seeds under identical batch sizes and weight decay protocols.",
        "Our controller dynamically modulates learning rate decay whenever local gradient curvature rises across training stages.",
        "Compared against fixed cosine annealing schedules, the adaptive update lowers validation cross-entropy loss consistently across epochs.",
        "Additional ablations isolate warmup duration and momentum decay coefficients without increasing memory footprint.",
    ] * 16)
    + "\n\n5. Conclusion\n"
    "Our study demonstrates a dual-timescale controller for stable deep neural optimization across vision benchmarks."
)

FLUENT_POLISH_TEXT = (
    "Abstract\n"
    "Deep neural optimization schedules govern convergence speed and generalization across large-scale vision benchmarks. "
    "Although fixed learning rate schedules perform reliably on balanced datasets, gradient noise often induces instability "
    "during late epochs, limiting generalization across unseen domains. In this paper, we formulate a dual-timescale adaptive "
    "regularization controller to stabilize optimization dynamics, ensuring smooth gradient flow across layers. "
    "Empirical evaluations on CIFAR-10 and ImageNet confirm consistent stability improvements across architectures.\n\n"
    "1. Introduction\n"
    "In recent years, automated hyperparameter tuning has garnered significant attention across deep learning workflows, "
    "paving the way for self-configuring training pipelines. Static learning schedules frequently struggle under shifting "
    "gradient curvature regimes, undermining convergence reliability and highlighting the need for responsive modulation. "
    "Because sudden curvature spikes destabilize parameter updates, adaptive damping becomes critical for deep architectures. "
    "Crucially, dynamic regularization balances parameter norm growth across layers, demonstrating superior robustness "
    "across noisy label corruptions. Furthermore, our dual-timescale mechanism leverages auxiliary curvature buffers, "
    "enabling reliable convergence across diverse learning rates without manual grid search. "
    "By monitoring validation curvature trajectories, our holistic controller adapts decay smoothly across training epochs. "
    "Extensive experiments across five benchmark tasks confirm consistent gains over fixed decay baselines.\n\n"
    "2. Related Work\n"
    "Earlier works explored layerwise decay heuristics for convolutional architectures and recurrent networks. "
    "Subsequent studies introduced adaptive moment estimation to normalize per-parameter gradient magnitudes. "
    "Unlike static decay curves, our controller dynamically couples regularization with cross-layer momentum smoothing.\n\n"
    "3. Methodology\n"
    "We construct a lightweight validation feedback loop that adjusts per-layer weight decay every hundred iterations."
    + _FLUENT_BODY_TAIL
)


class NdldExplainableTest(unittest.TestCase):
    def test_model_loads_cleanly(self):
        m = ndld.load_model()
        self.assertEqual(m["version"], "ndld-v0.6")
        self.assertEqual(len(m["feats"]), 10)
        self.assertIn("feature_bounds", m["bayes"])
        self.assertAlmostEqual(m["thresholds"]["review"], 0.2921, places=4)
        self.assertAlmostEqual(m["thresholds"]["high"], 0.70, places=4)

    def test_short_and_non_english_skipped(self):
        self.assertTrue(ndld.analyze_narrative_discourse("Too short text.")["skipped"])
        zh = "这是一段很长的中文学术论文摘要和引言内容，用来验证纯中文稿件不会强行进入英文叙事逻辑检测模型。" * 10
        res_zh = ndld.analyze_narrative_discourse(zh)
        self.assertTrue(res_zh["skipped"])
        self.assertEqual(res_zh["skip_reason"], "non_english_primary")

    def test_human_text_scores_low(self):
        res = ndld.analyze_narrative_discourse(HUMAN_TEXT)
        self.assertFalse(res["skipped"])
        self.assertEqual(res["risk_tier"], "LOW")
        self.assertLess(res["risk_prob"], 0.2921)

    def test_bounded_llr_resists_single_feature_outlier(self):
        # 在正常人类长文中注入极端高频三连并列短语，验证单特征似然比封顶不会单独拉成 HIGH
        outlier_txt = HUMAN_TEXT + "\n" + " ".join(
            ["The compliance audit inspects licenses, permissions, and obligations across models, datasets, and codebases."] * 12
        )
        res = ndld.analyze_narrative_discourse(outlier_txt)
        self.assertFalse(res["skipped"])
        self.assertNotEqual(res["risk_tier"], "HIGH")
        self.assertLessEqual(res["feature_llrs"]["rule_of_three_k"], 1.4001)

    def test_ungrounded_draft_triggers_p3_and_snippets(self):
        txt = UNGROUNDED_DRAFT_TEXT + "\n" + (" ".join(["The system records metrics across repositories."] * 35))
        res = ndld.analyze_narrative_discourse(txt)
        self.assertFalse(res["skipped"])
        self.assertEqual(res["risk_tier"], "HIGH")
        self.assertEqual(res["dominant_regime"]["key"], "ungrounded_draft")
        self.assertGreaterEqual(res["regimes"]["ungrounded_draft"], 0.80)
        ev = res["evidence_snippets"]
        self.assertIn("bare_anaphora_or_shell", ev)
        self.assertIn("ungrounded_def_np", ev)
        self.assertTrue(len(res["top_drivers"]) >= 3)
        self.assertTrue(len(res["actionable_advice"]) >= 1)

    def test_fluent_polish_triggers_p2_and_snippets(self):
        res = ndld.analyze_narrative_discourse(FLUENT_POLISH_TEXT)
        self.assertFalse(res["skipped"])
        self.assertIn(res["risk_tier"], ("HIGH", "REVIEW"))
        self.assertEqual(res["dominant_regime"]["key"], "fluent_polish")
        ev = res["evidence_snippets"]
        self.assertIn("participle_tail", ev)
        self.assertIn("empty_promo", ev)

    def test_probe_and_scan_integration(self):
        txt = UNGROUNDED_DRAFT_TEXT + "\n" + (" ".join(["The system records metrics across repositories."] * 35))
        tm = probe.text_metrics(txt, is_pdf_text=False)
        self.assertIn("narrative_ndld", tm)
        self.assertEqual(tm["narrative_ndld"]["risk_tier"], "HIGH")
        fake_probe = {
            "path": "draft.pdf",
            "pdfinfo": {"Pages": "8", "Producer": "LaTeX"},
            "bitmap_count": 3,
            "fonts": ["AAAAAA+CM"],
            "font_count": 1,
            "errors": [],
            "prompt_injection": {"has_alert": False},
            "text_metrics": tm,
        }
        fake_probe["quick_flags"] = probe.quick_flags(fake_probe)
        self.assertIn("narrative_ndld_high", fake_probe["quick_flags"])

        scored = scan.score_paper(fake_probe, cite_res=None, paper_type="auto")
        self.assertIsNotNone(scored["narrative_ndld"])
        md = scan.render_markdown({
            "generated_at": "2026-12-13T16:30:00",
            "paper_type": "auto",
            "cite_mode_desc": "离线跳过",
            "cross_paper": None,
            "papers": [scored],
        })
        self.assertIn("叙事逻辑与语言自然度可解释分析", md)
        self.assertIn("ungrounded_def_np", md)

    def test_acronym_hygiene_detects_repeated_full_acr_and_strips_refs(self):
        filler = " ".join(["Modern machine learning systems combine software packages and training datasets across clusters."] * 20)
        txt = (
            "Abstract\n"
            "This study investigates distributed compliance verification and Large Language Models (LLM) across assets.\n\n"
            "1. Introduction\n"
            "Our framework validates ODRL policy graphs early in the introduction before formal definitions appear.\n"
            + filler
            + "\nThe Open Digital Rights Language (ODRL) models permissions, and Open Digital Rights Language (ODRL) guides checks.\n"
            "Specifically, multi-party contracts require Large Language Models (LLM) to parse legal provisions.\n"
            "Moreover, Mixture of Experts (MoE) routes requests, and Mixture of Experts (MoE) balances compute.\n"
            + filler
            + "\n2. Methodology\n"
            "In Section 2, we query a Large Language Model (LLM) over split license clauses.\n"
            "In Section 2.2, Mixture of Experts (MoE) further refines routing weights.\n"
            "Furthermore, downstream evaluators validate the Large Language Model (LLM) against fixed schemas.\n"
            + filler
            + "\n3. Experiments\n"
            "Finally, an automated Large Language Model (LLM) verifies residual edge cases in production.\n"
            + filler
            + "\n[1] A. Smith, International Conference on Software Engineering (ICSE), 2022.\n"
            "[2] B. Lee, International Conference on Software Engineering (ICSE), 2023.\n"
            "[3] C. Wu, International Conference on Software Engineering (ICSE), 2024.\n"
            "[4] D. Kim, International Conference on Software Engineering (ICSE), 2025.\n"
        )
        res = ndld.analyze_narrative_discourse(txt)
        hyg = res["acronym_hygiene"]
        self.assertEqual(hyg["preused_in_prose"], [])
        redef_map = {x["acronym"]: x for x in hyg["redefined_in_body"]}
        self.assertEqual(redef_map["LLM"]["count"], 4)
        self.assertEqual(redef_map["LLM"]["severity"], "high")
        self.assertEqual(redef_map["MoE"]["count"], 3)
        self.assertEqual(redef_map["MoE"]["severity"], "watch")
        self.assertNotIn("ODRL", redef_map)
        self.assertNotIn("ICSE", redef_map)
        # 确认在 Markdown 报告中渲染但完全不改变风险/评分
        fake_probe = {
            "path": "hygiene.pdf",
            "pdfinfo": {"Pages": "8", "Producer": "LaTeX"},
            "bitmap_count": 3,
            "fonts": ["AAAAAA+CM"],
            "font_count": 1,
            "errors": [],
            "prompt_injection": {"has_alert": False},
            "text_metrics": {
                "word_count": 4000, "distinct_figures": 4, "plus_minus_count": 5, "std_mentions": 2,
                "ci_mentions": 0, "seeds_mentions": 3, "qualitative_mentions": 1, "ref_count_est": 25,
                "abstract_num_count": 2, "tortured_phrases": {"count": 0, "hits": []},
                "prose_slop": {"signals": []},
                "stat_consistency": {"checked": 0, "consistent": 0, "inconsistent": 0},
                "scislop_struct": {"section_count": 6, "macro_redundancy": 0.1, "endophoric_ref_per_1k": 5.0, "orphan_section_ratio": 0.1, "citation_isolation_ratio": 0.2},
                "stopword_ratio": 0.32, "long_word_ratio": 0.15, "first_person_per_1k": 10.0,
                "narrative_ndld": res,
            },
            "quick_flags": [],
        }
        sc = scan.score_paper(fake_probe, cite_res=None, paper_type="auto")
        md = scan.render_markdown({
            "generated_at": "2026-12-13T21:20:00",
            "paper_type": "auto",
            "cite_mode_desc": "离线跳过",
            "cross_paper": None,
            "papers": [sc],
        })
        self.assertIn("写作规范自查（Writing Hygiene · 不扣分）", md)
        self.assertIn("LLM", md)
        self.assertIn("强提示·疑似分节重复定义", md)
        self.assertIn("MoE", md)
        self.assertNotIn("ICSE", md)

    def test_metadiscourse_fillers_hygiene_and_zero_penalty(self):
        filler = " ".join(["Modern machine learning pipelines parse software packages and datasets across clusters."] * 24)
        txt = (
            "Abstract\nThis paper builds a structured license compliance pipeline across four asset types.\n\n"
            "1. Introduction\n"
            "The rest of the paper is organized as follows across six technical sections. "
            "This section is organized around three empirical questions on license governance. "
            "We refer to this parser as the extractor in later modules. "
            "Section 3.1 answers the first question regarding canonical rule schemas. "
            "Appendix G.3 gives full results across every license subset in our corpus.\n"
            + filler
        )
        res = ndld.analyze_narrative_discourse(txt)
        mf = res["metadiscourse_fillers"]
        self.assertTrue(mf["flagged"])
        self.assertGreaterEqual(mf["count"], 4)
        self.assertGreaterEqual(mf["per_1k"], 0.8)
        # 确保仅触发 Writing Hygiene 提示而不把低风险强行拉成 HIGH
        fake_probe = {
            "path": "meta.pdf",
            "pdfinfo": {"Pages": "8", "Producer": "LaTeX"},
            "bitmap_count": 3,
            "fonts": ["AAAAAA+CM"],
            "font_count": 1,
            "errors": [],
            "prompt_injection": {"has_alert": False},
            "text_metrics": {
                "word_count": 4000, "distinct_figures": 4, "plus_minus_count": 5, "std_mentions": 2,
                "ci_mentions": 0, "seeds_mentions": 3, "qualitative_mentions": 1, "ref_count_est": 25,
                "abstract_num_count": 2, "tortured_phrases": {"count": 0, "hits": []},
                "prose_slop": {"signals": []},
                "stat_consistency": {"checked": 0, "consistent": 0, "inconsistent": 0},
                "scislop_struct": {"section_count": 6, "macro_redundancy": 0.1, "endophoric_ref_per_1k": 5.0, "orphan_section_ratio": 0.1, "citation_isolation_ratio": 0.2},
                "stopword_ratio": 0.32, "long_word_ratio": 0.15, "first_person_per_1k": 10.0,
                "narrative_ndld": res,
            },
            "quick_flags": [],
        }
        sc = scan.score_paper(fake_probe, cite_res=None, paper_type="auto")
        md = scan.render_markdown({
            "generated_at": "2026-12-13T21:30:00",
            "paper_type": "auto",
            "cite_mode_desc": "离线跳过",
            "cross_paper": None,
            "papers": [sc],
        })
        self.assertIn("冗余元话语/导读口水句偏高", md)
        self.assertIn("We refer to this parser as", md)


    def test_claude_style_strict_denoises_common_academic_words(self):
        common_txt = HUMAN_TEXT + "\n" + " ".join(
            ["We systematically evaluate a comprehensive paradigm and notably leverage existing protocols."] * 10
        )
        res_common = ndld.analyze_narrative_discourse(common_txt)
        self.assertEqual(res_common["features"]["claude_style_strict_k"], 0.0)
        self.assertGreater(res_common["features"]["claude_style_k"], 5.0)

        slop_txt = HUMAN_TEXT + "\n" + " ".join(
            ["We delve into the intricate tapestry of multifaceted interplay with nuanced holistic rigor."] * 6
        )
        res_slop = ndld.analyze_narrative_discourse(slop_txt)
        self.assertGreater(res_slop["features"]["claude_style_strict_k"], 5.0)

    def test_human_protective_signals_and_asymmetric_bounds(self):
        res = ndld.analyze_narrative_discourse(HUMAN_TEXT)
        hp = res["human_protective"]
        self.assertIn("tech_aside_k", hp)
        self.assertIn("sent_len_iqr", hp)
        self.assertIn("first_person_k", hp)
        self.assertGreater(hp["first_person_k"], 0.0)
        driver_feats = {d["feature"] for d in res["top_drivers"]}
        self.assertFalse(driver_feats & {"tech_aside_k", "sent_len_iqr", "first_person_k"})

        llrs = res["feature_llrs"]
        self.assertLessEqual(llrs.get("tech_aside_k", 0.0), 0.5001)
        self.assertLessEqual(llrs.get("first_person_k", 0.0), 0.5001)
        self.assertLessEqual(llrs.get("body_part_tail_k", 0.0), 1.0501)
        self.assertLessEqual(llrs.get("prose_colon_k", 0.0), 1.1501)

    def test_rhetorical_hygiene_zero_penalty(self):
        # 干净人类论文不应触发宏大修辞与系动词回避自查
        res_clean = ndld.analyze_narrative_discourse(HUMAN_TEXT)
        rhet_clean = res_clean["rhetorical_hygiene"]
        self.assertFalse(rhet_clean["inflated_significance"]["flagged"])
        self.assertFalse(rhet_clean["copula_avoidance"]["flagged"])

        # 构造宏大意义修辞 + 系动词回避密集段落
        filler = " ".join(["Distributed gradient updates preserve training stability across multi-node clusters."] * 28)
        rhet_txt = (
            "Abstract\n"
            "This study marks a paradigm shift and serves as a foundational anchor for distributed optimization, "
            "paving the way for scalable workflows and setting the stage for broader implications.\n\n"
            "1. Introduction\n"
            "Our gradient scheduler acts as a unifying layer and stands as a practical alternative for large runs. "
            "The trace buffer boasts a lightweight design and constitutes a crucial safeguard for convergence, "
            "which underscores the importance of adaptive precision allocation.\n"
            + filler
        )
        res_rhet = ndld.analyze_narrative_discourse(rhet_txt)
        self.assertFalse(res_rhet["skipped"])
        rhet = res_rhet["rhetorical_hygiene"]
        self.assertTrue(rhet["inflated_significance"]["flagged"])
        self.assertGreaterEqual(rhet["inflated_significance"]["count"], 4)
        self.assertTrue(rhet["inflated_significance"]["snippets"])
        self.assertTrue(rhet["copula_avoidance"]["flagged"])
        self.assertGreaterEqual(rhet["copula_avoidance"]["count"], 5)
        self.assertTrue(rhet["copula_avoidance"]["snippets"])

        # 验证写入 Writing Hygiene 报告且对 score_paper 总分严格零影响
        def _make_probe(nd_payload):
            return {
                "path": "rhet_hygiene.pdf",
                "pdfinfo": {"Pages": "8", "Producer": "LaTeX"},
                "bitmap_count": 3,
                "fonts": ["AAAAAA+CM"],
                "font_count": 1,
                "errors": [],
                "prompt_injection": {"has_alert": False},
                "text_metrics": {
                    "word_count": 4000, "distinct_figures": 4, "plus_minus_count": 5, "std_mentions": 2,
                    "ci_mentions": 0, "seeds_mentions": 3, "qualitative_mentions": 1, "ref_count_est": 25,
                    "abstract_num_count": 2, "tortured_phrases": {"count": 0, "hits": []},
                    "prose_slop": {"signals": []},
                    "stat_consistency": {"checked": 0, "consistent": 0, "inconsistent": 0},
                    "scislop_struct": {"section_count": 6, "macro_redundancy": 0.1, "endophoric_ref_per_1k": 5.0, "orphan_section_ratio": 0.1, "citation_isolation_ratio": 0.2},
                    "stopword_ratio": 0.32, "long_word_ratio": 0.15, "first_person_per_1k": 10.0,
                    "narrative_ndld": nd_payload,
                },
                "quick_flags": [],
            }

        nd_with_rhet = dict(res_clean)
        nd_with_rhet["rhetorical_hygiene"] = rhet
        sc_base = scan.score_paper(_make_probe(res_clean), cite_res=None, paper_type="auto")
        sc_rhet = scan.score_paper(_make_probe(nd_with_rhet), cite_res=None, paper_type="auto")
        self.assertEqual(sc_base["total_score"], sc_rhet["total_score"])
        self.assertEqual(sc_base["risk_level"], sc_rhet["risk_level"])

        md = scan.render_markdown({
            "generated_at": "2026-12-18T15:50:00",
            "paper_type": "auto",
            "cite_mode_desc": "离线跳过",
            "cross_paper": None,
            "papers": [sc_rhet],
        })
        self.assertIn("写作规范自查（Writing Hygiene · 不扣分）", md)
        self.assertIn("宏大意义修辞偏多", md)
        self.assertIn("系动词回避表达偏密", md)


if __name__ == "__main__":
    unittest.main()
