#!/usr/bin/env python3
"""method_grounding 确定性校验器与 BaseModule 封装."""

import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from base import BaseModule, DocumentContext, Finding, ModuleResult, register_module  # noqa: E402

METHOD_VERIFIER_VERSION = "0.1.0"
VALID_GROUNDING_STATUS = {"grounded", "handwaved", "missing", "contradicted"}

# 常见通用数学变量与希腊字母白名单：避免因传统单字母/希腊字母符号触发误报
COMMON_MATH_SYMBOLS = {
    "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m", "n",
    "p", "q", "r", "s", "t", "u", "v", "w", "x", "y", "z",
    "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N",
    "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z",
    "theta", "phi", "psi", "alpha", "beta", "gamma", "lambda", "sigma",
    "mu", "eps", "epsilon", "delta", "pi", "omega", "eta", "rho", "tau",
    "nu", "xi", "zeta", "kappa", "chi", "iota", "upsilon",
    "θ", "φ", "ψ", "α", "β", "γ", "λ", "σ", "μ", "ε", "δ", "π", "ω", "η", "ρ", "τ",
    "ℝ", "𝔼", "ℙ", "ℕ", "ℤ",
}


def _clean_str(val: Any) -> str:
    return str(val).strip() if val is not None else ""


def _is_common_math_symbol(sym: str) -> bool:
    s = re.sub(r"[\$`\\{}()\[\]\s]", "", sym or "")
    s = re.sub(r"[_^][A-Za-z0-9]+$", "", s)
    return s in COMMON_MATH_SYMBOLS or s.lower() in COMMON_MATH_SYMBOLS


def validate_method_audit(audit_data: Any) -> Tuple[Dict[str, Any], List[str]]:
    """校验并规范化 method-grounding 审计 JSON，过滤非法枚举、无理由项与常见通用数学符号."""
    warnings: List[str] = []
    if not isinstance(audit_data, dict):
        raise ValueError("method_grounding 审计结果顶层必须为 JSON 对象 (dict)")

    norm_components: List[Dict[str, Any]] = []
    raw_comps = audit_data.get("promised_components")
    if isinstance(raw_comps, list):
        for idx, raw in enumerate(raw_comps):
            if not isinstance(raw, dict):
                warnings.append(f"promised_components[{idx}]: 跳过非字典条目")
                continue
            name = _clean_str(raw.get("name"))
            if not name:
                warnings.append(f"promised_components[{idx}]: 缺少组件名称 name，已跳过")
                continue
            status = _clean_str(raw.get("status")).lower()
            if status not in VALID_GROUNDING_STATUS:
                warnings.append(f"promised_components[{name}]: 非法 status={status!r}，已回退为 'grounded'")
                status = "grounded"
            reason = _clean_str(raw.get("reason"))
            if status != "grounded" and not reason:
                warnings.append(f"promised_components[{name}]: 非 grounded 项缺少 reason，已回退为 'grounded'")
                status = "grounded"
            norm_components.append(
                {
                    "name": name,
                    "promise_quote": _clean_str(raw.get("promise_quote")),
                    "status": status,
                    "method_evidence": _clean_str(raw.get("method_evidence")),
                    "reason": reason,
                }
            )

    norm_symbols: List[Dict[str, Any]] = []
    raw_syms = audit_data.get("undefined_symbols")
    if isinstance(raw_syms, list):
        for idx, raw in enumerate(raw_syms):
            if not isinstance(raw, dict):
                warnings.append(f"undefined_symbols[{idx}]: 跳过非字典条目")
                continue
            sym = _clean_str(raw.get("symbol"))
            reason = _clean_str(raw.get("reason"))
            if not sym or not reason:
                warnings.append(f"undefined_symbols[{idx}]: 缺少 symbol 或 reason，已跳过")
                continue
            if _is_common_math_symbol(sym):
                warnings.append(f"undefined_symbols[{sym}]: 命中通用数学符号白名单，已豁免")
                continue
            norm_symbols.append(
                {
                    "symbol": sym,
                    "context_quote": _clean_str(raw.get("context_quote")),
                    "reason": reason,
                }
            )

    normalized = {
        "paper_id": _clean_str(audit_data.get("paper_id")),
        "promised_components": norm_components,
        "undefined_symbols": norm_symbols,
    }
    return normalized, warnings


def verify_method_grounding(
    audit_data: Dict[str, Any],
    slice_packet: Optional[Dict[str, Any]] = None,
) -> ModuleResult:
    """将方法落地审计 JSON 校验并转换为标准化 ModuleResult."""
    norm, warnings = validate_method_audit(audit_data)
    findings: List[Finding] = []

    grounded_cnt = 0
    handwaved_cnt = 0
    missing_cnt = 0
    contradicted_cnt = 0

    for comp in norm["promised_components"]:
        st = comp["status"]
        if st == "grounded":
            grounded_cnt += 1
            continue
        if st == "missing":
            missing_cnt += 1
            rule_id, sev = "PROMISE_MISSING", "HIGH"
            sug = f"在 Method 节补充 `{comp['name']}` 的具体算法步骤、结构与操作定义，或在 Intro 删除未兑现承诺。"
        elif st == "contradicted":
            contradicted_cnt += 1
            rule_id, sev = "PROMISE_CONTRADICTED", "HIGH"
            sug = f"核实并统一 Intro 与 Method 对 `{comp['name']}` 的设计描述，消除前后机制冲突。"
        else:
            handwaved_cnt += 1
            rule_id, sev = "PROMISE_HANDWAVED", "MEDIUM"
            sug = f"将 `{comp['name']}` 的空洞口号描述细化为可执行参数、公式或模块交互。"

        findings.append(
            Finding(
                rule_id=rule_id,
                severity=sev,
                section="method",
                sent_ids=[],
                message=f"[{comp['name']}] {comp['reason']}",
                evidence=comp.get("method_evidence") or comp.get("promise_quote")[:200],
                suggestion=sug,
            )
        )

    for sym in norm["undefined_symbols"]:
        findings.append(
            Finding(
                rule_id="UNDEFINED_METHOD_SYMBOL",
                severity="MEDIUM",
                section="method",
                sent_ids=[],
                message=f"Method 中使用核心符号/组件 `{sym['symbol']}` 未给出定义：{sym['reason']}",
                evidence=sym.get("context_quote")[:200],
                suggestion=f"在首次出现 `{sym['symbol']}` 处补全物理含义、维度或构成方式。",
            )
        )

    high_count = sum(1 for f in findings if f.severity == "HIGH")
    medium_count = sum(1 for f in findings if f.severity == "MEDIUM")
    low_count = sum(1 for f in findings if f.severity == "LOW")
    weighted_defect_score = high_count * 3 + medium_count * 2 + low_count

    total_promised = len(norm["promised_components"])
    grounding_rate = round(grounded_cnt / total_promised, 4) if total_promised > 0 else 1.0

    if high_count >= 2 or weighted_defect_score >= 8:
        status = "ALERT"
    elif high_count >= 1 or weighted_defect_score >= 3:
        status = "WARN"
    else:
        status = "OK"

    metrics = {
        "total_promised": total_promised,
        "grounded_cnt": grounded_cnt,
        "grounding_rate": grounding_rate,
        "handwaved_cnt": handwaved_cnt,
        "missing_cnt": missing_cnt,
        "contradicted_cnt": contradicted_cnt,
        "undefined_symbol_cnt": len(norm["undefined_symbols"]),
        "weighted_defect_score": weighted_defect_score,
        "high_count": high_count,
        "medium_count": medium_count,
        "low_count": low_count,
        "validation_warnings_cnt": len(warnings),
    }
    summary = (
        f"方法落地核查 {status}：承诺组件 {total_promised} 项（已落地 {grounded_cnt}，"
        f"缺失 {missing_cnt}，冲突 {contradicted_cnt}，空洞敷衍 {handwaved_cnt}），"
        f"未定义核心符号 {len(norm['undefined_symbols'])} 项，加权缺陷分 {weighted_defect_score}。"
    )
    return ModuleResult(
        module="method_grounding",
        version=METHOD_VERIFIER_VERSION,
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
class MethodGroundingModule(BaseModule):
    """方法承诺落地审计模块（Intro 承诺 <-> Method 操作实现对齐核查）."""

    name = "method_grounding"
    version = METHOD_VERIFIER_VERSION
    kind = "agentic"

    def run(self, ctx: DocumentContext, **kwargs: Any) -> ModuleResult:
        audit_data = kwargs.get("audit_data")
        slice_packet = kwargs.get("slice_packet")
        if audit_data is None:
            return ModuleResult(
                module=self.name,
                version=self.version,
                status="SKIPPED",
                summary="未提供 method_grounding 审计 JSON：请先通过 extract 切片并由 agents/method-grounding-auditor.md 完成核查。",
                metrics={},
                findings=[],
                meta={"paper_id": ctx.paper_id, "requires": "agents/method-grounding-auditor.md"},
            )
        return verify_method_grounding(audit_data, slice_packet=slice_packet)
