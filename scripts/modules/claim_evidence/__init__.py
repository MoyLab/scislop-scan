"""claim_evidence 模块：核查 Abstract/Intro 核心声称与 Experiments 实验数据是否闭环对齐."""

from .extractor import CLAIM_SLICE_VERSION, extract_claim_slice
from .verifier import (
    CLAIM_VERIFIER_VERSION,
    VALID_CLAIM_STATUS,
    VALID_CLAIM_TYPES,
    ClaimEvidenceModule,
    validate_claim_audit,
    verify_claim_evidence,
)

__all__ = [
    "CLAIM_SLICE_VERSION",
    "CLAIM_VERIFIER_VERSION",
    "ClaimEvidenceModule",
    "VALID_CLAIM_STATUS",
    "VALID_CLAIM_TYPES",
    "extract_claim_slice",
    "validate_claim_audit",
    "verify_claim_evidence",
]
