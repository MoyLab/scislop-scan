#!/usr/bin/env python3
"""claim_evidence 确定性校验器与 BaseModule 封装."""

import pathlib
import sys
from typing import Any, Dict, List, Optional, Tuple

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from base import BaseModule, DocumentContext, Finding, ModuleResult, register_module  # noqa: E402

CLAIM_VERIFIER_VERSION = "0.1.0"
VALID_CLAIM_STATUS = {
    "supported",
    "overclaimed",
    "unsupported",
    "contradicted",
    "table_noisy_skip",
}
VALID_CLAIM_TYPES = {"quantitative", "comparative", "ablation", "theoretical"}


def _clean_str(val: Any) -> str:
    return str(val).strip() if val is not None else ""


def validate_claim_audit(audit_data: Any) -> Tuple[Dict[str, Any], List[str]]:
    """校验并规范化 claim_evidence 审计 JSON，剔除无依据告警并保留噪声豁免项."""
    warnings: List[str] = []
    if not isinstance(audit_data, dict):
        raise ValueError("claim_evidence 审计结果顶层必须为 JSON 对象 (dict)")

    norm_claims: List[Dict[str, Any]] = []
    raw_claims = audit_data.get("claims")
    if isinstance(raw_claims, list):
        for idx, raw in enumerate(raw_claims):
            if not isinstance(raw, dict):
                warnings.append(f"claims[{idx}]: 跳过非字典条目")
                continue
            cid = _clean_str(raw.get("claim_id")) or f"C{idx + 1}"
            ctext = _clean_str(raw.get("claim_text"))
            if not ctext:
                warnings.append(f"claims[{cid}]: 缺少 claim_text，已跳过")
                continue
            ctype = _clean_str(raw.get("claim_type")).lower()
            if ctype not in VALID_CLAIM_TYPES:
                warnings.append(f"claims[{cid}]: 非法 claim_type={ctype!r}，回退为 'comparative'")
                ctype = "comparative"
            status = _clean_str(raw.get("status")).lower()
            if status not in VALID_CLAIM_STATUS:
                warnings.append(f"claims[{cid}]: 非法 status={status!r}，回退为 'table_noisy_skip'")
                status = "table_noisy_skip"
            reason = _clean_str(raw.get("reason"))
            if status in ("contradicted", "overclaimed", "unsupported") and not reason:
                warnings.append(f"claims[{cid}]: 异常状态 {status!r} 缺少 reason，已降级豁免为 'table_noisy_skip'")
                status = "table_noisy_skip"
            norm_claims.append(
                {
                    "claim_id": cid,
                    "claim_text": ctext,
                    "claim_type": ctype,
                    "status": status,
                    "exp_evidence": _clean_str(raw.get("exp_evidence")),
                    "reason": reason,
                }
            )

    normalized = {
        "paper_id": _clean_str(audit_data.get("paper_id")),
        "claims": norm_claims,
    }
    return normalized, warnings


def verify_claim_evidence(
    audit_data: Dict[str, Any],
    slice_packet: Optional[Dict[str, Any]] = None,
) -> ModuleResult:
    """将主张-证据核查 JSON 校验并转换为标准化 ModuleResult."""
    norm, warnings = validate_claim_audit(audit_data)
    findings: List[Finding] = []

    supported_cnt = 0
    overclaimed_cnt = 0
    unsupported_cnt = 0
    contradicted_cnt = 0
    noisy_skipped_cnt = 0

    for cl in norm["claims"]:
        st = cl["status"]
        if st == "table_noisy_skip":
            noisy_skipped_cnt += 1
            continue
        if st == "supported":
            supported_cnt += 1
            continue

        if st == "contradicted":
            contradicted_cnt += 1
            rule_id, sev = "CLAIM_CONTRADICTED", "HIGH"
            sug = f"核对主张 {cl['claim_id']} 与实验正文/表格数据的直接数值矛盾，修正夸大表述或复核实验日志。"
        elif st == "overclaimed":
            overclaimed_cnt += 1
            rule_id, sev = "CLAIM_OVERCLAIMED", "MEDIUM"
            sug = f"将主张 {cl['claim_id']} 收敛至实验实际覆盖的任务、条件与显著优胜范围。"
        else:
            unsupported_cnt += 1
            rule_id, sev = "CLAIM_UNSUPPORTED", "MEDIUM"
            sug = f"在 Experiments 节补充对应 {cl['claim_type']} 验证或消融实验，否则删去该未实证主张。"

        findings.append(
            Finding(
                rule_id=rule_id,
                severity=sev,
                section="experiments",
                sent_ids=[],
                message=f"[{cl['claim_id']} · {cl['claim_type']}] {cl['reason']}",
                evidence=cl.get("exp_evidence") or cl["claim_text"][:200],
                suggestion=sug,
            )
        )

    high_count = sum(1 for f in findings if f.severity == "HIGH")
    medium_count = sum(1 for f in findings if f.severity == "MEDIUM")
    low_count = sum(1 for f in findings if f.severity == "LOW")
    weighted_defect_score = high_count * 3 + medium_count * 2 + low_count

    total_claims = len(norm["claims"])
    evaluable_claims = max(0, total_claims - noisy_skipped_cnt)
    support_rate = round(supported_cnt / evaluable_claims, 4) if evaluable_claims > 0 else 1.0

    if high_count >= 1 or weighted_defect_score >= 6:
        status = "ALERT"
    elif weighted_defect_score >= 2:
        status = "WARN"
    else:
        status = "OK"

    metrics = {
        "total_claims": total_claims,
        "evaluable_claims": evaluable_claims,
        "supported_cnt": supported_cnt,
        "support_rate": support_rate,
        "overclaimed_cnt": overclaimed_cnt,
        "unsupported_cnt": unsupported_cnt,
        "contradicted_cnt": contradicted_cnt,
        "noisy_skipped_cnt": noisy_skipped_cnt,
        "weighted_defect_score": weighted_defect_score,
        "high_count": high_count,
        "medium_count": medium_count,
        "low_count": low_count,
        "validation_warnings_cnt": len(warnings),
    }
    summary = (
        f"主张-证据闭环核查 {status}：可评估主张 {evaluable_claims}/{total_claims} 项"
        f"（支撑 {supported_cnt}，矛盾 {contradicted_cnt}，夸大 {overclaimed_cnt}，"
        f"无支撑 {unsupported_cnt}，排版/缺表豁免 {noisy_skipped_cnt}），加权缺陷分 {weighted_defect_score}。"
    )
    return ModuleResult(
        module="claim_evidence",
        version=CLAIM_VERIFIER_VERSION,
        status=status,
        summary=summary,
        metrics=metrics,
        findings=findings,
        meta={
            "paper_id": norm["paper_id"] or (slice_packet or {}).get("paper_id", ""),
            "validation_warnings": warnings,
        },
    )


@register_module
class ClaimEvidenceModule(BaseModule):
    """主张-实验证据闭环审计模块（Abstract/Intro 声称 <-> Experiments 实证对齐核查）."""

    name = "claim_evidence"
    version = CLAIM_VERIFIER_VERSION
    kind = "agentic"

    def run(self, ctx: DocumentContext, **kwargs: Any) -> ModuleResult:
        audit_data = kwargs.get("audit_data")
        slice_packet = kwargs.get("slice_packet")
        if audit_data is None:
            return ModuleResult(
                module=self.name,
                version=self.version,
                status="SKIPPED",
                summary="未提供 claim_evidence 审计 JSON：请先通过 extract 切片并由 agents/claim-evidence-auditor.md 完成核查。",
                metrics={},
                findings=[],
                meta={"paper_id": ctx.paper_id, "requires": "agents/claim-evidence-auditor.md"},
            )
        return verify_claim_evidence(audit_data, slice_packet=slice_packet)
