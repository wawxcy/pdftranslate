"""Install the Windows Codex skill into a separate Python 3.12 environment."""

import argparse
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = Path.home() / ".codex" / "skills" / "pdf-translate"
ENV = Path.home() / ".local" / "share" / "codex-pdf-translate"
FILES = (
    "README.md",
    "SKILL.md",
    "install.py",
    "requirements.txt",
    "agents/openai.yaml",
    "references/layout-repair.md",
    "scripts/codex_translate.py",
    "scripts/paper_layout.py",
    "scripts/paper_review.py",
)


def copy_skill(target):
    target.mkdir(parents=True, exist_ok=False)
    for name in FILES:
        dest = target / name
        dest.parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / name, dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime-only",
        action="store_true",
        help="Repair the Python environment and assets only",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check the package contents without installing",
    )
    args = parser.parse_args()
    for name in FILES:
        if not (ROOT / name).is_file():
            raise SystemExit(f"Missing package file: {name}")
    if args.check:
        print(f"Package OK. Target: {SKILL}")
        return
    if os.name != "nt" or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12 on Windows: py -3.12 install.py")
    if not args.runtime_only and SKILL.exists():
        raise SystemExit(
            f"Existing skill left intact: {SKILL}. Use --runtime-only for dependencies."
        )
    if ENV.exists() and not (ENV / "pyvenv.cfg").is_file():
        raise SystemExit(f"Not a virtual environment: {ENV}")
    if not ENV.exists():
        venv.create(ENV, with_pip=True)
    exe = ENV / "Scripts" / "python.exe"
    subprocess.run(
        [exe, "-c", "import sys; sys.exit(sys.version_info[:2] != (3, 12))"], check=True
    )
    subprocess.run(
        [exe, "-m", "pip", "install", "-r", ROOT / "requirements.txt"], check=True
    )
    subprocess.run([exe, "-m", "pip", "check"], check=True)
    subprocess.run(
        [exe, "-c", "from babeldoc.assets.assets import warmup; warmup()"], check=True
    )
    if not args.runtime_only:
        copy_skill(SKILL)
        print(f"Installed: {SKILL}")


if __name__ == "__main__":
    main()
