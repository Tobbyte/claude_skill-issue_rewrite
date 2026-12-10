"""Scaffold the run folder of an issue rewrite inside a project.

Copies rw.py, its tests and fixtures and the prompt templates into
the run folder, writes rewrite.json and prints the next steps. The
project owns the copy: check_format and its tests may change there
when the project uses another issue format.
"""

import argparse
import importlib.util
import datetime
import json
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROMPTS = HERE.parent / "assets" / "prompts"


def find_repo_root(start: Path) -> Path:
    """The nearest folder at or above start that holds .git."""
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    raise SystemExit(f"refused: no git repository at or above {start}")


def repo_slug(text: str) -> str:
    """The --repo value, 'owner/name'."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", text):
        raise argparse.ArgumentTypeError(
            f"the repo is owner/name, got {text!r}")
    return text


def milestone(text: str) -> tuple[str, str]:
    """One --milestone value, 'Key=GitHub title'."""
    key, sep, title = text.partition("=")
    if not sep or not key.strip() or not title.strip():
        raise argparse.ArgumentTypeError(
            f"a milestone is Key=Title, got {text!r}")
    return key.strip(), title.strip()


def make_config(run_dir: Path, root: Path,
                args: argparse.Namespace) -> dict:
    """rewrite.json for the run: rw.py's defaults plus the arguments."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import rw
    cfg = json.loads(json.dumps(rw.DEFAULTS))
    today = datetime.date.today().isoformat()
    backup = Path(args.backup or f"docs/issues-backup-{today}.md")
    if backup.is_absolute():
        backup = Path(os.path.relpath(backup, root))
    cfg.update(
        repo=args.repo,
        repo_root=os.path.relpath(root, run_dir),
        backup=backup.as_posix(),
        project=args.project,
        ideas_issue=args.ideas,
        milestones=dict(args.milestone),
        briefing=(Path(os.path.relpath(run_dir, root))
                  / "briefing.md").as_posix(),
    )
    cfg["review"]["lang"] = args.lang
    # a path in an issue body starts with one of the repo's top folders
    cfg["format"]["path_dirs"] = sorted(
        p.name for p in root.iterdir() if p.is_dir() and p.name != ".git")
    return cfg


def scaffold(run_dir: Path, args: argparse.Namespace) -> dict:
    """Create the run folder; refuses one that has a rewrite.json."""
    run_dir = run_dir.resolve()
    if (run_dir / "rewrite.json").exists():
        raise SystemExit(f"refused: {run_dir / 'rewrite.json'} exists")
    existing = next(p for p in (run_dir, *run_dir.parents) if p.exists())
    root = find_repo_root(existing)
    run_dir.mkdir(parents=True, exist_ok=True)
    cfg = make_config(run_dir, root, args)
    skip = shutil.ignore_patterns("__pycache__", ".pytest_cache")
    for name in ("rw.py", "test_rw.py"):
        shutil.copy2(HERE / name, run_dir / name)
    shutil.copytree(HERE / "fixtures", run_dir / "fixtures",
                    ignore=skip, dirs_exist_ok=True)
    shutil.copytree(PROMPTS, run_dir / "prompts", ignore=skip,
                    dirs_exist_ok=True)
    for name in ("batches", "sweep"):
        (run_dir / name).mkdir(exist_ok=True)
    (run_dir / "rewrite.json").write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
    return cfg


def next_steps(run_dir: Path, cfg: dict) -> str:
    """What the owner does after the scaffold, in order."""
    root = (run_dir / cfg["repo_root"]).resolve()
    py = f"{sys.executable} {run_dir / 'rw.py'}"
    return "\n".join([
        f"Run folder ready: {run_dir}",
        "Next:",
        f"  1. Write the briefing (project stage, postponed topics, "
        f"settled facts) to {root / cfg['briefing']}, from "
        f"{HERE.parent / 'references' / 'briefing-template.md'}",
        f"  2. Write the issue format to {root / cfg['format_doc']}, "
        f"from {HERE.parent / 'references' / 'issue-format.md'}. "
        "Another format: edit format in rewrite.json, or check_format "
        "and its tests in rw.py",
        f"  3. Take the backup and verify it: {py} backup && {py} "
        "backup-verify; commit the backup before the first write",
        f"  4. Run this copy's tests: {py} selftest"
        + ("" if _has_pytest() else
           f" — it will say pytest is missing; install it with "
           f"{sys.executable} -m pip install pytest"),
    ])


def _has_pytest() -> bool:
    """Whether the test gate of step 4 can run at all."""
    return importlib.util.find_spec("pytest") is not None


def main(argv: list[str]) -> int:
    """Parse the arguments, scaffold, print the next steps."""
    parser = argparse.ArgumentParser(prog="init_run.py")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--repo", type=repo_slug, required=True,
                        help="owner/name")
    parser.add_argument("--project", help="gh project of new issues")
    parser.add_argument("--ideas", type=int, help="the Ideas issue")
    parser.add_argument("--backup",
                        help="backup file, relative to the repo root")
    parser.add_argument("--lang", choices=["en", "de"], default="en",
                        help="language of the review page")
    parser.add_argument("--milestone", type=milestone, action="append",
                        default=[], help='"Key=GitHub title", repeatable')
    args = parser.parse_args(argv)
    cfg = scaffold(args.run_dir, args)
    print(next_steps(args.run_dir.resolve(), cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
