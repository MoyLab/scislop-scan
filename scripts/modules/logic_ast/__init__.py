"""logic_ast 模块：LLVM 风格语义逻辑块 IR 编译切片与确定性语义静态审计."""

from .linter import LINTER_VERSION, LogicASTModule, lint_logic_ir
from .schema import (
    LOGIC_IR_VERSION,
    VALID_DEFECT_TYPES,
    VALID_INFO_GAINS,
    VALID_PROP_ROLES,
    VALID_TRANSITION_STATUS,
    export_ir_skeleton,
    merge_verifier_patch,
    validate_logic_ir,
)
from .slicer import SLICE_SCHEMA_VERSION, slice_paper_for_logic

__all__ = [
    "LINTER_VERSION",
    "LOGIC_IR_VERSION",
    "LogicASTModule",
    "SLICE_SCHEMA_VERSION",
    "VALID_DEFECT_TYPES",
    "VALID_INFO_GAINS",
    "VALID_PROP_ROLES",
    "VALID_TRANSITION_STATUS",
    "export_ir_skeleton",
    "lint_logic_ir",
    "merge_verifier_patch",
    "slice_paper_for_logic",
    "validate_logic_ir",
]
