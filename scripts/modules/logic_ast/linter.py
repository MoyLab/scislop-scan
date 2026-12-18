#!/usr/bin/env python3
"""logic_ast v0.2 确定性语义逻辑 Verifier：在 LLVM 逻辑块 IR 上运行 6 条纯语义 Pass."""

import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from base import BaseModule, DocumentContext, Finding, ModuleResult, register_module  # noqa: E402
from logic_ast.schema import validate_logic_ir  # noqa: E402


LINTER_VERSION = "0.2.1"

_DEFECT_SEVERITY = {
    "NON_SEQUITUR": "HIGH",
    "SCOPE_SHIFT": "HIGH",
    "UNINTRODUCED_CONCEPT": "HIGH",
    "TAUTOLOGY": "MEDIUM",
    "BOGUS_PARALLELISM": "MEDIUM",
    "UNEXPLAINED_ASSERTION": "MEDIUM",
    "SYNONYM_CYCLING": "LOW",
    "FRAGMENTED_HEADER": "LOW",
}

_DEFECT_SUGGESTIONS = {
    "NON_SEQUITUR": "补全前句命题与后句结论之间的中间推导桥梁，或核实转折/因果靶点是否与前文真实对应。",
    "SCOPE_SHIFT": "显式声明研究对象、边界或简化建模假设的切换理由，避免主语与讨论范围暗中偷换。",
    "UNINTRODUCED_CONCEPT": "在首次出现该自造术语或关键概念处补充物理含义、机制解释或来源锚点。",
    "TAUTOLOGY": "合并或删去换词复述的空转句，改为补充具体机制、定量边界或实例展开。",
    "BOGUS_PARALLELISM": "拆解维度混杂或强行凑数的并列句，区分主次并核实每一项与上下文的真实联系。",
    "UNEXPLAINED_ASSERTION": "将该抽象断语展开为具体的机制说明、理论条件或实证依据，避免口号式跳接。",
    "SYNONYM_CYCLING": "统一本文方法或核心模块的指称术语（如固定使用专属简称），避免在相邻句中轮换使用 framework / paradigm / architecture / pipeline / mechanism 等泛化词造成指代模糊。",
    "FRAGMENTED_HEADER": "删去小节或段落开头复述标题重要性的空洞废话首句，直接切入具体定义、机制设定、公式或实验结论。",
}


def _extract_sent_num(sid: str) -> Optional[int]:
    m = re.match(r"^S(\d+)$", (sid or "").strip())
    return int(m.group(1)) if m else None


def lint_logic_ir(
    ir_data: Dict[str, Any],
    slice_packet: Optional[Dict[str, Any]] = None,
) -> ModuleResult:
    """对 `logic-ir-v0.2` 执行确定性静态语义审计，返回标准化 ModuleResult."""
    ir, warnings = validate_logic_ir(ir_data, slice_packet=slice_packet)

    sent_map: Dict[str, Dict[str, Any]] = {}
    if isinstance(slice_packet, dict) and isinstance(slice_packet.get("sentences"), list):
        for item in slice_packet["sentences"]:
            sid = str(item.get("id") or "").strip()
            if sid:
                sent_map[sid] = item

    block_map: Dict[str, Dict[str, Any]] = {b["block_id"]: b for b in ir["blocks"]}

    def section_of(sid: str, fallback_bid: str = "") -> str:
        if sid in sent_map:
            return str(sent_map[sid].get("section") or "unknown")
        if fallback_bid and fallback_bid in block_map:
            return str(block_map[fallback_bid].get("section") or "unknown")
        for b in ir["blocks"]:
            if sid in b["sent_ids"]:
                return str(b.get("section") or "unknown")
        return "unknown"

    def text_of(sid: str) -> str:
        if sid in sent_map:
            return str(sent_map[sid].get("text") or "")
        return ""

    if sent_map:
        total_sents = len(sent_map)
    else:
        uniq_sids: Set[str] = set()
        for b in ir["blocks"]:
            uniq_sids.update(b["sent_ids"])
        total_sents = len(uniq_sids)

    if total_sents == 0:
        return ModuleResult(
            module="logic_ast",
            version=LINTER_VERSION,
            status="SKIPPED",
            summary="无有效句子节点，跳过语义逻辑审计。",
            metrics={"total_sents": 0, "validation_warnings_cnt": len(warnings)},
            findings=[],
            meta={"paper_id": ir.get("paper_id", ""), "validation_warnings": warnings},
        )

    if isinstance(slice_packet, dict) and slice_packet.get("sections_found"):
        sections_found = list(slice_packet["sections_found"])
    else:
        sections_found = []
        for b in ir["blocks"]:
            sec = b.get("section")
            if sec and sec != "unknown" and sec not in sections_found:
                sections_found.append(sec)

    findings: List[Finding] = []
    seen_keys: Set[Tuple[str, Tuple[str, ...]]] = set()
    noisy_sids: Set[str] = {sid for sid, item in sent_map.items() if item.get("extraction_noisy")}
    interleave_suspected = bool(isinstance(slice_packet, dict) and slice_packet.get("column_interleave_suspected"))
    noisy_blocks: Set[str] = {
        b["block_id"] for b in ir["blocks"] if any(s in noisy_sids for s in b["sent_ids"])
    }
    noisy_exempted_cnt = 0

    def _add_finding(finding: Finding) -> None:
        dedup_key = (finding.rule_id, tuple(sorted(finding.sent_ids)))
        if dedup_key in seen_keys:
            return
        seen_keys.add(dedup_key)
        findings.append(finding)

    # 1. CFG 逻辑块跳转断层 Pass（NON_SEQUITUR / SCOPE_SHIFT）
    transitions = ir["transitions"]
    smooth_cnt = sum(1 for t in transitions if t["status"] == "smooth")
    for tr in transitions:
        status = tr["status"]
        bridge = tr["missing_bridge"]
        if status not in ("logic_leap", "scope_shift") or not bridge:
            continue
        from_s = tr["from_sent"]
        to_s = tr["to_sent"]
        if from_s in noisy_sids or to_s in noisy_sids:
            noisy_exempted_cnt += 1
            continue
        if interleave_suspected and (tr["src_block"] in noisy_blocks or tr["dst_block"] in noisy_blocks):
            noisy_exempted_cnt += 1
            continue
        sec_from = section_of(from_s, tr["src_block"])
        sec_to = section_of(to_s, tr["dst_block"])
        same_narrative_flow = (
            sec_from == sec_to
            or {sec_from, sec_to} <= {"introduction", "related_work"}
        )
        if not same_narrative_flow:
            continue

        rule_id = "NON_SEQUITUR" if status == "logic_leap" else "SCOPE_SHIFT"
        _add_finding(
            Finding(
                rule_id=rule_id,
                severity=_DEFECT_SEVERITY[rule_id],
                section=sec_to if sec_to != "unknown" else sec_from,
                sent_ids=[from_s, to_s],
                message=f"逻辑块跳转断裂 ({tr['src_block']}->{tr['dst_block']}, {from_s}->{to_s})：{bridge}",
                evidence=text_of(to_s)[:200] or text_of(from_s)[:200],
                suggestion=_DEFECT_SUGGESTIONS[rule_id],
            )
        )

    # 2. 句内/块内纯语义缺陷 Pass（6 类标准化语义缺陷，过滤排版噪声并按 rule_id + sorted(sent_ids) 去重）
    for df in ir["semantic_defects"]:
        dtype = df["defect_type"]
        sids = df["sent_ids"]
        if sids and all(s in noisy_sids for s in sids):
            noisy_exempted_cnt += 1
            continue
        if dtype in ("NON_SEQUITUR", "SCOPE_SHIFT") and any(s in noisy_sids for s in sids):
            noisy_exempted_cnt += 1
            continue
        # 中间夹带 extraction_noisy 桥梁句（如 S25, S26 -> S28 中间 S27 为噪声句），自动豁免防误杀
        if dtype in ("NON_SEQUITUR", "SCOPE_SHIFT") and len(sids) >= 2:
            nums = [n for n in (_extract_sent_num(s) for s in sids) if n is not None]
            if len(nums) >= 2:
                lo, hi = min(nums), max(nums)
                if any(f"S{k}" in noisy_sids for k in range(lo + 1, hi)):
                    noisy_exempted_cnt += 1
                    continue
        bid = df.get("block_id") or ""
        sec = section_of(sids[0], bid)
        sev = _DEFECT_SEVERITY[dtype]
        evidence = df.get("evidence_span") or text_of(sids[0])[:200]
        _add_finding(
            Finding(
                rule_id=dtype,
                severity=sev,
                section=sec,
                sent_ids=sids,
                message=df["reason"],
                evidence=evidence,
                suggestion=_DEFECT_SUGGESTIONS.get(dtype, ""),
            )
        )

    # 3. 客观信息增量与并列接地 Pass（由命题结构字段驱动，消除 LLM 老好人盲区）
    for blk in ir["blocks"]:
        bid = blk["block_id"]
        for prop in blk["propositions"]:
            sid = prop["sent_id"]
            if sid in noisy_sids:
                continue
            sec = section_of(sid, bid)
            ig = prop.get("info_gain") or "new_scope"
            claim = prop.get("claim") or text_of(sid)[:160]
            deps = ", ".join(prop.get("depends_on") or []) or "前文"

            if sec != "abstract" and ig == "restate":
                _add_finding(
                    Finding(
                        rule_id="TAUTOLOGY",
                        severity=_DEFECT_SEVERITY["TAUTOLOGY"],
                        section=sec,
                        sent_ids=[sid],
                        message=f"句 {sid} 仅对 {deps} 进行同义复述，未新增机制、证据或范围限定（info_gain=restate）。",
                        evidence=claim,
                        suggestion=_DEFECT_SUGGESTIONS["TAUTOLOGY"],
                    )
                )
            elif sec != "abstract" and ig == "slogan_only":
                _add_finding(
                    Finding(
                        rule_id="UNEXPLAINED_ASSERTION",
                        severity=_DEFECT_SEVERITY["UNEXPLAINED_ASSERTION"],
                        section=sec,
                        sent_ids=[sid],
                        message=f"句 {sid} 为纯口号式抽象断言，缺少具体机制或条件支撑（info_gain=slogan_only）。",
                        evidence=claim,
                        suggestion=_DEFECT_SUGGESTIONS["UNEXPLAINED_ASSERTION"],
                    )
                )

            p_items = prop.get("parallel_items") or []
            if len(p_items) >= 3 and prop.get("parallel_grounded") is False:
                _add_finding(
                    Finding(
                        rule_id="BOGUS_PARALLELISM",
                        severity=_DEFECT_SEVERITY["BOGUS_PARALLELISM"],
                        section=sec,
                        sent_ids=[sid],
                        message=(
                            f"句 {sid} 并列塞入 {len(p_items)} 个未逐项落地或维度混杂的条目："
                            f"{' / '.join(p_items[:5])}。"
                        ),
                        evidence=text_of(sid)[:200] or claim,
                        suggestion=_DEFECT_SUGGESTIONS["BOGUS_PARALLELISM"],
                    )
                )

    high_count = sum(1 for f in findings if f.severity == "HIGH")
    medium_count = sum(1 for f in findings if f.severity == "MEDIUM")
    low_count = sum(1 for f in findings if f.severity == "LOW")
    weighted_defect_score = high_count * 3 + medium_count * 2 + low_count
    defect_density_per_100_sents = round(weighted_defect_score / max(1, total_sents) * 100.0, 2)

    if high_count >= 3 or defect_density_per_100_sents >= 20.0:
        status = "ALERT"
    elif high_count >= 1 or defect_density_per_100_sents >= 8.0:
        status = "WARN"
    else:
        status = "OK"

    prop_count = sum(len(b["propositions"]) for b in ir["blocks"])
    trans_count = len(transitions)
    smooth_ratio = round(smooth_cnt / trans_count, 4) if trans_count > 0 else 1.0

    counts_by_rule = {k: 0 for k in _DEFECT_SEVERITY}
    for f in findings:
        if f.rule_id in counts_by_rule:
            counts_by_rule[f.rule_id] += 1

    metrics = {
        "total_sents": total_sents,
        "sections_found": sections_found,
        "block_count": len(ir["blocks"]),
        "proposition_count": prop_count,
        "transition_count": trans_count,
        "smooth_transition_ratio": smooth_ratio,
        "weighted_defect_score": weighted_defect_score,
        "defect_density_per_100_sents": defect_density_per_100_sents,
        "high_count": high_count,
        "medium_count": medium_count,
        "low_count": low_count,
        "non_sequitur_cnt": counts_by_rule["NON_SEQUITUR"],
        "scope_shift_cnt": counts_by_rule["SCOPE_SHIFT"],
        "tautology_cnt": counts_by_rule["TAUTOLOGY"],
        "bogus_parallelism_cnt": counts_by_rule["BOGUS_PARALLELISM"],
        "unintroduced_concept_cnt": counts_by_rule["UNINTRODUCED_CONCEPT"],
        "unexplained_assertion_cnt": counts_by_rule["UNEXPLAINED_ASSERTION"],
        "synonym_cycling_cnt": counts_by_rule["SYNONYM_CYCLING"],
        "fragmented_header_cnt": counts_by_rule["FRAGMENTED_HEADER"],
        "noisy_sentence_cnt": len(noisy_sids),
        "noisy_exempted_cnt": noisy_exempted_cnt,
        "column_interleave_suspected": interleave_suspected,
        "validation_warnings_cnt": len(warnings),
    }
    interleave_note = (
        "（注：检测到输入文本疑似存在预提取双栏混排，建议改用原生 PDF 或 --pdf-backend mineru）"
        if interleave_suspected
        else ""
    )
    low_part = f", LOW={low_count}" if low_count > 0 else ""
    summary = (
        f"语义逻辑审计 {status}：共检 {total_sents} 句 / {len(ir['blocks'])} 个逻辑块，"
        f"发现 {len(findings)} 项语义缺陷（HIGH={high_count}, MEDIUM={medium_count}{low_part}），"
        f"加权缺陷密度 {defect_density_per_100_sents}/100句。{interleave_note}"
    )
    return ModuleResult(
        module="logic_ast",
        version=LINTER_VERSION,
        status=status,
        summary=summary,
        metrics=metrics,
        findings=findings,
        meta={
            "paper_id": ir.get("paper_id", ""),
            "column_interleave_suspected": interleave_suspected,
            "validation_warnings": warnings,
        },
    )


@register_module
class LogicASTModule(BaseModule):
    """基于 LLVM 语义逻辑块 IR (`logic-ir-v0.2`) 的可插拔静态审计模块."""

    name = "logic_ast"
    version = LINTER_VERSION
    kind = "agentic"

    def run(self, ctx: DocumentContext, **kwargs: Any) -> ModuleResult:
        ir_data = kwargs.get("ir_data")
        slice_packet = kwargs.get("slice_packet")
        if ir_data is None:
            return ModuleResult(
                module=self.name,
                version=self.version,
                status="SKIPPED",
                summary="未提供 Logic IR：请先通过 slicer 切片并由只读解析子代理（agents/logic-parser.md）编译生成 v0.2 IR。",
                metrics={},
                findings=[],
                meta={"paper_id": ctx.paper_id, "requires": "agents/logic-parser.md"},
            )
        return lint_logic_ir(ir_data, slice_packet=slice_packet)
