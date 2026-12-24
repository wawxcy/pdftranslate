"""Set up and verify a per-user Windows Codex skill and an isolated Python runtime."""

import argparse
import importlib.metadata
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = Path.home() / ".local" / "share" / "codex-pdf-translate"
FILES = (
    "README.md",
    "SKILL.md",
    "install.py",
    "install.ps1",
    "requirements.txt",
    "agents/openai.yaml",
    "references/layout-repair.md",
    "scripts/codex_translate.py",
    "scripts/paper_layout.py",
    "scripts/paper_review.py",
)


def skill_path():
    home = Path.home()
    candidates = [
        home / name / "skills" / "pdf-translate" for name in (".agents", ".codex")
    ]
    if os.getenv("CODEX_HOME"):
        candidates.insert(
            0,
            Path(os.environ["CODEX_HOME"]).expanduser().resolve()
            / "skills"
            / "pdf-translate",
        )
    if ROOT in candidates:
        return ROOT
    for folder in candidates:
        if folder.exists():
            return folder
    return candidates[0]


def copy_skill(target):
    target.mkdir(parents=True, exist_ok=False)
    for name in FILES:
        dest = target / name
        dest.parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / name, dest)


def same_files(folder):
    # Git checkouts and ZIP downloads can use different line endings.
    def content(path):
        return path.read_bytes().replace(b"\r\n", b"\n")

    return all(
        (folder / f).is_file() and content(folder / f) == content(ROOT / f)
        for f in FILES
    )


def verify_runtime():
    for spec in (
        (ROOT / "requirements.txt").read_text(encoding="utf-8-sig").splitlines()
    ):
        if not spec or spec.startswith("#"):
            continue
        name, version = spec.split("==")
        if importlib.metadata.version(name) != version:
            raise SystemExit(f"Wrong version for {name}. Run install.ps1 -RuntimeOnly.")
    import numpy
    import pymupdf
    from babeldoc.assets.assets import generate_all_assets_file_list, verify_file
    from babeldoc.const import CACHE_FOLDER

    assets = generate_all_assets_file_list()
    missing = [
        f["name"]
        for group, files in assets.items()
        for f in files
        if not verify_file(CACHE_FOLDER / group / f["name"], f["sha3_256"])
    ]
    if missing:
        raise SystemExit(f"Missing or damaged assets: {missing[:4]}")
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((24, 50), "PDFTranslate")
        if "PDFTranslate" not in page.get_text() or not numpy.any(
            numpy.frombuffer(page.get_pixmap().samples, dtype=numpy.uint8) < 255
        ):
            raise SystemExit("PDF rendering check failed.")
    print(
        f"Runtime OK: Python {sys.version.split()[0]}, {sum(map(len, assets.values()))} assets verified."
    )


def run(exe, *args):
    subprocess.run([exe, "-B", "-X", "utf8", *args], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime-only", action="store_true", help="Leave skill files unchanged"
    )
    parser.add_argument("--check", action="store_true", help="Check package files only")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Check the installation without downloading anything",
    )
    parser.add_argument("--probe", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.probe:
        verify_runtime()
        return
    for name in FILES:
        if not (ROOT / name).is_file():
            raise SystemExit(f"Missing package file: {name}")
    target = skill_path()
    if args.check:
        print(f"Package OK. Target: {target}")
        return
    if os.name != "nt" or sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise SystemExit("Use Windows x64 and run install.ps1.")
    if not args.runtime_only and target.exists() and not same_files(target):
        raise SystemExit(
            f"Existing skill differs at {target}. Kept intact. Use --runtime-only to set up dependencies without replacing files."
        )
    exe = ENV / "Scripts" / "python.exe"
    if ENV.exists() and not (ENV / "pyvenv.cfg").is_file():
        raise SystemExit(f"Not a virtual environment: {ENV}")
    if not args.verify and not ENV.exists():
        venv.create(ENV, with_pip=True)
    if not exe.is_file():
        raise SystemExit("Missing environment. Run install.ps1.")
    run(
        exe,
        "-c",
        "import sys;sys.exit(sys.version_info[:2]!=(3,12) or sys.maxsize<2**32)",
    )
    if not args.verify:
        run(
            exe,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-r",
            ROOT / "requirements.txt",
        )
        run(exe, "-c", "from babeldoc.assets.assets import warmup;warmup()")
    run(exe, "-m", "pip", "check")
    run(exe, ROOT / "install.py", "--probe")
    if not args.runtime_only and not target.exists():
        if args.verify:
            raise SystemExit(f"Skill is missing at {target}.")
        copy_skill(target)
    directory = ROOT if args.runtime_only else target
    run(exe, directory / "scripts" / "codex_translate.py", "--help")
    if args.runtime_only:
        print(f"Runtime ready: {exe}")
    else:
        print(f"PDFTranslate ready: {target}")


if __name__ == "__main__":
    main()
