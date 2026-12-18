"""section_partitioner、method_grounding 与 claim_evidence 单元测试（纯标准库）.

运行:
    python3 -m unittest discover -s tests -v
"""

import json
import pathlib
import sys
import tempfile
import unittest

SCRIPTS_MODULES = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "modules"
if str(SCRIPTS_MODULES) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_MODULES))

from base import MODULE_REGISTRY, DocumentContext, get_module  # noqa: E402
import legacy_adapters  # noqa: E402, F401
import logic_ast  # noqa: E402, F401
from section_partitioner import partition_paper_sections  # noqa: E402
from method_grounding import (  # noqa: E402
    extract_method_slice,
    validate_method_audit,
    verify_method_grounding,
)
from method_grounding.cli import main as method_cli  # noqa: E402
from claim_evidence import (  # noqa: E402
    extract_claim_slice,
    validate_claim_audit,
    verify_claim_evidence,
)
from claim_evidence.cli import main as claim_cli  # noqa: E402


CUSTOM_HEADING_PAPER = """
Abstract
We propose DualGate, improving accuracy by 8.2% over strong baselines.

1. Introduction
Sequence modeling suffers from quadratic attention bottlenecks.
We introduce DualGate with SparseRouter and EntropyPool to cut latency in half.

2. Related Work
Prior linear transformers approximate softmax kernels.

REGIME BOUNDARY ALIGNMENT
DualGate computes sparse gates using token entropy H_t and threshold alpha.
Specifically, SparseRouter routes top-k tokens via learned projections.

4. Evaluation
Table 1 shows DualGate achieves 84.1 +/- 0.3% accuracy on LongBench.
Ablation on SparseRouter confirms a 3.4% drop without routing.

5. Conclusion
We presented DualGate for efficient sequence modeling.

References
[1] Someone. Some Paper. 2024.
"""


class SectionPartitionerTests(unittest.TestCase):
    def test_custom_method_heading_and_experiments_preserved(self):
        res = partition_paper_sections(CUSTOM_HEADING_PAPER)
        self.assertFalse(res["fallback_partition"])
        secs = res["sections"]
        self.assertIn("improving accuracy by 8.2%", secs["abstract"])
        self.assertIn("SparseRouter and EntropyPool", secs["introduction"])
        self.assertIn("softmax kernels", secs["related_work"])
        self.assertIn("REGIME BOUNDARY ALIGNMENT", secs["method"])
        self.assertIn("top-k tokens", secs["method"])
        self.assertIn("84.1 +/- 0.3%", secs["experiments"])
        self.assertIn("presented DualGate", secs["conclusion"])
        self.assertNotIn("Some Paper", secs["conclusion"])


class MethodGroundingTests(unittest.TestCase):
    def test_extract_validate_verify_and_symbol_whitelist(self):
        pkt = extract_method_slice(CUSTOM_HEADING_PAPER, paper_id="M_DEMO")
        self.assertEqual(pkt["schema_version"], "method-slice-v0.3")
        self.assertIn("SparseRouter", pkt["promises_text"])
        self.assertIn("top-k tokens", pkt["method_text"])
        self.assertIn("LongBench", pkt["experiments_setup_text"])
        self.assertIsInstance(pkt["theorem_blocks"], list)
        self.assertIsInstance(pkt["formula_chains"], list)

        audit = {
            "paper_id": "M_DEMO",
            "promised_components": [
                {"name": "SparseRouter", "promise_quote": "routes top-k", "status": "grounded", "method_evidence": "Sec 3", "reason": ""},
                {"name": "EntropyPool", "promise_quote": "EntropyPool to cut latency", "status": "missing", "method_evidence": "", "reason": "Method never defines EntropyPool"},
                {"name": "DualGate", "promise_quote": "DualGate framework", "status": "handwaved", "method_evidence": "mentions DualGate", "reason": "No equation for gating update"},
                {"name": "BidirectionalSync", "promise_quote": "bidirectional updates", "status": "contradicted", "method_evidence": "one-way pass", "reason": "Implementation is strictly one-way"},
                {"name": "NoReasonItem", "promise_quote": "x", "status": "missing", "method_evidence": "", "reason": ""},
            ],
            "undefined_symbols": [
                # 常见数学字母/希腊字母必须自动豁免
                {"symbol": "alpha", "context_quote": "threshold alpha", "reason": "not defined"},
                {"symbol": "$x_t$", "context_quote": "input x_t", "reason": "not defined"},
                # 真正自造未定义符号应保留报警
                {"symbol": "Cdomain_score", "context_quote": "adds 0.1 Cdomain_score", "reason": "Arbitrary domain score never defined"},
                {"symbol": "CarrierCoreInterface", "source": "theorem", "context_quote": "Def 6 assumes CarrierCoreInterface", "reason": "Unmotivated theorem jargon dropped without context"},
            ],
            "assumption_mismatches": [
                {
                    "theorem_or_assumption": "Theorem 2 (MPC Control)",
                    "severity": "high",
                    "assumption_quote": "Assumes bounded control inputs u_t",
                    "exp_reality_quote": "Section 4 uses uncontrolled passive linear system",
                    "reason": "Experiments lack control actions required by Theorem 2",
                }
            ],
        }
        norm, warns = validate_method_audit(audit)
        self.assertEqual(norm["promised_components"][-1]["status"], "grounded")
        self.assertEqual([s["symbol"] for s in norm["undefined_symbols"]], ["Cdomain_score", "CarrierCoreInterface"])
        self.assertEqual(len(norm["assumption_mismatches"]), 1)
        self.assertGreaterEqual(len(warns), 3)

        res = verify_method_grounding(audit, slice_packet=pkt)
        self.assertEqual(res.status, "ALERT")
        rule_ids = {f.rule_id for f in res.findings}
        self.assertEqual(
            rule_ids,
            {
                "PROMISE_MISSING",
                "PROMISE_CONTRADICTED",
                "PROMISE_HANDWAVED",
                "UNDEFINED_METHOD_SYMBOL",
                "UNANCHORED_THEOREM_JARGON",
                "ASSUMPTION_EXP_MISMATCH",
            },
        )
        self.assertEqual(res.metrics["grounded_cnt"], 2)
        self.assertEqual(res.metrics["assumption_mismatch_cnt"], 1)
        self.assertEqual(res.metrics["unanchored_theorem_jargon_cnt"], 1)
        self.assertEqual(res.metrics["weighted_defect_score"], 15)  # 3 HIGH (9) + 3 MEDIUM (6)

    def test_method_cli_and_module_registration(self):
        for name in ("ndld", "probe", "citation", "logic_ast", "method_grounding", "claim_evidence"):
            self.assertIn(name, MODULE_REGISTRY)
        mod = get_module("method_grounding")
        self.assertEqual(mod.run(DocumentContext(paper_id="x")).status, "SKIPPED")

        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            txt_p = td_p / "p.txt"
            sl_p = td_p / "m_slice.json"
            au_p = td_p / "m_audit.json"
            txt_p.write_text(CUSTOM_HEADING_PAPER, encoding="utf-8")
            self.assertEqual(method_cli(["extract", str(txt_p), "--out", str(sl_p), "--paper-id", "CLI_M"]), 0)
            au_p.write_text(json.dumps({
                "paper_id": "CLI_M",
                "promised_components": [
                    {"name": "SparseRouter", "promise_quote": "x", "status": "grounded", "method_evidence": "y", "reason": ""}
                ],
                "undefined_symbols": [],
            }), encoding="utf-8")
            self.assertEqual(method_cli(["verify", str(au_p), "--slice", str(sl_p), "--md"]), 0)

    def test_trivial_proposition_packaging_threshold_and_category_validation(self):
        single_audit = {
            "paper_id": "ENG_1",
            "promised_components": [],
            "undefined_symbols": [],
            "assumption_mismatches": [],
            "trivial_propositions": [
                {
                    "theorem_or_prop": "Lemma 1",
                    "category": "unknown_cat",
                    "quote": "Simple projection norm non-increase",
                    "reason": "Elementary convex combination property",
                }
            ],
        }
        norm1, warns1 = validate_method_audit(single_audit)
        self.assertEqual(norm1["trivial_propositions"][0]["category"], "textbook_restatement")
        self.assertGreaterEqual(len(warns1), 1)
        res1 = verify_method_grounding(single_audit)
        self.assertEqual(res1.status, "OK")  # 单条不直接误伤人类工程论文为 WARN/ALERT
        self.assertEqual(res1.metrics["trivial_proposition_cnt"], 1)
        self.assertEqual(res1.findings[0].severity, "MEDIUM")

        multi_audit = {
            "paper_id": "SLOP_TRIV",
            "promised_components": [],
            "undefined_symbols": [],
            "assumption_mismatches": [],
            "trivial_propositions": [
                {
                    "theorem_or_prop": "Proposition 1",
                    "category": "legitimacy_tautology",
                    "quote": "pi_k >= 0 and sum pi_k = 1 gives valid density",
                    "reason": "Packages basic mixture validity as Proposition",
                },
                {
                    "theorem_or_prop": "Proposition 2",
                    "category": "degenerate_special_case",
                    "quote": "For K=1, NLL reduces to MSE",
                    "reason": "Trivial K=1 reduction packaged as theorem",
                },
            ],
        }
        res2 = verify_method_grounding(multi_audit)
        self.assertEqual(res2.status, "ALERT")
        self.assertEqual(res2.metrics["trivial_proposition_cnt"], 2)
        self.assertTrue(all(f.severity == "HIGH" and f.rule_id == "TRIVIAL_PROPOSITION_PACKAGING" for f in res2.findings))


class ClaimEvidenceTests(unittest.TestCase):
    def test_extract_validate_verify_and_noisy_table_skip(self):
        pkt = extract_claim_slice(CUSTOM_HEADING_PAPER, paper_id="C_DEMO")
        self.assertEqual(pkt["schema_version"], "claim-slice-v0.1")
        self.assertIn("8.2%", pkt["claims_text"])
        self.assertIn("84.1 +/- 0.3%", pkt["experiments_text"])

        audit = {
            "paper_id": "C_DEMO",
            "claims": [
                {"claim_id": "C1", "claim_text": "Improves 8.2%", "claim_type": "quantitative", "status": "supported", "exp_evidence": "Table 1", "reason": ""},
                {"claim_id": "C2", "claim_text": "Beats all baselines", "claim_type": "comparative", "status": "overclaimed", "exp_evidence": "Table 1", "reason": "Loses on 2 of 4 datasets"},
                {"claim_id": "C3", "claim_text": "Zero memory overhead", "claim_type": "ablation", "status": "unsupported", "exp_evidence": "Not reported", "reason": "No memory profiling table exists"},
                {"claim_id": "C4", "claim_text": "2x latency reduction", "claim_type": "quantitative", "status": "contradicted", "exp_evidence": "Sec 4 text", "reason": "Sec 4 shows 1.1x slowdown"},
                {"claim_id": "C5", "claim_text": "Table 2 metrics", "claim_type": "quantitative", "status": "table_noisy_skip", "exp_evidence": "garbled", "reason": ""},
                # 无理由的 abnormal 状态自动降级为 table_noisy_skip
                {"claim_id": "C6", "claim_text": "No reason claim", "claim_type": "theoretical", "status": "contradicted", "exp_evidence": "", "reason": ""},
            ],
        }
        norm, warns = validate_claim_audit(audit)
        self.assertEqual(norm["claims"][-1]["status"], "table_noisy_skip")
        self.assertGreaterEqual(len(warns), 1)

        res = verify_claim_evidence(audit, slice_packet=pkt)
        self.assertEqual(res.status, "ALERT")
        self.assertEqual(res.metrics["noisy_skipped_cnt"], 2)
        self.assertEqual(res.metrics["evaluable_claims"], 4)
        self.assertEqual(res.metrics["supported_cnt"], 1)
        self.assertEqual(res.metrics["weighted_defect_score"], 7)  # 1 HIGH (3) + 2 MEDIUM (4)
        self.assertEqual(
            {f.rule_id for f in res.findings},
            {"CLAIM_CONTRADICTED", "CLAIM_OVERCLAIMED", "CLAIM_UNSUPPORTED"},
        )

    def test_claim_cli_and_skipped(self):
        mod = get_module("claim_evidence")
        self.assertEqual(mod.run(DocumentContext(paper_id="x")).status, "SKIPPED")

        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            txt_p = td_p / "p.txt"
            sl_p = td_p / "c_slice.json"
            au_p = td_p / "c_audit.json"
            txt_p.write_text(CUSTOM_HEADING_PAPER, encoding="utf-8")
            self.assertEqual(claim_cli(["extract", str(txt_p), "--out", str(sl_p), "--paper-id", "CLI_C"]), 0)
            au_p.write_text(json.dumps({
                "paper_id": "CLI_C",
                "claims": [
                    {"claim_id": "C1", "claim_text": "84.1%", "claim_type": "quantitative", "status": "supported", "exp_evidence": "Table 1", "reason": ""}
                ],
            }), encoding="utf-8")
            self.assertEqual(claim_cli(["verify", str(au_p), "--slice", str(sl_p), "--md"]), 0)

    def test_partition_paper_sections_handles_mineru_markdown_headings(self):
        md_paper = """
# Abstract
We present DeltaGuard which reduces latency by 25% over baseline V0.

## 1 Introduction
Prior schedulers drop packets. We introduce PriorityQueue PQ with threshold alpha.

# 3 Method
The scheduler defines priority PQ(x) = w * x - alpha across active channels.

# 4 Experiments
<table><tr><td>Method</td><td>Latency</td></tr><tr><td>DeltaGuard</td><td>12.4ms</td></tr></table>

# References
Doe et al. 2025. Excluded Reference.
"""
        parts = partition_paper_sections(md_paper)
        self.assertIn("DeltaGuard", parts["sections"]["abstract"])
        self.assertIn("PQ(x)", parts["sections"]["method"])
        self.assertIn("12.4ms", parts["sections"]["experiments"])
        self.assertNotIn("Excluded Reference", parts["sections"]["experiments"])


if __name__ == "__main__":
    unittest.main()
