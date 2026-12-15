#!/usr/bin/env python3
"""logic_ast 模块独立 CLI：支持 `slice` 与 `lint` 两个子命令."""

import argparse
import json
import pathlib
import sys
from typing import Optional

_MODULES_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _MODULES_DIR not in sys.path:
    sys.path.insert(0, _MODULES_DIR)

from base import DocumentContext, ModuleResult  # noqa: E402
from logic_ast.linter import lint_logic_ir  # noqa: E402
from logic_ast.schema import export_ir_skeleton, merge_verifier_patch  # noqa: E402
from logic_ast.slicer import slice_paper_for_logic  # noqa: E402


def format_markdown_report(res: ModuleResult) -> str:
    m = res.metrics
    smooth_pct = f"{m.get('smooth_transition_ratio', 1.0):.0%}"
    lines = [
        f"## Logic AST 语义逻辑审计 ({res.status})",
        "",
        f"- **摘要**：{res.summary}",
        f"- **覆盖范围**：{', '.join(m.get('sections_found') or []) or 'N/A'}（共 {m.get('total_sents', 0)} 句）",
        (
            f"- **LLVM 逻辑块概览**：共 `{m.get('block_count', 0)}` 个 BasicBlock / "
            f"`{m.get('proposition_count', 0)}` 条命题 / "
            f"`{m.get('transition_count', 0)}` 次块间跳转（顺畅率 `{smooth_pct}`）"
        ),
        (
            f"- **加权缺陷密度**：`{m.get('defect_density_per_100_sents', 0.0)}` / 100 句"
            f"（HIGH={m.get('high_count', 0)}, MEDIUM={m.get('medium_count', 0)}, LOW={m.get('low_count', 0)}）"
        ),
        "",
    ]
    if not res.findings:
        lines.append("> 未检出结构化逻辑缺陷或指代悬空告警。")
        return "\n".join(lines)

    lines.extend([
        "| 严重度 | 规则 | 章节 | 句号 | 诊断说明 |",
        "|---|---|---|---|---|",
    ])
    for f in res.findings:
        sids = ", ".join(f.sent_ids) if f.sent_ids else "-"
        msg = f.message.replace("|", "\\|")
        lines.append(f"| `{f.severity}` | `{f.rule_id}` | `{f.section}` | `{sids}` | {msg} |")
    lines.append("")
    return "\n".join(lines)


def _cmd_slice(args: argparse.Namespace) -> int:
    ctx = DocumentContext.from_path(
        args.input,
        paper_id=args.paper_id or "",
        pdf_backend=args.pdf_backend,
        mineru_cache_dir=args.mineru_cache_dir,
    )
    packet = slice_paper_for_logic(
        ctx.cleaned_text,
        paper_id=ctx.paper_id,
        max_abs=args.max_abs,
        max_intro=args.max_intro,
        max_rw=args.max_rw,
        max_total=args.max_total,
    )
    packet["extractor"] = ctx.meta.get("extractor", "unknown")
    payload = json.dumps(packet, ensure_ascii=False, indent=2)
    if args.out:
        out_p = pathlib.Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


def _cmd_skeleton(args: argparse.Namespace) -> int:
    ir_data = json.loads(pathlib.Path(args.logic_ir).read_text(encoding="utf-8"))
    slice_packet: Optional[dict] = None
    if args.slice:
        slice_packet = json.loads(pathlib.Path(args.slice).read_text(encoding="utf-8"))
    skel = export_ir_skeleton(ir_data, slice_packet=slice_packet)
    payload = json.dumps(skel, ensure_ascii=False, indent=2)
    if args.out:
        out_p = pathlib.Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


def _cmd_lint(args: argparse.Namespace) -> int:
    ir_data = json.loads(pathlib.Path(args.logic_ir).read_text(encoding="utf-8"))
    slice_packet: Optional[dict] = None
    if args.slice:
        slice_packet = json.loads(pathlib.Path(args.slice).read_text(encoding="utf-8"))
    if args.patch:
        patch_data = json.loads(pathlib.Path(args.patch).read_text(encoding="utf-8"))
        ir_data = merge_verifier_patch(ir_data, patch_data, slice_packet=slice_packet)
    res = lint_logic_ir(ir_data, slice_packet=slice_packet)
    if args.md and not args.json:
        print(format_markdown_report(res))
    else:
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="scislop-scan logic_ast 切片与静态逻辑审计 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_slice = sub.add_parser("slice", help="抽取 Abstract/Introduction/Related Work 并编号 S1..Sn")
    p_slice.add_argument("input", help="输入 PDF / TXT / MD 文件路径")
    p_slice.add_argument("--out", default="", help="输出 JSON 路径（不传则打印到 stdout）")
    p_slice.add_argument("--paper-id", default="", help="匿名或自定义论文 ID")
    p_slice.add_argument("--max-abs", type=int, default=20)
    p_slice.add_argument("--max-intro", type=int, default=55)
    p_slice.add_argument("--max-rw", type=int, default=55)
    p_slice.add_argument("--max-total", type=int, default=120)
    p_slice.add_argument("--pdf-backend", choices=["local", "auto", "mineru"], default="local")
    p_slice.add_argument("--mineru-cache-dir", default=None)

    p_skel = sub.add_parser("skeleton", help="将 Logic IR 剥离修饰，导出供独立对抗 Verifier 审查的纯命题骨架")
    p_skel.add_argument("logic_ir", help="Logic IR JSON 路径")
    p_skel.add_argument("--slice", default="", help="对应切片 JSON 路径（用于注入 extraction_noisy 标记）")
    p_skel.add_argument("--out", default="", help="输出骨架 JSON 路径（不传则打印到 stdout）")

    p_lint = sub.add_parser("lint", help="对编译得到的 Logic IR JSON 执行确定性静态检查")
    p_lint.add_argument("logic_ir", help="Logic IR JSON 路径")
    p_lint.add_argument("--slice", default="", help="对应切片 JSON 路径（用于防幻觉校对与连接词校验）")
    p_lint.add_argument("--patch", default="", help="可选：独立 Verifier 产出的审查补丁 JSON 路径")
    p_lint.add_argument("--json", action="store_true", help="输出结构化 JSON（默认）")
    p_lint.add_argument("--md", action="store_true", help="输出可读 Markdown 报告")
    return parser


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "slice":
        return _cmd_slice(args)
    if args.command == "skeleton":
        return _cmd_skeleton(args)
    if args.command == "lint":
        return _cmd_lint(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
