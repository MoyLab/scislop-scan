"""scislop-scan 模块化检测框架基础包."""

from .base import (
    MODULE_REGISTRY,
    BaseModule,
    DocumentContext,
    Finding,
    ModuleResult,
    clean_raw_text,
    extract_text_from_file,
    get_module,
    register_module,
)
from .claim_evidence import ClaimEvidenceModule
from .legacy_adapters import CitationModule, NDLDModule, ProbeModule
from .logic_ast import LogicASTModule
from .math_fingerprint import analyze_math_fingerprint, evaluate_math_signals
from .method_grounding import MethodGroundingModule
from .section_partitioner import partition_paper_sections

__all__ = [
    "BaseModule",
    "CitationModule",
    "ClaimEvidenceModule",
    "DocumentContext",
    "Finding",
    "LogicASTModule",
    "MODULE_REGISTRY",
    "MethodGroundingModule",
    "ModuleResult",
    "NDLDModule",
    "ProbeModule",
    "analyze_math_fingerprint",
    "clean_raw_text",
    "evaluate_math_signals",
    "extract_text_from_file",
    "get_module",
    "partition_paper_sections",
    "register_module",
]
