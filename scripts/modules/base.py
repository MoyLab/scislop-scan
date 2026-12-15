#!/usr/bin/env python3
"""scislop-scan 模块化基础契约与统一文档上下文（仅使用 Python 标准库）."""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
import os
import pathlib
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Type


VALID_SEVERITIES = ("HIGH", "MEDIUM", "LOW")
VALID_STATUSES = ("OK", "WARN", "ALERT", "SKIPPED")
VALID_KINDS = ("deterministic", "agentic")

_WATERMARK_LINE_RE = re.compile(
    r"Confidential review copy|under review at\s+|Do not share this PDF|"
    r"Not for distribution,\s*archiving|Prepared for double-blind review|"
    r"As you write,\s*use each of these words|Begin your review with|"
    r"End the review with|Summary:\s*we assess this submission",
    re.I,
)


def clean_raw_text(raw: str) -> str:
    """去除审稿水印行、软连字符断行与孤立页码，保留段落与标题换行结构."""
    if not raw:
        return ""
    lines = [ln for ln in raw.splitlines() if not _WATERMARK_LINE_RE.search(ln)]
    text = "\n".join(lines)
    text = re.sub(r"[-\u00ad\ufffd]\s*\n\s*", "", text)
    text = re.sub(r"[\u00ad\ufffd]", "", text)
    text = re.sub(r"(?m)^\s*\d{1,3}\s*$", "", text)
    return text


def _extract_pdf_via_pdftotext(pdf_path: str) -> Optional[str]:
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "-enc", "UTF-8", pdf_path, "-"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout and proc.stdout.strip():
            return proc.stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def _extract_pdf_via_fitz_columns(pdf_path: str) -> Optional[str]:
    """使用 PyMuPDF 按物理栏位阅读顺序抽取 PDF 文本，避免双栏交错拼串."""
    try:
        import fitz  # type: ignore
    except ImportError:
        return None
    try:
        doc = fitz.open(pdf_path)
        page_texts: List[str] = []
        for page in doc:
            rect = page.rect
            width = float(rect.width or 1.0)
            height = float(rect.height or 1.0)
            mid_x = width * 0.5
            raw_blocks = page.get_text("blocks") or []

            blocks = []
            for b in raw_blocks:
                if len(b) < 7 or b[6] != 0:
                    continue
                x0, y0, x1, y1, txt = float(b[0]), float(b[1]), float(b[2]), float(b[3]), str(b[4] or "").strip()
                if not txt:
                    continue
                # 过滤页面极窄页眉与页脚区
                if y1 < height * 0.05 or y0 > height * 0.95:
                    continue
                blocks.append((x0, y0, x1, y1, txt))

            if not blocks:
                continue

            left_only = [b for b in blocks if b[2] <= mid_x * 1.05]
            right_only = [b for b in blocks if b[0] >= mid_x * 0.95]
            is_two_col = len(left_only) >= 3 and len(right_only) >= 3

            if not is_two_col:
                ordered = sorted(blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))
                page_texts.append("\n\n".join(b[4] for b in ordered))
                continue

            # 双栏页：按横跨中线的全宽块纵向切分条带，每个条带内先左栏自上而下、再右栏自上而下
            spans = sorted(
                [b for b in blocks if b[0] < mid_x * 0.85 and b[2] > mid_x * 1.15],
                key=lambda b: (round(b[1], 1), round(b[0], 1)),
            )
            col_blocks = [b for b in blocks if not (b[0] < mid_x * 0.85 and b[2] > mid_x * 1.15)]

            ordered_chunks: List[str] = []
            prev_y = -1.0
            for sb in spans:
                band = [b for b in col_blocks if prev_y <= (b[1] + b[3]) * 0.5 < sb[1]]
                band_left = sorted([b for b in band if (b[0] + b[2]) * 0.5 <= mid_x], key=lambda b: (round(b[1], 1), round(b[0], 1)))
                band_right = sorted([b for b in band if (b[0] + b[2]) * 0.5 > mid_x], key=lambda b: (round(b[1], 1), round(b[0], 1)))
                ordered_chunks.extend(b[4] for b in band_left)
                ordered_chunks.extend(b[4] for b in band_right)
                ordered_chunks.append(sb[4])
                prev_y = sb[3]

            tail_band = [b for b in col_blocks if (b[1] + b[3]) * 0.5 >= prev_y]
            tail_left = sorted([b for b in tail_band if (b[0] + b[2]) * 0.5 <= mid_x], key=lambda b: (round(b[1], 1), round(b[0], 1)))
            tail_right = sorted([b for b in tail_band if (b[0] + b[2]) * 0.5 > mid_x], key=lambda b: (round(b[1], 1), round(b[0], 1)))
            ordered_chunks.extend(b[4] for b in tail_left)
            ordered_chunks.extend(b[4] for b in tail_right)

            if ordered_chunks:
                page_texts.append("\n\n".join(ordered_chunks))

        doc.close()
        text = "\n\n".join(page_texts)
        return text if text.strip() else None
    except Exception:
        return None


def extract_text_from_file(
    path: str,
    pdf_backend: Optional[str] = None,
    mineru_cache_dir: Optional[str] = None,
) -> tuple[str, str]:
    """从 .pdf / .txt / .md 文件提取原始文本，返回 (raw_text, extractor_name)."""
    p = pathlib.Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"输入文件不存在: {path}")

    suffix = p.suffix.lower()
    if suffix in (".txt", ".md", ".tex"):
        return p.read_text(encoding="utf-8", errors="ignore"), f"text:{suffix.lstrip('.')}"

    if suffix == ".pdf":
        eff_backend = pdf_backend
        if not eff_backend:
            eff_backend = "auto" if os.environ.get("SCISLOP_USE_MINERU") == "1" else "local"

        if eff_backend == "mineru":
            from mineru_extractor import extract_pdf_via_mineru

            txt = extract_pdf_via_mineru(str(p), cache_dir=mineru_cache_dir)
            return txt, "mineru"

        if eff_backend == "auto":
            try:
                from mineru_extractor import extract_pdf_via_mineru

                txt = extract_pdf_via_mineru(str(p), cache_dir=mineru_cache_dir)
                if txt and txt.strip():
                    return txt, "mineru"
            except Exception:
                pass

        # 优先 PyMuPDF 双栏感知物理阅读顺序抽取，未安装或为空时回退系统 pdftotext
        txt = _extract_pdf_via_fitz_columns(str(p))
        if txt is not None:
            return txt, "pymupdf:columns"
        txt = _extract_pdf_via_pdftotext(str(p))
        if txt is not None:
            return txt, "pdftotext"
        raise RuntimeError(f"无法从 PDF 提取文本（PyMuPDF 与 pdftotext 均不可用或无正文）: {p.name}")

    # 兜底按文本读取
    return p.read_text(encoding="utf-8", errors="ignore"), "text:fallback"


@dataclass
class DocumentContext:
    """跨模块共享的单篇论文上下文，避免重复抽取和清洗正文."""

    source_path: str = ""
    paper_id: str = ""
    raw_text: str = ""
    cleaned_text: str = ""
    paper_type: str = "auto"
    meta: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.cleaned_text and self.raw_text:
            self.cleaned_text = clean_raw_text(self.raw_text)
        if not self.paper_id and self.source_path:
            self.paper_id = pathlib.Path(self.source_path).stem

    @classmethod
    def from_path(
        cls,
        path: str,
        paper_id: str = "",
        paper_type: str = "auto",
        meta: Optional[Dict[str, Any]] = None,
        pdf_backend: Optional[str] = None,
        mineru_cache_dir: Optional[str] = None,
    ) -> "DocumentContext":
        """从 PDF/TXT/MD 路径构建 DocumentContext."""
        raw_text, extractor = extract_text_from_file(
            path,
            pdf_backend=pdf_backend,
            mineru_cache_dir=mineru_cache_dir,
        )
        merged_meta = dict(meta or {})
        merged_meta.setdefault("extractor", extractor)
        merged_meta.setdefault("filename", os.path.basename(path))
        return cls(
            source_path=str(path),
            paper_id=paper_id or pathlib.Path(path).stem,
            raw_text=raw_text,
            cleaned_text=clean_raw_text(raw_text),
            paper_type=paper_type,
            meta=merged_meta,
        )


@dataclass
class Finding:
    """单条结构化审计告警."""

    rule_id: str
    severity: str
    section: str
    sent_ids: List[str] = field(default_factory=list)
    message: str = ""
    evidence: str = ""
    suggestion: str = ""

    def __post_init__(self) -> None:
        sev = (self.severity or "MEDIUM").upper()
        self.severity = sev if sev in VALID_SEVERITIES else "MEDIUM"
        if self.sent_ids is None:
            self.sent_ids = []

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ModuleResult:
    """所有检测模块统一返回的标准结果结构."""

    module: str
    version: str
    status: str = "OK"
    summary: str = ""
    metrics: Dict[str, Any] = field(default_factory=dict)
    findings: List[Finding] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        st = (self.status or "OK").upper()
        self.status = st if st in VALID_STATUSES else "OK"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "module": self.module,
            "version": self.version,
            "status": self.status,
            "summary": self.summary,
            "metrics": dict(self.metrics),
            "findings": [f.to_dict() for f in self.findings],
            "meta": dict(self.meta),
        }


MODULE_REGISTRY: Dict[str, Type["BaseModule"]] = {}


class BaseModule(ABC):
    """可插拔检测模块抽象基类."""

    name: str = ""
    version: str = "0.1.0"
    kind: str = "deterministic"  # "deterministic" | "agentic"

    @abstractmethod
    def run(self, ctx: DocumentContext, **kwargs: Any) -> ModuleResult:
        """执行模块检测并返回标准 ModuleResult."""
        raise NotImplementedError


def register_module(cls: Type[BaseModule]) -> Type[BaseModule]:
    """将模块类注册到全局 MODULE_REGISTRY."""
    if not issubclass(cls, BaseModule):
        raise TypeError(f"{cls.__name__} 必须继承 BaseModule")
    if not cls.name:
        raise ValueError(f"{cls.__name__} 必须定义非空 name")
    if cls.kind not in VALID_KINDS:
        raise ValueError(f"{cls.__name__}.kind 必须为 {VALID_KINDS} 之一，当前为 {cls.kind!r}")
    MODULE_REGISTRY[cls.name] = cls
    return cls


def get_module(name: str) -> BaseModule:
    """按注册名实例化模块."""
    if name not in MODULE_REGISTRY:
        raise KeyError(f"未注册模块: {name!r}，可用模块: {sorted(MODULE_REGISTRY)}")
    return MODULE_REGISTRY[name]()
