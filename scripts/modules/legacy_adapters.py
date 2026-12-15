#!/usr/bin/env python3
"""现有确定性审计引擎（ndld / slop-probe / citation-audit）的模块化薄适配器."""

import importlib.util
import pathlib
import sys
from typing import Any, Dict, List

_MODULES_DIR = pathlib.Path(__file__).resolve().parent
_SCRIPTS_DIR = _MODULES_DIR.parent
if str(_MODULES_DIR) not in sys.path:
    sys.path.insert(0, str(_MODULES_DIR))

from base import BaseModule, DocumentContext, Finding, ModuleResult, register_module  # noqa: E402

_SCRIPT_CACHE: Dict[str, Any] = {}


def _load_legacy_script(cache_key: str, filename: str) -> Any:
    if cache_key not in _SCRIPT_CACHE:
        path = _SCRIPTS_DIR / filename
        spec = importlib.util.spec_from_file_location(f"_scislop_legacy_{cache_key}", str(path))
        if spec is None or spec.loader is None:
            raise ImportError(f"无法加载脚本模块: {path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SCRIPT_CACHE[cache_key] = mod
    return _SCRIPT_CACHE[cache_key]


@register_module
class NDLDModule(BaseModule):
    """NDLD v0.6 叙事逻辑分布检测薄适配器."""

    name = "ndld"
    version = "0.6.0"
    kind = "deterministic"

    def run(self, ctx: DocumentContext, **kwargs: Any) -> ModuleResult:
        ndld = _load_legacy_script("ndld", "ndld.py")
        text = ctx.raw_text or ctx.cleaned_text
        raw_res = ndld.analyze_narrative_discourse(text, model=kwargs.get("model"))
        if raw_res.get("skipped"):
            return ModuleResult(
                module=self.name,
                version=self.version,
                status="SKIPPED",
                summary=f"NDLD 跳过: {raw_res.get('skip_reason', 'unknown')}",
                metrics={"skipped": True, "skip_reason": raw_res.get("skip_reason", "")},
                findings=[],
                meta={"raw": raw_res},
            )

        tier = str(raw_res.get("risk_tier") or "LOW").upper()
        status = "ALERT" if tier == "HIGH" else ("WARN" if tier == "REVIEW" else "OK")
        prob = float(raw_res.get("risk_prob") or 0.0)
        dom = raw_res.get("dominant_regime_label") or raw_res.get("dominant_regime") or ""

        findings: List[Finding] = []
        for drv in (raw_res.get("top_drivers") or [])[:5]:
            val = float(drv.get("value") or 0.0)
            p90 = float(drv.get("human_p90") or 0.0)
            if val <= p90 and float(drv.get("llr") or 0.0) <= 0.15:
                continue
            findings.append(
                Finding(
                    rule_id=f"NDLD_{str(drv.get('feature', 'SIGNAL')).upper()}",
                    severity="HIGH" if tier == "HIGH" else "MEDIUM",
                    section="narrative",
                    sent_ids=[],
                    message=f"{drv.get('label', drv.get('feature'))}: 实测 {val}（人类 P90={p90}）",
                    evidence="",
                    suggestion="参考 NDLD 建议精修对应段落措辞与句间逻辑衔接。",
                )
            )

        return ModuleResult(
            module=self.name,
            version=self.version,
            status=status,
            summary=f"NDLD {tier} (prob={prob:.4f}, 主导体制={dom})",
            metrics={
                "risk_prob": prob,
                "risk_tier": tier,
                "dominant_regime": raw_res.get("dominant_regime", ""),
                "narrative_words": raw_res.get("narrative_words", 0),
                "narrative_sents": raw_res.get("narrative_sents", 0),
            },
            findings=findings,
            meta={"raw": raw_res},
        )


@register_module
class ProbeModule(BaseModule):
    """slop-probe.py（Security Gate + 视觉图件 + GRIM 统计 + 机械套话）薄适配器."""

    name = "probe"
    version = "1.3.0"
    kind = "deterministic"

    def run(self, ctx: DocumentContext, **kwargs: Any) -> ModuleResult:
        if not ctx.source_path or not pathlib.Path(ctx.source_path).is_file():
            return ModuleResult(
                module=self.name,
                version=self.version,
                status="SKIPPED",
                summary="Probe 需要有效的 PDF 文件路径。",
                metrics={},
                findings=[],
            )
        probe = _load_legacy_script("slop_probe", "slop-probe.py")
        raw_res = probe.probe_pdf(ctx.source_path)
        if raw_res.get("parse_error"):
            return ModuleResult(
                module=self.name,
                version=self.version,
                status="ALERT",
                summary=f"PDF 解析异常: {raw_res.get('parse_error')}",
                metrics={"parse_error": raw_res.get("parse_error")},
                findings=[
                    Finding(
                        rule_id="PDF_PARSE_ERROR",
                        severity="HIGH",
                        section="global",
                        message=str(raw_res.get("parse_error")),
                    )
                ],
                meta={"raw": raw_res},
            )

        findings: List[Finding] = []
        pi = raw_res.get("prompt_injection") or {}
        if pi.get("hit_count", 0) > 0 or pi.get("hidden_text_detected"):
            findings.append(
                Finding(
                    rule_id="SECURITY_GATE_ALERT",
                    severity="HIGH",
                    section="security",
                    message=f"前置安全门禁触发：隐藏字符/指令注入信号（hits={pi.get('hit_count', 0)}）",
                )
            )
        stat_inc = raw_res.get("stat_inconsistencies") or []
        if stat_inc:
            findings.append(
                Finding(
                    rule_id="STAT_INCONSISTENCY",
                    severity="HIGH",
                    section="statistics",
                    message=f"检出 {len(stat_inc)} 处统计数值自洽性冲突（GRIM/均值/样本量核查）",
                )
            )
        tp = raw_res.get("tortured_phrases") or []
        if tp:
            findings.append(
                Finding(
                    rule_id="TORTURED_PHRASES",
                    severity="MEDIUM",
                    section="language",
                    message=f"检出 {len(tp)} 处机器同义改写词（Tortured Phrases）",
                )
            )

        has_high = any(f.severity == "HIGH" for f in findings)
        status = "ALERT" if has_high else ("WARN" if findings else "OK")
        tm = raw_res.get("text_metrics") or {}
        return ModuleResult(
            module=self.name,
            version=self.version,
            status=status,
            summary=f"Probe {status}: 词数={tm.get('words', 0)}, 图件位图={raw_res.get('bitmaps', 0)}, 告警={len(findings)}",
            metrics={
                "words": tm.get("words", 0),
                "pages": raw_res.get("pages", 0),
                "bitmaps": raw_res.get("bitmaps", 0),
                "stat_inconsistencies_cnt": len(stat_inc),
                "tortured_phrases_cnt": len(tp),
                "security_hits": pi.get("hit_count", 0),
            },
            findings=findings,
            meta={"raw": raw_res},
        )


@register_module
class CitationModule(BaseModule):
    """citation-audit.py 参考文献真实性核验薄适配器."""

    name = "citation"
    version = "1.3.0"
    kind = "deterministic"

    def run(self, ctx: DocumentContext, **kwargs: Any) -> ModuleResult:
        cite = _load_legacy_script("citation_audit", "citation-audit.py")
        text = ctx.raw_text or ctx.cleaned_text
        if not text:
            return ModuleResult(
                module=self.name,
                version=self.version,
                status="SKIPPED",
                summary="空文本，跳过参考文献核验。",
                metrics={},
                findings=[],
            )
        src = ctx.source_path or f"{ctx.paper_id or 'paper'}.txt"
        is_text_only = not str(src).lower().endswith(".pdf")
        raw_res = cite.audit_text(
            text,
            src,
            max_refs=int(kwargs.get("max_refs", 25)),
            audit_all=bool(kwargs.get("audit_all", False)),
            workers=int(kwargs.get("workers", 2)),
            is_text_only=is_text_only,
        )
        entries = raw_res.get("entries") or raw_res.get("results") or []
        unverified = [e for e in entries if e.get("status") == "UNVERIFIED"]
        retracted = [e for e in entries if e.get("retracted")]
        year_mm = [e for e in entries if e.get("status") == "YEAR_MISMATCH"]

        findings: List[Finding] = []
        if retracted:
            findings.append(
                Finding(
                    rule_id="RETRACTED_CITATION",
                    severity="HIGH",
                    section="references",
                    message=f"检出 {len(retracted)} 条已撤稿参考文献",
                )
            )
        if unverified:
            findings.append(
                Finding(
                    rule_id="UNVERIFIED_CITATIONS",
                    severity="HIGH" if len(unverified) >= 2 else "MEDIUM",
                    section="references",
                    message=f"检出 {len(unverified)} 条多库未命中/疑似幻觉文献",
                )
            )
        if year_mm:
            findings.append(
                Finding(
                    rule_id="YEAR_MISMATCH",
                    severity="LOW",
                    section="references",
                    message=f"检出 {len(year_mm)} 条参考文献年份偏差（需排除 arXiv 与刊出年差）",
                )
            )

        has_high = any(f.severity == "HIGH" for f in findings)
        status = "ALERT" if has_high else ("WARN" if findings else "OK")
        return ModuleResult(
            module=self.name,
            version=self.version,
            status=status,
            summary=f"Citation {status}: 已核验 {len(entries)} 条（未命中={len(unverified)}, 撤稿={len(retracted)}）",
            metrics={
                "audited_count": len(entries),
                "unverified_count": len(unverified),
                "retracted_count": len(retracted),
                "year_mismatch_count": len(year_mm),
            },
            findings=findings,
            meta={"raw": raw_res},
        )
