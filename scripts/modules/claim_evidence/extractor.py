#!/usr/bin/env python3
"""claim_evidence 切片器：抽取 Abstract+Introduction 主张与 Experiments 章节完整数据."""

import pathlib
import sys
from typing import Any, Dict

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from section_partitioner import partition_paper_sections  # noqa: E402

CLAIM_SLICE_VERSION = "claim-slice-v0.1"


def extract_claim_slice(
    raw_text: str,
    paper_id: str = "",
    max_claim_chars: int = 12000,
    max_exp_chars: int = 26000,
) -> Dict[str, Any]:
    """切分论文并打包供实验证据闭环核查的 `claim-slice-v0.1` 结构."""
    part = partition_paper_sections(raw_text or "")
    secs = part["sections"]

    claim_parts = []
    if secs.get("abstract"):
        claim_parts.append("[ABSTRACT]\n" + secs["abstract"])
    if secs.get("introduction"):
        claim_parts.append("[INTRODUCTION]\n" + secs["introduction"])
    claims_full = "\n\n".join(claim_parts).strip()

    exp_full = (secs.get("experiments") or "").strip()

    claims_truncated = len(claims_full) > max_claim_chars
    exp_truncated = len(exp_full) > max_exp_chars

    claims_text = claims_full[:max_claim_chars].rstrip() if claims_truncated else claims_full
    experiments_text = exp_full[:max_exp_chars].rstrip() if exp_truncated else exp_full

    return {
        "schema_version": CLAIM_SLICE_VERSION,
        "paper_id": paper_id,
        "claims_text": claims_text,
        "experiments_text": experiments_text,
        "claims_chars": len(claims_text),
        "experiments_chars": len(experiments_text),
        "claims_truncated": claims_truncated,
        "exp_truncated": exp_truncated,
        "fallback_partition": bool(part.get("fallback_partition")),
    }
