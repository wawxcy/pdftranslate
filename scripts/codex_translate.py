"""Codex / Windows entry for L27z18328742/pdf-translate, BabelDOC 0.7.1."""

import argparse
import collections
import hashlib
import json
import os
import re
import shutil
import threading
import uuid
from pathlib import Path


def check(ok, why):
    if not ok:
        raise SystemExit(why)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def setup_cache(job):
    from babeldoc import const

    assets = const.CACHE_FOLDER
    try:
        const.CACHE_FOLDER = job
        import babeldoc.translator.cache  # noqa: F401 - initializes per-job SQLite cache
    finally:
        const.CACHE_FOLDER = assets


# Windows spawn reloads this module before importing the font and PDF workers.
if __name__ == "__mp_main__" and "CODEX_PDF_JOB" in os.environ:
    setup_cache(Path(os.environ["CODEX_PDF_JOB"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["extract", "render", "finalize"])
    p.add_argument("file", type=Path)
    p.add_argument("--job", required=True, type=Path)
    p.add_argument("--output", type=Path, default=Path("outputs"))
    p.add_argument("--pages")
    p.add_argument(
        "--draft", action="store_true", help="Keep proof PDFs in the job only"
    )
    p.add_argument("--lang-in", default="en")
    p.add_argument("--lang-out", default="zh-CN")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--no-mono", action="store_true")
    g.add_argument("--no-dual", action="store_true")
    a = p.parse_args()
    src = a.file.resolve(strict=True)
    check(src.suffix.lower() == ".pdf", "Expected a PDF")
    job = a.job.resolve()
    job.mkdir(parents=True, exist_ok=True)
    data = job / "source.json"
    answers = job / "translations.json"
    extracting = a.mode == "extract"
    with src.open("rb") as fp:
        digest = hashlib.file_digest(fp, "sha256").hexdigest()
    meta = {
        "sha256": digest,
        "pages": a.pages,
        "source": a.lang_in,
        "target": a.lang_out,
    }
    import pymupdf as pdf
    from paper_review import fingerprint, finish, inspect, selected

    with pdf.open(src) as doc:
        indices = selected(a.pages, len(doc))
        if extracting and not (data.exists() or answers.exists()):
            inspect(doc, indices, job, meta)
    lookup = {}
    seen = {}
    lock = threading.Lock()
    if extracting:
        check(
            not (data.exists() or answers.exists()),
            "Use a fresh --job directory or reuse existing source.json.",
        )
    else:
        d = read(data)
        check(
            meta == d["meta"],
            "File or language/page options changed. Repeat the extraction options.",
        )
        translated = read(answers)
        check(
            isinstance(translated, dict) and translated.keys() == d["segments"].keys(),
            "Translation IDs must match source.json.",
        )
        for k, t in d["segments"].items():
            v = translated[k]
            check(isinstance(v, str) and v.strip(), f"Missing translation {k}")

            def tags(x):
                return collections.Counter(re.findall(r"</?b\d+>", x))

            check(tags(t) == tags(v), f"Placeholder mismatch in {k}")
            lookup[t] = v
    if a.mode == "finalize":
        finish(src, job, a, meta, lookup)
        return
    os.environ["CODEX_PDF_JOB"] = str(job)
    setup_cache(job)
    from babeldoc.format.pdf.high_level import translate
    from babeldoc.format.pdf.translation_config import (
        TranslationConfig,
        WatermarkOutputMode,
    )
    from babeldoc.translator.translator import BaseTranslator

    class CodexText(BaseTranslator):
        name = "codex-file"
        model = "current-chat"

        def do_llm_translate(self, *args, **kwargs):
            raise NotImplementedError

        def do_translate(self, text, *args, **kwargs):
            if not text.strip():
                return text
            with lock:
                seen.setdefault(text, str(len(seen) + 1))
            return lookup.get(text, text)

        translate = do_translate

    temp = job / uuid.uuid4().hex[:8]
    temp.mkdir()
    try:
        short = temp / "in.pdf"
        shutil.copyfile(src, short)
        cfg = TranslationConfig(
            translator=CodexText(a.lang_in, a.lang_out, True),
            input_file=short,
            lang_in=a.lang_in,
            lang_out=a.lang_out,
            doc_layout_model=None,
            working_dir=temp / "b",
            output_dir=temp,
            pages=a.pages,
            only_include_translated_page=bool(a.pages),
            no_dual=True,
            no_mono=False,
            auto_extract_glossary=False,
            save_auto_extracted_glossary=False,
            use_rich_pbar=False,
            disable_same_text_fallback=True,
            min_text_length=2,
            qps=100,
            pool_max_workers=1,
            watermark_output_mode=WatermarkOutputMode.NoWatermark,
        )
        result = translate(cfg)
        check(
            seen,
            "No translatable text. Inspect the PDF for scans or missing text layers.",
        )
        tracking = next(temp.rglob("translate_tracking.json"), None)
        if extracting:
            save(data, {"meta": meta, "segments": {i: t for t, i in seen.items()}})
            print(len(seen), "segments:", data)
            return
        check(
            seen.keys() == lookup.keys(),
            "Extracted segments changed. Check source and re-extract in a fresh --job.",
        )
        save(job / "render-state.json", {})
        if tracking:
            shutil.copyfile(tracking, job / "tracking.json")
        else:
            save(job / "tracking.json", {})
        shutil.copyfile(result.mono_pdf_path, job / "raw.pdf")
        save(job / "render-state.json", {"meta": meta, "inputs": fingerprint(job)})
        finish(src, job, a, meta, lookup)
    finally:
        # Delete only this job’s freshly created scratch tree.
        shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    main()
