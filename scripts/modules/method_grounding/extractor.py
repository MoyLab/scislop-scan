#!/usr/bin/env python3
"""method_grounding 切片器：抽取 Abstract+Introduction 承诺文本与 Method 章节正文."""

import pathlib
import sys
from typing import Any, Dict

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from section_partitioner import partition_paper_sections  # noqa: E402

METHOD_SLICE_VERSION = "method-slice-v0.1"


def extract_method_slice(
    raw_text: str,
    paper_id: str = "",
    max_promise_chars: int = 12000,
    max_method_chars: int = 22000,
) -> Dict[str, Any]:
    """切分论文并打包供方法落地核查的 `method-slice-v0.1` 结构."""
    part = partition_paper_sections(raw_text or "")
    secs = part["sections"]

    promise_parts = []
    if secs.get("abstract"):
        promise_parts.append("[ABSTRACT]\n" + secs["abstract"])
    if secs.get("introduction"):
        promise_parts.append("[INTRODUCTION]\n" + secs["introduction"])
    promises_full = "\n\n".join(promise_parts).strip()

    method_full = (secs.get("method") or "").strip()

    promises_truncated = len(promises_full) > max_promise_chars
    method_truncated = len(method_full) > max_method_chars

    promises_text = promises_full[:max_promise_chars].rstrip() if promises_truncated else promises_full
    method_text = method_full[:max_method_chars].rstrip() if method_truncated else method_full

    return {
        "schema_version": METHOD_SLICE_VERSION,
        "paper_id": paper_id,
        "promises_text": promises_text,
        "method_text": method_text,
        "promises_chars": len(promises_text),
        "method_chars": len(method_text),
        "promises_truncated": promises_truncated,
        "method_truncated": method_truncated,
        "fallback_partition": bool(part.get("fallback_partition")),
    }
