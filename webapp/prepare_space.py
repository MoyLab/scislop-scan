#!/usr/bin/env python3
"""把 webapp/ 与仓库引擎组装成可直接上传的 Hugging Face Space（Gradio SDK）目录.

用法:
    python webapp/prepare_space.py --out dist/scislop-scan-space

生成内容:
    app.py  core.py  requirements.txt  README.md
    scislop-scan/{scripts/, LICENSE, UPSTREAM_COMMIT}
"""
import argparse
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

FRONTMATTER = """---
title: SciSlop Scan
emoji: 🔎
colorFrom: blue
colorTo: gray
sdk: gradio
sdk_version: 5.50.0
app_file: app.py
python_version: "3.12"
app_port: 7860
pinned: false
license: other
short_description: AI slop & integrity PDF auditor with MCP
---

"""


def _git_commit() -> str:
    try:
        proc = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=10)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def main() -> int:
    ap = argparse.ArgumentParser(description="Assemble a Hugging Face Space directory for scislop-scan webapp")
    ap.add_argument("--out", default="dist/scislop-scan-space", help="output directory (recreated if exists)")
    args = ap.parse_args()
    out = Path(args.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    (out / "scislop-scan").mkdir(parents=True)

    for name in ("app.py", "core.py"):
        shutil.copy2(HERE / name, out / name)
    shutil.copy2(HERE / "requirements-space.txt", out / "requirements.txt")

    shutil.copytree(REPO / "scripts", out / "scislop-scan" / "scripts",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(REPO / "LICENSE", out / "scislop-scan" / "LICENSE")
    (out / "scislop-scan" / "UPSTREAM_COMMIT").write_text(_git_commit() + "\n", encoding="utf-8")

    readme = (HERE / "README.md").read_text(encoding="utf-8")
    (out / "README.md").write_text(FRONTMATTER + readme, encoding="utf-8")
    print(f"Space directory ready: {out}")
    print("Upload it to a Gradio SDK Space (hardware zero-a10g on a free personal account).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
