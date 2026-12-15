"""method_grounding 模块：核查 Intro 承诺的方法组件与机制是否在 Method 章节真正落地."""

from .extractor import METHOD_SLICE_VERSION, extract_method_slice
from .verifier import (
    COMMON_MATH_SYMBOLS,
    METHOD_VERIFIER_VERSION,
    VALID_GROUNDING_STATUS,
    MethodGroundingModule,
    validate_method_audit,
    verify_method_grounding,
)

__all__ = [
    "COMMON_MATH_SYMBOLS",
    "METHOD_SLICE_VERSION",
    "METHOD_VERIFIER_VERSION",
    "MethodGroundingModule",
    "VALID_GROUNDING_STATUS",
    "extract_method_slice",
    "validate_method_audit",
    "verify_method_grounding",
]
