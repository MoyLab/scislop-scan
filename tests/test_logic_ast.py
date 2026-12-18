"""logic_ast 模块与模块化底座单元测试（纯标准库）.

运行:
    python3 -m unittest discover -s tests -v
"""

import hashlib
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS_MODULES = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "modules"
if str(SCRIPTS_MODULES) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_MODULES))

from base import (  # noqa: E402
    MODULE_REGISTRY,
    BaseModule,
    DocumentContext,
    Finding,
    ModuleResult,
    extract_text_from_file,
    get_module,
)
import mineru_extractor  # noqa: E402
import legacy_adapters  # noqa: E402, F401
from logic_ast import (  # noqa: E402
    LogicASTModule,
    export_ir_skeleton,
    lint_logic_ir,
    merge_verifier_patch,
    slice_paper_for_logic,
    validate_logic_ir,
)
from logic_ast.cli import main as cli_main  # noqa: E402
from logic_ast.slicer import _is_extraction_noisy  # noqa: E402


SAMPLE_PAPER_LATE_RW = """
Confidential review copy. Do not distribute.

Awesome Paper Title

Abstract
Large language models struggle with strict formal verification in real-world codebases.
We introduce VeriGraph, a lightweight static checker that validates loop invariants automatically.

1. Introduction
Formal verification has long been essential for mission-critical software systems.
However, manual annotation of loop invariants requires deep domain expertise and substantial engineering time.
To address this bottleneck, VeriGraph constructs a symbolic control-flow summary before invoking an SMT solver.
In addition, our implementation integrates seamlessly with existing C compilers without runtime overhead.

1.1 Contributions
We summarize our main contributions across three real-world embedded benchmarks below.

2. Methodology
2.1 Symbolic Summarization
The rest of the methodology section explains SMT encoding details that are omitted from narrative slicing.

5. Experiments
We evaluate VeriGraph on fifty benchmark programs and observe significant speedups.

6. Related Work
Prior static analyzers rely heavily on manual loop templates.
In contrast, learning-based invariant synthesizers generalize across patterns, yet often produce unsound candidates.
Different from purely neural predictors, VeriGraph enforces SMT soundness at every synthesis step.
Early heuristic tools also suffer from high false-positive rates on pointer-heavy loops.
By combining symbolic slicing with counterexample filtering, our design avoids both limitations.
Compared with prior hybrid checkers, VeriGraph reduces annotation burden by an order of magnitude.

References
[1] A. Researcher. Formal Verification Survey. 2022.
"""


class ModuleBaseTests(unittest.TestCase):
    def test_document_context_and_registry(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "demo.txt"
            p.write_text("Line 1 hyphen-\nated word.\n12\nUnder review at ICLR\n", encoding="utf-8")
            ctx = DocumentContext.from_path(str(p))
            self.assertEqual(ctx.paper_id, "demo")
            self.assertIn("hyphenated word.", ctx.cleaned_text)
            self.assertNotIn("\n12\n", ctx.cleaned_text)

        self.assertIn("logic_ast", MODULE_REGISTRY)
        mod = get_module("logic_ast")
        self.assertIsInstance(mod, BaseModule)
        self.assertEqual(mod.kind, "agentic")
        skipped = mod.run(DocumentContext(paper_id="empty"))
        self.assertEqual(skipped.status, "SKIPPED")


class SlicerTests(unittest.TestCase):
    def test_slices_intro_and_late_related_work_and_strips_watermark(self):
        pkt = slice_paper_for_logic(SAMPLE_PAPER_LATE_RW, paper_id="demo_late_rw")
        self.assertEqual(pkt["schema_version"], "logic-slice-v0.1")
        self.assertEqual(pkt["sections_found"], ["abstract", "introduction", "related_work"])
        # Methodology 与 References 不应混入
        joined = " ".join(s["text"] for s in pkt["sentences"])
        self.assertNotIn("SMT encoding details", joined)
        self.assertNotIn("Formal Verification Survey", joined)
        self.assertNotIn("Confidential review copy", joined)
        # 1.1 Contributions 属于 Introduction 子节，不应截断 Introduction
        self.assertIn("three real-world embedded benchmarks", joined)
        # 检查句子 ID 连续性
        ids = [s["id"] for s in pkt["sentences"]]
        self.assertEqual(ids, [f"S{i}" for i in range(1, len(ids) + 1)])
        # 检查句首连接词预标
        by_text = {s["text"]: s for s in pkt["sentences"]}
        however_sent = next(v for k, v in by_text.items() if k.startswith("However, manual annotation"))
        self.assertEqual(however_sent["explicit_connective"]["expected_rel"], "contrast")
        add_sent = next(v for k, v in by_text.items() if k.startswith("In addition, our implementation"))
        self.assertEqual(add_sent["explicit_connective"]["expected_rel"], "addition")

    def test_slices_small_caps_headings_and_skips_figure_captions(self):
        small_caps_doc = """
A BSTRACT
We study safe multi-agent planning in dynamic networks.
Our solver prunes unsafe branches early.

I NTRODUCTION

Multi-agent planning faces exponential state explosion across sparse graphs.
However, naive pruning breaks completeness under delayed observations.

Figure 1: Architecture diagram with labels Agent A and Solver B.

1.1

C ONTRIBUTIONS

We formalize certified pruning bounds for general acyclic policies.

R ELATED W ORK

Prior decentralized planners rely on optimistic value iteration.
In contrast, our approach guarantees safety invariants deterministically.

P ROTOCOL AND M ETHODS
This methodology paragraph must not leak into related work slicing.

R EFERENCES
[1] Placeholder citation entry.
"""
        pkt = slice_paper_for_logic(small_caps_doc, paper_id="sc_demo")
        self.assertEqual(pkt["sections_found"], ["abstract", "introduction", "related_work"])
        joined = " ".join(s["text"] for s in pkt["sentences"])
        self.assertIn("exponential state explosion", joined)
        self.assertIn("certified pruning bounds", joined)
        self.assertIn("optimistic value iteration", joined)
        self.assertNotIn("Architecture diagram", joined)
        self.assertNotIn("must not leak", joined)
        self.assertNotIn("Placeholder citation", joined)


class SchemaAndLinterTests(unittest.TestCase):
    def _make_clean_slice(self):
        return {
            "schema_version": "logic-slice-v0.1",
            "paper_id": "clean_1",
            "sections_found": ["abstract", "introduction", "related_work"],
            "section_counts": {"abstract": 2, "introduction": 5, "related_work": 6},
            "sentences": [
                {"id": "S1", "section": "abstract", "text": "We study long-context retrieval drift in multi-hop QA.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S2", "section": "abstract", "text": "We propose AnchorTree to stabilize evidence selection.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S3", "section": "introduction", "text": "Multi-hop question answering requires chaining facts across documents.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S4", "section": "introduction", "text": "Existing dense retrievers fail when intermediate entities shift.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S5", "section": "introduction", "text": "Specifically, entity drift breaks step-two recall on distractor passages.", "explicit_connective": {"word": "Specifically", "expected_rel": "elaboration"}, "has_bare_anaphora": False},
                {"id": "S6", "section": "introduction", "text": "To address this entity drift, we introduce AnchorTree, a hierarchical verification index.", "explicit_connective": {"word": "To address", "expected_rel": "cause"}, "has_bare_anaphora": False},
                {"id": "S7", "section": "introduction", "text": "Experiments on HotpotQA verify a 6.4 point F1 improvement.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S8", "section": "related_work", "text": "Dense passage retrieval encodes queries independently.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S9", "section": "related_work", "text": "However, static embeddings ignore hop-level dependency.", "explicit_connective": {"word": "However", "expected_rel": "contrast"}, "has_bare_anaphora": False},
                {"id": "S10", "section": "related_work", "text": "Graph-based retrievers model entities explicitly.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S11", "section": "related_work", "text": "Unlike prior graph methods, AnchorTree prunes ungrounded hops dynamically.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S12", "section": "related_work", "text": "Rerankers improve top-k precision at high latency.", "explicit_connective": None, "has_bare_anaphora": False},
                {"id": "S13", "section": "related_work", "text": "In contrast, our tree filter runs in sub-linear time.", "explicit_connective": {"word": "In contrast", "expected_rel": "contrast"}, "has_bare_anaphora": False},
            ],
        }

    def test_validate_filters_hallucinations_and_downgrades_unexplained_leap(self):
        sl = self._make_clean_slice()
        dirty_ir = {
            "paper_id": "clean_1",
            "blocks": [
                {
                    "block_id": "bb0",
                    "section": "abstract",
                    "goal": "Summarize drift problem",
                    "sent_ids": ["S1", "S2", "S999"],
                    "propositions": [
                        {"prop_id": "p1", "sent_id": "S1", "scope": "multi-hop QA", "claim": "drift harms chaining", "depends_on": ["p_ghost"], "role": "problem"},
                        {"prop_id": "p2", "sent_id": "S2", "scope": "AnchorTree", "claim": "stabilizes selection", "depends_on": ["p1"], "role": "bad_role"},
                        {"prop_id": "p_bad", "sent_id": "S777", "scope": "x", "claim": "y", "depends_on": [], "role": "fact"},
                    ],
                },
                {
                    "block_id": "bb_empty",
                    "section": "introduction",
                    "goal": "Invalid block",
                    "sent_ids": ["S888"],
                    "propositions": [],
                },
            ],
            "transitions": [
                # 缺少 missing_bridge 时必须被降级为 smooth
                {"src_block": "bb0", "dst_block": "bb0", "from_sent": "S1", "to_sent": "S2", "status": "logic_leap", "missing_bridge": ""},
                # 引用无效 block_id
                {"src_block": "bb0", "dst_block": "bb_missing", "from_sent": "S2", "to_sent": "S3", "status": "smooth", "missing_bridge": ""},
            ],
            "semantic_defects": [
                {"defect_type": "INVALID_TYPE", "sent_ids": ["S1"], "block_id": "bb0", "evidence_span": "x", "reason": "bad"},
                {"defect_type": "TAUTOLOGY", "sent_ids": ["S999"], "block_id": "bb0", "evidence_span": "x", "reason": "bad sid"},
                {"defect_type": "TAUTOLOGY", "sent_ids": ["S2"], "block_id": "bb_missing", "evidence_span": "AnchorTree", "reason": "valid reason"},
            ],
        }
        norm, warns = validate_logic_ir(dirty_ir, slice_packet=sl)
        self.assertEqual(norm["schema_version"], "logic-ir-v0.2")
        self.assertEqual(len(norm["blocks"]), 1)
        self.assertEqual(norm["blocks"][0]["sent_ids"], ["S1", "S2"])
        self.assertEqual(norm["blocks"][0]["propositions"][0]["depends_on"], [])
        self.assertEqual(norm["blocks"][0]["propositions"][1]["role"], "fact")
        self.assertEqual(len(norm["transitions"]), 1)
        self.assertEqual(norm["transitions"][0]["status"], "smooth")
        self.assertEqual(len(norm["semantic_defects"]), 1)
        self.assertEqual(norm["semantic_defects"][0]["block_id"], "")
        self.assertGreaterEqual(len(warns), 6)

    def test_clean_paper_with_smooth_blocks_and_cross_section_returns_ok(self):
        sl = self._make_clean_slice()
        clean_ir = {
            "blocks": [
                {
                    "block_id": "bb0",
                    "section": "abstract",
                    "goal": "State problem and solution",
                    "sent_ids": ["S1", "S2"],
                    "propositions": [
                        {"prop_id": "p1", "sent_id": "S1", "scope": "multi-hop QA", "claim": "entity drift degrades QA", "depends_on": [], "role": "problem"},
                        {"prop_id": "p2", "sent_id": "S2", "scope": "AnchorTree", "claim": "tree pruning stabilizes retrieval", "depends_on": ["p1"], "role": "method"},
                    ],
                },
                {
                    "block_id": "bb1",
                    "section": "introduction",
                    "goal": "Derive AnchorTree from entity drift gap",
                    "sent_ids": ["S3", "S4", "S5", "S6", "S7"],
                    "propositions": [
                        {"prop_id": "p3", "sent_id": "S3", "scope": "multi-hop QA", "claim": "requires fact chaining", "depends_on": [], "role": "fact"},
                        {"prop_id": "p4", "sent_id": "S4", "scope": "dense retrievers", "claim": "fail on entity shift", "depends_on": ["p3"], "role": "gap"},
                        {"prop_id": "p5", "sent_id": "S5", "scope": "entity drift", "claim": "hurts step-two recall", "depends_on": ["p4"], "role": "example"},
                        {"prop_id": "p6", "sent_id": "S6", "scope": "AnchorTree", "claim": "hierarchical verification index", "depends_on": ["p5"], "role": "method"},
                        {"prop_id": "p7", "sent_id": "S7", "scope": "HotpotQA", "claim": "+6.4 F1", "depends_on": ["p6"], "role": "claim"},
                    ],
                },
                {
                    "block_id": "bb2",
                    "section": "related_work",
                    "goal": "Contrast prior retrievers with AnchorTree",
                    "sent_ids": ["S8", "S9", "S10", "S11", "S12", "S13"],
                    "propositions": [
                        {"prop_id": "p8", "sent_id": "S8", "scope": "DPR", "claim": "independent encoding", "depends_on": [], "role": "prior"},
                        {"prop_id": "p9", "sent_id": "S9", "scope": "static embeddings", "claim": "ignore hop dependency", "depends_on": ["p8"], "role": "gap"},
                    ],
                },
            ],
            "transitions": [
                # 即便摘要到引言写了说明，跨 abstract -> introduction 边界不计为逻辑跳步
                {"src_block": "bb0", "dst_block": "bb1", "from_sent": "S2", "to_sent": "S3", "status": "logic_leap", "missing_bridge": "section restart"},
                {"src_block": "bb1", "dst_block": "bb2", "from_sent": "S7", "to_sent": "S8", "status": "smooth", "missing_bridge": ""},
            ],
            "semantic_defects": [],
        }
        res = lint_logic_ir(clean_ir, slice_packet=sl)
        self.assertEqual(res.status, "OK")
        self.assertEqual(len(res.findings), 0)
        self.assertEqual(res.metrics["weighted_defect_score"], 0)
        self.assertEqual(res.metrics["defect_density_per_100_sents"], 0.0)
        self.assertEqual(res.metrics["block_count"], 3)
        self.assertEqual(res.metrics["proposition_count"], 9)

    def test_all_six_semantic_passes_fire_dedup_and_compute_density(self):
        sl = self._make_clean_slice()
        bad_ir = {
            "blocks": [
                {
                    "block_id": "bb0",
                    "section": "introduction",
                    "goal": "Review prior work",
                    "sent_ids": ["S3", "S4", "S5"],
                    "propositions": [
                        {"prop_id": "p3", "sent_id": "S3", "scope": "QA", "claim": "fact chaining", "depends_on": [], "role": "fact"},
                        {"prop_id": "p4", "sent_id": "S4", "scope": "dense", "claim": "entity shift", "depends_on": ["p3"], "role": "gap"},
                        {"prop_id": "p5", "sent_id": "S5", "scope": "drift", "claim": "hurts recall", "depends_on": ["p4"], "role": "gap"},
                    ],
                },
                {
                    "block_id": "bb1",
                    "section": "introduction",
                    "goal": "Propose solution",
                    "sent_ids": ["S6", "S7"],
                    "propositions": [
                        {"prop_id": "p6", "sent_id": "S6", "scope": "scalars", "claim": "three scalars", "depends_on": [], "role": "method"},
                        {"prop_id": "p7", "sent_id": "S7", "scope": "HotpotQA", "claim": "wins", "depends_on": ["p6"], "role": "claim"},
                    ],
                },
                {
                    "block_id": "bb2",
                    "section": "related_work",
                    "goal": "Related work",
                    "sent_ids": ["S8", "S9", "S10", "S11", "S12", "S13"],
                    "propositions": [
                        {"prop_id": "p8", "sent_id": "S8", "scope": "DPR", "claim": "encodes independently", "depends_on": [], "role": "prior"},
                    ],
                },
            ],
            "transitions": [
                {"src_block": "bb0", "dst_block": "bb1", "from_sent": "S5", "to_sent": "S6", "status": "logic_leap", "missing_bridge": "未解释为何用层次索引解决实体漂移"},
                {"src_block": "bb1", "dst_block": "bb2", "from_sent": "S7", "to_sent": "S8", "status": "scope_shift", "missing_bridge": "对象从实验评估突然跳到 DPR 编码"},
            ],
            "semantic_defects": [
                # 与第一条 transition 相同 (NON_SEQUITUR, [S5, S6]) 应自动去重，不重复计分
                {"defect_type": "NON_SEQUITUR", "sent_ids": ["S6", "S5"], "block_id": "bb1", "evidence_span": "To address", "reason": "duplicate"},
                {"defect_type": "UNINTRODUCED_CONCEPT", "sent_ids": ["S6"], "block_id": "bb1", "evidence_span": "AnchorTree", "reason": "未解释内部索引构建机制"},
                {"defect_type": "TAUTOLOGY", "sent_ids": ["S4", "S5"], "block_id": "bb0", "evidence_span": "entity drift", "reason": "换词复述 S4 问题无新信息"},
                {"defect_type": "BOGUS_PARALLELISM", "sent_ids": ["S10"], "block_id": "bb2", "evidence_span": "three metrics", "reason": "硬塞无关并列维度"},
                {"defect_type": "UNEXPLAINED_ASSERTION", "sent_ids": ["S7"], "block_id": "bb1", "evidence_span": "verify a 6.4 point", "reason": "缺少前提与实验条件"},
            ],
        }
        res = lint_logic_ir(bad_ir, slice_packet=sl)
        rule_ids = {f.rule_id for f in res.findings}
        self.assertEqual(
            rule_ids,
            {
                "NON_SEQUITUR",
                "SCOPE_SHIFT",
                "UNINTRODUCED_CONCEPT",
                "TAUTOLOGY",
                "BOGUS_PARALLELISM",
                "UNEXPLAINED_ASSERTION",
            },
        )
        # 共 6 条去重后告警: 3 HIGH (NON_SEQUITUR, SCOPE_SHIFT, UNINTRODUCED_CONCEPT) + 3 MEDIUM (TAUTOLOGY, BOGUS_PARALLELISM, UNEXPLAINED_ASSERTION)
        self.assertEqual(len(res.findings), 6)
        self.assertEqual(res.metrics["high_count"], 3)
        self.assertEqual(res.metrics["medium_count"], 3)
        self.assertEqual(res.metrics["weighted_defect_score"], 15)
        self.assertEqual(res.metrics["smooth_transition_ratio"], 0.0)
        self.assertAlmostEqual(res.metrics["defect_density_per_100_sents"], round(15 / 13 * 100.0, 2))
        self.assertEqual(res.status, "ALERT")

    def test_cli_slice_and_lint_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            paper_p = td_p / "sample.txt"
            slice_p = td_p / "slice.json"
            ir_p = td_p / "ir.json"
            paper_p.write_text(SAMPLE_PAPER_LATE_RW, encoding="utf-8")

            rc1 = cli_main(["slice", str(paper_p), "--out", str(slice_p), "--paper-id", "CLI_DEMO"])
            self.assertEqual(rc1, 0)
            sl = json.loads(slice_p.read_text(encoding="utf-8"))
            self.assertEqual(sl["paper_id"], "CLI_DEMO")

            ir_p.write_text(
                json.dumps(
                    {
                        "schema_version": "logic-ir-v0.2",
                        "paper_id": "CLI_DEMO",
                        "blocks": [
                            {
                                "block_id": "bb0",
                                "section": "abstract",
                                "goal": "Summary",
                                "sent_ids": [s["id"] for s in sl["sentences"]],
                                "propositions": [
                                    {"prop_id": f"p{i}", "sent_id": s["id"], "scope": "verifier", "claim": "checks loops", "depends_on": [], "role": "fact"}
                                    for i, s in enumerate(sl["sentences"], 1)
                                ],
                            }
                        ],
                        "transitions": [],
                        "semantic_defects": [],
                    }
                ),
                encoding="utf-8",
            )
            rc2 = cli_main(["lint", str(ir_p), "--slice", str(slice_p), "--json"])
            self.assertEqual(rc2, 0)

    def test_extraction_noisy_detection_and_linter_exemption(self):
        self.assertTrue(_is_extraction_noisy("This belongs to question category. how it changes as token counts scale."))
        self.assertTrue(_is_extraction_noisy("Prior work (Smith et al. (2020) and (Brown et al. shows gains."))
        self.assertTrue(_is_extraction_noisy("Full re- re-training requires large clusters."))
        self.assertFalse(_is_extraction_noisy("For example, e.g. ResNet-50 reaches 76.2% under standard schedules."))

        sl = self._make_clean_slice()
        sl["sentences"][3]["extraction_noisy"] = True
        ir = {
            "blocks": [
                {
                    "block_id": "bb0",
                    "section": "introduction",
                    "goal": "Context",
                    "sent_ids": ["S3", "S4"],
                    "propositions": [
                        {"prop_id": "p3", "sent_id": "S3", "scope": "QA", "claim": "requires chaining", "depends_on": [], "role": "fact", "info_gain": "new_scope"},
                        {"prop_id": "p4", "sent_id": "S4", "scope": "broken", "claim": "garbled", "depends_on": [], "role": "problem", "info_gain": "restate"},
                    ],
                },
                {
                    "block_id": "bb1",
                    "section": "introduction",
                    "goal": "Next step",
                    "sent_ids": ["S5"],
                    "propositions": [
                        {"prop_id": "p5", "sent_id": "S5", "scope": "QA", "claim": "recall drops", "depends_on": ["p3"], "role": "gap", "info_gain": "new_evidence"},
                    ],
                },
            ],
            "transitions": [
                # S4 为 extraction_noisy=True，跳转断层告警必须被自动豁免
                {"src_block": "bb0", "dst_block": "bb1", "from_sent": "S4", "to_sent": "S5", "status": "logic_leap", "missing_bridge": "garbled OCR jump"},
            ],
            "semantic_defects": [
                {"defect_type": "NON_SEQUITUR", "sent_ids": ["S4", "S5"], "block_id": "bb0", "evidence_span": "garbled", "reason": "noisy join"},
            ],
        }
        res = lint_logic_ir(ir, slice_packet=sl)
        self.assertEqual(res.status, "OK")
        self.assertEqual(len(res.findings), 0)
        self.assertEqual(res.metrics["noisy_sentence_cnt"], 1)
        self.assertEqual(res.metrics["noisy_exempted_cnt"], 2)

    def test_info_gain_and_parallel_items_auto_trigger_in_body_only(self):
        sl = self._make_clean_slice()
        ir = {
            "blocks": [
                {
                    "block_id": "bb_abs",
                    "section": "abstract",
                    "goal": "Abstract",
                    "sent_ids": ["S1", "S2"],
                    "propositions": [
                        # Abstract 内 restate 与 slogan_only 应予豁免
                        {"prop_id": "p1", "sent_id": "S1", "scope": "QA", "claim": "restates title", "depends_on": [], "role": "fact", "info_gain": "restate"},
                        {"prop_id": "p2", "sent_id": "S2", "scope": "AnchorTree", "claim": "paradigm shift", "depends_on": [], "role": "claim", "info_gain": "slogan_only"},
                    ],
                },
                {
                    "block_id": "bb_intro",
                    "section": "introduction",
                    "goal": "Intro",
                    "sent_ids": ["S3", "S4", "S5"],
                    "propositions": [
                        {"prop_id": "p3", "sent_id": "S3", "scope": "QA", "claim": "chaining", "depends_on": [], "role": "fact", "info_gain": "new_scope", "parallel_items": ["latency", "privacy", "licensing"], "parallel_grounded": False},
                        {"prop_id": "p4", "sent_id": "S4", "scope": "QA", "claim": "same as S3", "depends_on": ["p3"], "role": "gap", "info_gain": "restate"},
                        {"prop_id": "p5", "sent_id": "S5", "scope": "QA", "claim": "defines frontier", "depends_on": ["p4"], "role": "claim", "info_gain": "slogan_only"},
                    ],
                },
            ],
            "transitions": [],
            "semantic_defects": [],
        }
        res = lint_logic_ir(ir, slice_packet=sl)
        rule_ids = {f.rule_id for f in res.findings}
        self.assertEqual(rule_ids, {"BOGUS_PARALLELISM", "TAUTOLOGY", "UNEXPLAINED_ASSERTION"})
        self.assertEqual(res.metrics["tautology_cnt"], 1)
        self.assertEqual(res.metrics["bogus_parallelism_cnt"], 1)
        self.assertEqual(res.metrics["unexplained_assertion_cnt"], 1)
        self.assertEqual(res.status, "ALERT")

    def test_skeleton_export_and_merge_verifier_patch(self):
        sl = self._make_clean_slice()
        sl["sentences"][3]["extraction_noisy"] = True
        base_ir = {
            "paper_id": "clean_1",
            "blocks": [
                {
                    "block_id": "bb0",
                    "section": "introduction",
                    "goal": "Context",
                    "sent_ids": ["S3", "S4"],
                    "propositions": [
                        {"prop_id": "p3", "sent_id": "S3", "scope": "QA", "claim": "chaining", "depends_on": [], "role": "fact", "parallel_items": ["a", "b", "c"]},
                        {"prop_id": "p4", "sent_id": "S4", "scope": "dense", "claim": "entity shift", "depends_on": ["p3"], "role": "gap"},
                    ],
                },
                {
                    "block_id": "bb1",
                    "section": "introduction",
                    "goal": "Method",
                    "sent_ids": ["S5"],
                    "propositions": [
                        {"prop_id": "p5", "sent_id": "S5", "scope": "three scalars", "claim": "scalar rule", "depends_on": [], "role": "method"},
                    ],
                },
            ],
            "transitions": [
                {"src_block": "bb0", "dst_block": "bb1", "from_sent": "S4", "to_sent": "S5", "status": "smooth", "missing_bridge": ""},
            ],
            "semantic_defects": [],
        }

        skel = export_ir_skeleton(base_ir, slice_packet=sl)
        self.assertEqual(skel["schema_version"], "logic-skeleton-v0.1")
        self.assertEqual(skel["noisy_sent_ids"], ["S4"])
        self.assertTrue(skel["adjacent_transitions"][0]["involves_noisy"])

        patch = {
            "paper_id": "clean_1",
            "transitions": [
                {"src_block": "bb0", "dst_block": "bb1", "from_sent": "S3", "to_sent": "S5", "status": "scope_shift", "missing_bridge": "sudden jump to scalars"},
            ],
            "proposition_updates": [
                {"prop_id": "p3", "parallel_grounded": False},
            ],
            "semantic_defects": [
                {"defect_type": "TAUTOLOGY", "sent_ids": ["S3"], "block_id": "bb0", "evidence_span": "chaining", "reason": "restates prior"},
                {"defect_type": "TAUTOLOGY", "sent_ids": ["S999"], "block_id": "bb0", "evidence_span": "ghost", "reason": "hallucinated sid"},
            ],
        }
        merged = merge_verifier_patch(base_ir, patch, slice_packet=sl)
        self.assertEqual(merged["transitions"][0]["status"], "scope_shift")
        self.assertFalse(merged["blocks"][0]["propositions"][0]["parallel_grounded"])
        self.assertEqual(len(merged["semantic_defects"]), 1)

        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            ir_p = td_p / "ir.json"
            sl_p = td_p / "sl.json"
            sk_p = td_p / "skel.json"
            pa_p = td_p / "patch.json"
            ir_p.write_text(json.dumps(base_ir), encoding="utf-8")
            sl_p.write_text(json.dumps(sl), encoding="utf-8")
            pa_p.write_text(json.dumps(patch), encoding="utf-8")
            self.assertEqual(cli_main(["skeleton", str(ir_p), "--slice", str(sl_p), "--out", str(sk_p)]), 0)
            self.assertTrue(sk_p.is_file())
            self.assertEqual(cli_main(["lint", str(ir_p), "--slice", str(sl_p), "--patch", str(pa_p), "--json"]), 0)

    def test_legacy_adapters_registered_and_return_module_result(self):
        for name in ("ndld", "probe", "citation", "logic_ast"):
            self.assertIn(name, MODULE_REGISTRY)
        nd_mod = get_module("ndld")
        self.assertEqual(nd_mod.kind, "deterministic")
        skipped = nd_mod.run(DocumentContext(paper_id="short", raw_text="Too short text."))
        self.assertEqual(skipped.status, "SKIPPED")

        probe_mod = get_module("probe")
        self.assertEqual(probe_mod.run(DocumentContext(paper_id="no_file")).status, "SKIPPED")
        cite_mod = get_module("citation")
        self.assertEqual(cite_mod.run(DocumentContext(paper_id="empty_cite", raw_text="")).status, "SKIPPED")

    def test_mineru_agent_pipeline_cache_and_auto_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            pdf_p = td_p / "paper.pdf"
            cache_dir = td_p / "cache"
            pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
            pdf_p.write_bytes(pdf_bytes)
            md_body = "# Abstract\n\nThis method uses neural symbolic verification.\n"

            class _FakeResp:
                def __init__(self, payload: bytes, status: int = 200):
                    self._payload = payload
                    self.status = status

                def read(self) -> bytes:
                    return self._payload

                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

            calls = []

            def _fake_put(upload_url, data, timeout=120):
                calls.append(("PUT", upload_url))
                self.assertEqual(upload_url, "https://upload.test/put")
                self.assertEqual(data, pdf_bytes)

            def _fake_urlopen(req, timeout=60):
                url = req.full_url
                method = req.get_method()
                calls.append((method, url))
                if url.endswith("/api/v1/agent/parse/file"):
                    return _FakeResp(json.dumps({"code": 0, "data": {"task_id": "t1", "file_url": "https://upload.test/put"}}).encode())
                if url.endswith("/api/v1/agent/parse/t1"):
                    return _FakeResp(json.dumps({"code": 0, "data": {"state": "done", "markdown_url": "https://cdn.test/res.md"}}).encode())
                if url == "https://cdn.test/res.md":
                    return _FakeResp(md_body.encode("utf-8"))
                raise AssertionError(f"Unexpected URL: {method} {url}")

            with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen), \
                 mock.patch.object(mineru_extractor, "_http_put_binary", side_effect=_fake_put):
                out1, ext1 = extract_text_from_file(str(pdf_p), pdf_backend="mineru", mineru_cache_dir=str(cache_dir))
            self.assertEqual(ext1, "mineru")
            self.assertIn("neural symbolic verification", out1)
            self.assertEqual(len(calls), 4)

            digest = hashlib.sha256(pdf_bytes).hexdigest()
            self.assertTrue((cache_dir / f"{digest}.md").is_file())

            # Second read hits SHA-256 cache without network calls
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("should not call network on cache hit")):
                out2, ext2 = extract_text_from_file(str(pdf_p), pdf_backend="mineru", mineru_cache_dir=str(cache_dir))
            self.assertEqual(out2, out1)
            self.assertEqual(ext2, "mineru")

            # auto mode falls back cleanly to local PyMuPDF when MinerU fails
            with mock.patch.object(mineru_extractor, "extract_pdf_via_mineru", side_effect=RuntimeError("network down")), \
                 mock.patch("base._extract_pdf_via_fitz_columns", return_value="Local column fallback text"):
                out3, ext3 = extract_text_from_file(str(pdf_p), pdf_backend="auto")
            self.assertEqual(ext3, "pymupdf:columns")
            self.assertEqual(out3, "Local column fallback text")

    def test_markdown_heading_image_and_table_stripping(self):
        md_doc = """
# Title of Paper

# Abstract

Large language models struggle with multi-step reasoning under noisy tool output.
We propose a deterministic verifier that checks state transitions cleanly.

# 1 Introduction

![](images/pipeline_fig1.png)

Existing approaches omit explicit precondition checks during agent synthesis.

<table><tr><td>Model</td><td>Acc</td></tr><tr><td>Ours</td><td>91.2</td></tr></table>

Therefore, we formalize state invariants over execution traces in every step.

# 3 Method

The invariant checker compiles transition guards directly into boolean predicates.

# References

Smith, J. 2024. Fake Reference Should Not Appear.
"""
        sl = slice_paper_for_logic(md_doc, paper_id="MD_DEMO")
        self.assertEqual(sl["sections_found"], ["abstract", "introduction"])
        joined = " ".join(s["text"] for s in sl["sentences"])
        self.assertNotIn("pipeline_fig1", joined)
        self.assertNotIn("<table>", joined)
        self.assertNotIn("91.2", joined)
        self.assertNotIn("invariant checker compiles", joined)
        self.assertNotIn("Fake Reference", joined)

    def test_column_interleave_risk_and_bridged_noisy_exemption(self):
        # Mix noisy joins + hyphenated breaks + glued heading `--3 Datasets`
        interleaved_intro = (
            "Abstract\n"
            "This study probes zero-shot detection under challenging prompts.\n\n"
            "1 Introduction\n"
            "First clean sentence introduces social media moderation tasks in real deployments.\n"
            "Broken join here. middle lowercase fragment shows vocabu- lary gap.\n"
            "Another torn line. fragment breaks across columns with genera- tion issues.\n"
            "Yet another split. continues with im- plicit toxicity misclassifications.\n"
            "Fourth split fragment. mentions misclas- sification across implicit datasets.\n"
            "--3 Datasets and metrics were built with two thousand annotated comments.\n"
            "Final clean sentence draws strong claims without further justification here.\n"
        )
        sl = slice_paper_for_logic(interleaved_intro, paper_id="INTERLEAVE")
        self.assertTrue(sl["column_interleave_suspected"])
        self.assertGreaterEqual(sl["noisy_sentence_count"], 4)

        # Build a controlled 5-sent clean packet where S2 is noisy bridge between S1 and S3
        ctrl_sl = self._make_clean_slice()
        ctrl_sl["sentences"][2]["extraction_noisy"] = True  # S3 becomes noisy bridge
        ctrl_sl["column_interleave_suspected"] = True
        ir = {
            "paper_id": "ctrl",
            "blocks": [
                {
                    "block_id": "bb0",
                    "section": "introduction",
                    "goal": "Context",
                    "sent_ids": ["S1", "S2", "S3"],
                    "propositions": [
                        {"prop_id": "p1", "sent_id": "S1", "scope": "a", "claim": "c1", "depends_on": [], "role": "fact", "info_gain": "new_scope"},
                        {"prop_id": "p2", "sent_id": "S2", "scope": "a", "claim": "c2", "depends_on": ["p1"], "role": "reason", "info_gain": "new_evidence"},
                        {"prop_id": "p3", "sent_id": "S3", "scope": "b", "claim": "c3", "depends_on": [], "role": "gap", "info_gain": "new_scope"},
                    ],
                },
                {
                    "block_id": "bb1",
                    "section": "introduction",
                    "goal": "Gap",
                    "sent_ids": ["S4", "S5"],
                    "propositions": [
                        {"prop_id": "p4", "sent_id": "S4", "scope": "a", "claim": "c4", "depends_on": ["p2"], "role": "setup", "info_gain": "new_evidence"},
                        {"prop_id": "p5", "sent_id": "S5", "scope": "a", "claim": "c5", "depends_on": ["p4"], "role": "goal", "info_gain": "new_evidence"},
                    ],
                },
            ],
            "transitions": [
                # bb0 contains S3(noisy) under column_interleave_suspected=True -> exempt
                {"src_block": "bb0", "dst_block": "bb1", "from_sent": "S2", "to_sent": "S4", "status": "logic_leap", "missing_bridge": "interleaved jump"},
            ],
            "semantic_defects": [
                # Spans across S3 (noisy=True) between S2 and S4 -> exempt
                {"defect_type": "NON_SEQUITUR", "sent_ids": ["S2", "S4"], "block_id": "bb0", "evidence_span": "jump", "reason": "bridged by noisy S3"},
            ],
        }
        res = lint_logic_ir(ir, slice_packet=ctrl_sl)
        self.assertEqual(res.status, "OK")
        self.assertEqual(res.metrics["noisy_exempted_cnt"], 2)
        self.assertTrue(res.metrics["column_interleave_suspected"])

        # Without interleave/noisy bridge, genuine logic leap still triggers
        ctrl_sl["sentences"][2]["extraction_noisy"] = False
        ctrl_sl["column_interleave_suspected"] = False
        res_real = lint_logic_ir(ir, slice_packet=ctrl_sl)
        self.assertGreaterEqual(res_real.metrics["high_count"], 1)
        self.assertEqual(res_real.findings[0].rule_id, "NON_SEQUITUR")

    def test_mineru_auto_trims_over_20_page_pdf_without_token(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            pdf_p = td_p / "long_paper.pdf"
            cache_dir = td_p / "cache"
            orig_bytes = b"%PDF-1.4\n%long-original-pdf-25-pages\n"
            trimmed_bytes = b"%PDF-1.4\n%trimmed-main-body-11-pages\n"
            pdf_p.write_bytes(orig_bytes)

            uploaded = []

            class _Resp:
                def __init__(self, body: bytes):
                    self._body = body

                def read(self):
                    return self._body

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            def _fake_put(url, data, timeout=120):
                uploaded.append(data)

            def _fake_urlopen(req, timeout=60):
                url = req.full_url
                if url.endswith("/api/v1/agent/parse/file"):
                    return _Resp(json.dumps({"code": 0, "data": {"task_id": "trim1", "file_url": "https://u.test/p"}}).encode())
                if url.endswith("/api/v1/agent/parse/trim1"):
                    return _Resp(json.dumps({"code": 0, "data": {"state": "done", "markdown_url": "https://cdn.test/m.md"}}).encode())
                if url == "https://cdn.test/m.md":
                    return _Resp(b"# Abstract\n\nTrimmed paper works cleanly.\n")
                raise AssertionError(url)

            with mock.patch.dict("os.environ", {"MINERU_API_TOKEN": ""}, clear=False), \
                 mock.patch.object(mineru_extractor, "_count_pdf_pages_fast", return_value=25), \
                 mock.patch.object(mineru_extractor, "_trim_pdf_to_main_body_bytes", return_value=(trimmed_bytes, 25, 11)), \
                 mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen), \
                 mock.patch.object(mineru_extractor, "_http_put_binary", side_effect=_fake_put):
                out, ext = extract_text_from_file(str(pdf_p), pdf_backend="mineru", mineru_cache_dir=str(cache_dir))

            self.assertEqual(ext, "mineru")
            self.assertEqual(uploaded, [trimmed_bytes])
            self.assertIn("Trimmed paper works cleanly.", out)
            orig_digest = hashlib.sha256(orig_bytes).hexdigest()
            self.assertTrue((cache_dir / f"{orig_digest}.md").is_file())

    def test_low_severity_synonym_cycling_and_fragmented_header(self):
        # 25 句切片上单条 LOW 缺陷权重=1，密度=4.0/100句 (<8.0) -> 保持 OK；两条同时出现 -> 密度=8.0/100句 -> WARN
        sentences = [
            {"id": f"S{i}", "section": "introduction", "text": f"Sentence {i} introduces concrete mechanism step {i}."}
            for i in range(1, 26)
        ]
        slice_pkt = {"paper_id": "low_guard", "sections_found": ["introduction"], "sentences": sentences}
        props = [
            {
                "prop_id": f"p{i}",
                "sent_id": f"S{i}",
                "scope": "solver",
                "claim": f"Step {i} mechanism.",
                "depends_on": [f"p{i - 1}"] if i > 1 else [],
                "role": "method",
                "info_gain": "new_mechanism",
            }
            for i in range(1, 26)
        ]

        ir_single = {
            "paper_id": "low_guard",
            "blocks": [
                {
                    "block_id": "bb0",
                    "section": "introduction",
                    "goal": "Concrete workflow",
                    "sent_ids": [f"S{i}" for i in range(1, 26)],
                    "propositions": props,
                }
            ],
            "transitions": [],
            "semantic_defects": [
                {
                    "defect_type": "SYNONYM_CYCLING",
                    "sent_ids": ["S3", "S4"],
                    "block_id": "bb0",
                    "evidence_span": "framework / pipeline / system / architecture",
                    "reason": "Adjacent sentences cycle four generic nouns for the same solver.",
                }
            ],
        }
        norm_ir, warnings = validate_logic_ir(ir_single, slice_packet=slice_pkt)
        self.assertEqual(warnings, [])
        self.assertEqual(len(norm_ir["semantic_defects"]), 1)

        res_single = lint_logic_ir(ir_single, slice_packet=slice_pkt)
        self.assertEqual(res_single.status, "OK")
        self.assertEqual(res_single.metrics["low_count"], 1)
        self.assertEqual(res_single.metrics["weighted_defect_score"], 1)
        self.assertEqual(res_single.metrics["synonym_cycling_cnt"], 1)
        self.assertEqual(res_single.metrics["fragmented_header_cnt"], 0)
        self.assertIn("LOW=1", res_single.summary)
        self.assertEqual(res_single.findings[0].severity, "LOW")

        ir_both = dict(ir_single)
        ir_both["semantic_defects"] = ir_single["semantic_defects"] + [
            {
                "defect_type": "FRAGMENTED_HEADER",
                "sent_ids": ["S10"],
                "block_id": "bb0",
                "evidence_span": "Data mapping plays a crucial role.",
                "reason": "Header opener merely restates the section title with zero detail.",
            }
        ]
        res_both = lint_logic_ir(ir_both, slice_packet=slice_pkt)
        self.assertEqual(res_both.status, "WARN")
        self.assertEqual(res_both.metrics["low_count"], 2)
        self.assertEqual(res_both.metrics["weighted_defect_score"], 2)
        self.assertEqual(res_both.metrics["synonym_cycling_cnt"], 1)
        self.assertEqual(res_both.metrics["fragmented_header_cnt"], 1)
        self.assertIn("LOW=2", res_both.summary)


if __name__ == "__main__":
    unittest.main()
