"""仓库工程防呆与一致性质检单元测试（纯标准库）.

覆盖：
1. install.sh --with-agent 在隔离 HOME 下正确软链全部 agents/*.md 与 3 处 skill 目录；
2. 全仓 Markdown 相对路径链接与 GFM 标题锚点零断链；
3. 全仓源码/脚本/文档无硬编码密钥前缀或个人本机目录路径泄露；
4. scripts/modules/ 下所有深度模块子包均注册于 MODULE_REGISTRY 且附带 cli.py。
"""

import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.parse


REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
SCRIPTS_MODULES = SCRIPTS_DIR / "modules"
for _p in (SCRIPTS_DIR, SCRIPTS_MODULES):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def _gfm_slug(heading: str) -> str:
    s = heading.strip().lower()
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"[^\w\s-]", "", s)
    return s.replace(" ", "-")


def _extract_markdown_anchors(path: pathlib.Path) -> set:
    anchors = set()
    counts = {}
    in_code = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = re.match(r"^#{1,6}\s+(.+?)\s*#*$", line)
        if m:
            slug = _gfm_slug(m.group(1))
            if slug in counts:
                counts[slug] += 1
                anchors.add(f"{slug}-{counts[slug]}")
            else:
                counts[slug] = 0
                anchors.add(slug)
        for am in re.finditer(r'<a\s+[^>]*(?:id|name)=["\']([^"\']+)["\']', line):
            anchors.add(am.group(1))
    return anchors


class RepoHygieneTests(unittest.TestCase):
    def test_install_sh_symlinks_all_agents_in_temp_home(self):
        agent_files = sorted((REPO_ROOT / "agents").glob("*.md"))
        self.assertGreaterEqual(len(agent_files), 5)

        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ, HOME=td)
            proc = subprocess.run(
                ["bash", str(REPO_ROOT / "install.sh"), "--with-agent"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

            home_p = pathlib.Path(td)
            for skill_rel in (
                ".agents/skills/scislop-scan",
                ".claude/skills/scislop-scan",
                ".config/opencode/skills/scislop-scan",
            ):
                link_p = home_p / skill_rel
                self.assertTrue(link_p.is_symlink(), f"Missing skill symlink: {skill_rel}")
                self.assertEqual(link_p.resolve(), REPO_ROOT.resolve())

            for ag in agent_files:
                ag_link = home_p / ".claude" / "agents" / ag.name
                self.assertTrue(ag_link.is_symlink(), f"Missing agent symlink: {ag.name}")
                self.assertEqual(ag_link.resolve(), ag.resolve())

    def test_all_markdown_local_links_and_anchors_valid(self):
        md_files = sorted(
            p for p in REPO_ROOT.rglob("*.md")
            if ".git" not in p.parts and "__pycache__" not in p.parts
        )
        self.assertGreaterEqual(len(md_files), 10)
        anchor_map = {p.resolve(): _extract_markdown_anchors(p) for p in md_files}
        broken = []

        for p in md_files:
            text_clean = re.sub(r"```.*?```", "", p.read_text(encoding="utf-8"), flags=re.DOTALL)
            for m in re.finditer(r"(?<!!)\[[^\]]*\]\(([^)]+)\)", text_clean):
                href = m.group(1).strip().split()[0]
                if href.startswith(("http://", "https://", "mailto:", "tel:")):
                    continue
                path_part, _, frag = href.partition("#")
                target = p.resolve() if not path_part else (p.parent / urllib.parse.unquote(path_part)).resolve()
                if not target.exists():
                    broken.append((str(p.relative_to(REPO_ROOT)), href, "missing_target"))
                    continue
                if frag and target.suffix.lower() == ".md":
                    frag_dec = urllib.parse.unquote(frag)
                    if frag_dec not in anchor_map.get(target, set()):
                        broken.append((str(p.relative_to(REPO_ROOT)), href, f"missing_anchor:{frag_dec}"))

        self.assertEqual(broken, [], f"Broken markdown links/anchors detected: {broken}")

    def test_no_hardcoded_secrets_or_personal_paths(self):
        secret_re = re.compile(r"(?:sk-(?:pg|ant)-[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{20,})")
        user_path_re = re.compile(r"/Users/([A-Za-z0-9._-]+)/")
        allowed_placeholders = {"you", "yourname", "username", "alice", "bob", "runner"}
        scan_exts = {".py", ".md", ".sh", ".json", ".yml", ".yaml", ".csv"}
        self_path = pathlib.Path(__file__).resolve()

        violations = []
        for p in sorted(REPO_ROOT.rglob("*")):
            if not p.is_file() or p.resolve() == self_path:
                continue
            if ".git" in p.parts or "__pycache__" in p.parts:
                continue
            if p.suffix.lower() not in scan_exts:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            rel = str(p.relative_to(REPO_ROOT))
            if secret_re.search(text):
                violations.append(f"{rel}: matched API/token prefix")
            for um in user_path_re.finditer(text):
                if um.group(1).lower() not in allowed_placeholders:
                    violations.append(f"{rel}: matched local path /Users/{um.group(1)}/")
                    break

        self.assertEqual(violations, [], f"Sensitive or local-path leak found: {violations}")

    def test_all_module_packages_registered_with_cli(self):
        import modules  # noqa: F401
        from base import MODULE_REGISTRY

        pkg_dirs = sorted(
            d for d in SCRIPTS_MODULES.iterdir()
            if d.is_dir() and d.name != "__pycache__" and (d / "__init__.py").is_file()
        )
        self.assertGreaterEqual(len(pkg_dirs), 3)
        for d in pkg_dirs:
            self.assertIn(d.name, MODULE_REGISTRY, f"Module package {d.name} not registered in MODULE_REGISTRY")
            self.assertTrue((d / "cli.py").is_file(), f"Module package {d.name} missing cli.py")


if __name__ == "__main__":
    unittest.main()
