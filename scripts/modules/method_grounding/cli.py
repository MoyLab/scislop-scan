#!/usr/bin/env python3
"""method_grounding 独立 CLI：支持 `extract` 与 `verify` 两个子命令."""

import argparse
import json
import pathlib
import sys
from typing import Optional

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from base import DocumentContext, ModuleResult  # noqa: E402
from method_grounding.extractor import extract_method_slice  # noqa: E402
from method_grounding.verifier import verify_method_grounding  # noqa: E402


def format_markdown_report(res: ModuleResult) -> str:
    m = res.metrics
    lines = [
        f"## Method Grounding 方法承诺落地审计 ({res.status})",
        "",
        f"- **摘要**：{res.summary}",
        f"- **承诺落地率**：`{m.get('grounding_rate', 1.0):.0%}`（{m.get('grounded_cnt', 0)}/{m.get('total_promised', 0)}）",
        "",
    ]
    if not res.findings:
        lines.append("> Intro 承诺的方法组件均在 Method 章节找到对应操作实现。")
        return "\n".join(lines)

    lines.extend(["| 严重度 | 规则 | 诊断说明 |", "|---|---|---|"])
    for f in res.findings:
        msg = f.message.replace("|", "\\|")
        lines.append(f"| `{f.severity}` | `{f.rule_id}` | {msg} |")
    lines.append("")
    return "\n".join(lines)


def _cmd_extract(args: argparse.Namespace) -> int:
    ctx = DocumentContext.from_path(
        args.input,
        paper_id=args.paper_id or "",
        pdf_backend=args.pdf_backend,
        mineru_cache_dir=args.mineru_cache_dir,
    )
    pkt = extract_method_slice(
        ctx.raw_text,
        paper_id=ctx.paper_id,
        max_promise_chars=args.max_promise_chars,
        max_method_chars=args.max_method_chars,
        max_exp_chars=args.max_exp_chars,
    )
    pkt["extractor"] = ctx.meta.get("extractor", "unknown")
    payload = json.dumps(pkt, ensure_ascii=False, indent=2)
    if args.out:
        out_p = pathlib.Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    audit_data = json.loads(pathlib.Path(args.audit_json).read_text(encoding="utf-8"))
    slice_packet: Optional[dict] = None
    if args.slice:
        slice_packet = json.loads(pathlib.Path(args.slice).read_text(encoding="utf-8"))
    res = verify_method_grounding(audit_data, slice_packet=slice_packet)
    if args.md and not args.json:
        print(format_markdown_report(res))
    else:
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="scislop-scan method_grounding 切片与核查 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser("extract", help="提取 Abstract+Intro 承诺与 Method 章节正文")
    p_ext.add_argument("input", help="输入 PDF / TXT / MD 文件路径")
    p_ext.add_argument("--out", default="", help="输出 JSON 路径")
    p_ext.add_argument("--paper-id", default="", help="匿名或自定义论文 ID")
    p_ext.add_argument("--max-promise-chars", type=int, default=12000)
    p_ext.add_argument("--max-method-chars", type=int, default=22000)
    p_ext.add_argument("--max-exp-chars", type=int, default=6000)
    p_ext.add_argument("--pdf-backend", choices=["local", "auto", "mineru"], default="local")
    p_ext.add_argument("--mineru-cache-dir", default=None)

    p_ver = sub.add_parser("verify", help="校验 method_grounding 审计 JSON 并生成结果")
    p_ver.add_argument("audit_json", help="审计 JSON 路径")
    p_ver.add_argument("--slice", default="", help="可选切片 JSON 路径")
    p_ver.add_argument("--json", action="store_true", help="输出 JSON（默认）")
    p_ver.add_argument("--md", action="store_true", help="输出 Markdown 报告")
    return parser


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "extract":
        return _cmd_extract(args)
    if args.command == "verify":
        return _cmd_verify(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
