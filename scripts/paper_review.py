"""Local quality checks and re-composition for the Codex PDF workflow."""

import hashlib
import json
import re
import shutil
from collections import Counter

import pymupdf as pdf
from paper_layout import (
    Writer,
    apply_layout,
    canon,
    coords,
    detect_algorithms,
    fix_fractions,
    fraction,
    lines,
)


def read(p, default=None):
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8-sig"))


def save(p, v):
    p.write_text(json.dumps(v, ensure_ascii=False, indent=2), encoding="utf-8")


def selected(spec, count):
    if not spec:
        return list(range(count))
    result = set()
    for token in spec.split(","):
        token = token.strip()
        if not re.fullmatch(r"\d+|\d*-\d*", token) or token == "-":
            raise ValueError("Invalid --pages")
        lo, sep, hi = token.partition("-")
        a = int(lo or 1)
        b = int(hi or count) if sep else a
        if not 1 <= a <= b <= count:
            raise ValueError(f"Page range {token} outside 1–{count}")
        result.update(range(a - 1, b))
    return sorted(result)


def inspect(src, indices, job, meta):
    regions = []
    outline = []
    for i in indices:
        for n, r in enumerate(detect_algorithms(src[i]), 1):
            regions.append(dict(id=f"p{i + 1}a{n}", page=i + 1, **r))
    for level, title, number in src.get_toc():
        if number - 1 in indices:
            outline.append([level, title, number])
    review = {
        "meta": meta,
        "source_pages": [i + 1 for i in indices],
        "algorithms": regions,
        "outline": outline,
    }
    save(job / "layout.json", review)
    return review


def fingerprint(job):
    return hashlib.sha256(
        (job / "translations.json").read_bytes()
        + b"\0"
        + (job / "source.json").read_bytes()
    ).hexdigest()


def clean_title(t):
    return re.sub(r"[\W_]+", "", canon(t))


def bookmarks(layout, translated, overrides):
    titles = {
        clean_title(k): v
        for k, v in translated.items()
        if len(k) < 250 and not re.search(r"</?b\d+>", v)
    }
    result = []
    pages = layout["source_pages"]
    for depth, title, n in layout["outline"]:
        name = overrides.get(title, titles.get(clean_title(title), title))
        result.append(
            [min(depth, result[-1][0] + 1 if result else 1), name, pages.index(n) + 1]
        )
    return result


def audit_page(orig, page, entries, ids, lang):
    notes = []
    text = page.get_text()
    raw = orig.get_text()
    norm = canon(text)
    if re.search(r"</?b\d+>|�|□", text):
        notes.append("check stray placeholders or missing glyphs")
    if len(raw.strip()) > 30 and not norm:
        notes.append("empty text layer")
    if not raw.strip():
        notes.append("source has no text layer; check for scans")
    if (
        lang.lower().startswith("zh")
        and len(raw) > 200
        and not re.search("[一-龥]", text)
    ):
        notes.append(
            "no Chinese text; check for bibliography, figures or missing translation"
        )

    def perc(t):
        return Counter(
            re.findall(
                r"(?<![\d.])\d+(?:\.\d+)?%", " ".join(canon(x) for x in t.splitlines())
            )
        )

    missing = perc(raw) - perc(text)
    if missing:
        notes.append({"check_original_percentages": list(missing.elements())})
    risks = []
    expect = Counter()
    for a in entries:
        v = a.get("output") or ""
        expect.update(fraction.findall(canon(v)))
        placeholders = a.get("placeholders") or []
        symbols = " ".join(x.get("formula_chars") or "" for x in placeholders)
        if len(placeholders) >= 5 or re.search(
            r"[√∑∫∂≡]|=\s*(?:p\b|1\s+1\s*\+)|\b(?:Var|exp)\s*<", symbols + " " + v
        ):
            risks.append(ids.get(a.get("input"), str(a.get("input"))[:35]))

    def decimals(t):
        return Counter(
            re.findall(
                r"(?<![\d.])\d+\.\d+(?![\d.%])",
                " ".join(canon(x) for x in t.splitlines()),
            )
        )

    missing_decimals = decimals(raw) - decimals(text)
    if missing_decimals:
        notes.append({"check_original_decimals": list(missing_decimals.elements())})
    if risks:
        notes.append({"check_inline_math_segments": risks})
    if expect:
        lost = expect - Counter(
            fraction.findall(" ".join(canon(x) for x in text.splitlines()))
        )
        if lost:
            notes.append({"check_fractions": list(lost.elements())})
    if re.search(r"算法\s*\d|Algorithm\s+\d|伪代码", text):
        notes.append("check algorithm lines and indentation")
    if re.search(r"\b(?:Table|Figure|Fig\.)\s*\d", raw, re.IGNORECASE):
        notes.append("check table headers, plots and captions")
    if any(not page.rect.contains(pdf.Rect(l["bbox"])) for l in lines(page)):
        notes.append("check text near page boundary")
    return notes


def compare(p, q, box):
    # The same content can be rasterized with slight differences due to the x offset.
    a = p.get_pixmap(colorspace=pdf.csGRAY)
    b = q.get_pixmap(clip=box, colorspace=pdf.csGRAY)
    if abs(a.width - b.width) > 1 or abs(a.height - b.height) > 1:
        return 1.0
    import numpy as np

    def image(pix):
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)

    aa, bb = image(a), image(b)
    h, w = min(a.height, b.height), min(a.width, b.width)
    if a.width != b.width:
        return min(
            float((abs(aa[:h, i : i + w].astype(int) - bb[:h, j : j + w]) > 64).mean())
            for i in range(a.width - w + 1)
            for j in range(b.width - w + 1)
        )
    return float((abs(aa[:h].astype(int) - bb[:h]) > 64).mean())


def finish(srcpath, job, a, meta, lookup):
    if read(job / "render-state.json") != {"meta": meta, "inputs": fingerprint(job)}:
        raise ValueError("The translation changed. Run render before finalize.")
    src = pdf.open(srcpath)
    ids = {v: k for k, v in read(job / "source.json")["segments"].items()}
    indices = selected(a.pages, len(src))
    layout = inspect(src, indices, job, meta)
    extra = read(job / "repairs.json", {})
    labels = extra.get("labels", {})
    edits = extra.get("edits", [])
    allowed = {r["id"] for r in layout["algorithms"]}
    if set(labels) - allowed:
        raise ValueError("Unknown algorithm ID. See layout.json")
    if any(
        e["page"] not in layout["source_pages"] or not e.get("items") for e in edits
    ):
        raise ValueError("Supply repair items for a selected source page.")
    writer = (
        Writer(json.dumps(extra, ensure_ascii=False), job) if labels or edits else None
    )
    track = read(job / "tracking.json", {}).get("page", [])
    mono = pdf.open(job / "raw.pdf")
    if len(mono) != len(indices):
        raise ValueError("Rendered page count differs from selection")
    report = {"pages": [], "review_required": []}
    if len(track) not in (len(src), len(indices)):
        report["review_required"].append(
            "No matching translation log. Check numeric content manually."
        )
    proof = job / "proof"
    proof.mkdir(exist_ok=True)
    for pos, i in enumerate(indices):
        p = mono[pos]
        if (
            abs(p.rect.width - src[i].rect.width) > 1
            or abs(p.rect.height - src[i].rect.height) > 1
        ):
            raise ValueError(f"Page geometry mismatch at source page {i + 1}")
        entries = (
            track[i if len(track) == len(src) else pos]["paragraph"]
            if len(track) in (len(src), len(indices))
            else []
        )
        active = [r for r in layout["algorithms"] if r["page"] == i + 1]
        fixes = (
            fix_fractions(p, [x.get("output") or "" for x in entries])
            if extra.get("auto_fractions", True)
            else []
        )
        custom = [e for e in edits if e["page"] == i + 1]
        apply_layout(p, src, i, active, labels, custom, writer)
        notes = audit_page(src[i], p, entries, ids, a.lang_out)
        for r in active:
            if r["id"] not in labels:
                notes.append({"review_algorithm": r["id"]})
            else:
                area = pdf.Rect(r["box"])
                old = src[i].get_text(clip=area)
                new = p.get_text(clip=area)
                symbols = lambda t: Counter(re.findall(r"[α-ωΑ-Ω≡∪∩←→∑∏√∫∂≤≥{}=]", t))
                diff = symbols(old) - symbols(new)
                if diff:
                    notes.append({"check_lost_math_in_algorithm": dict(diff)})
                    report["review_required"].append(f"Check missing math in {r['id']}")
                steps = re.findall(r"(?m)^\s*(\d+)[:.]", new)
                if steps != [str(k) for k in range(1, r["steps"] + 1)]:
                    notes.append("check numbered steps")
                    report["review_required"].append(f"Check numbering in {r['id']}")
        report["pages"].append(
            {
                "page": i + 1,
                "fractions_restored": fixes,
                "labels_applied": [r["id"] for r in active if r["id"] in labels],
                "regions_rebuilt": len(custom),
                "review": notes,
            }
        )
    toc = bookmarks(layout, lookup, extra.get("titles", {}))
    if "outline" in extra:
        toc = [[level, t, indices.index(n - 1) + 1] for level, t, n in extra["outline"]]
    report["bookmarks"] = toc
    if toc:
        mono.set_toc(toc)
    mono.save(job / "mono.pdf", deflate=True, garbage=3)
    mono.close()
    mono = pdf.open(job / "mono.pdf")
    if not a.no_dual:
        side = pdf.open()
        for pos, i in enumerate(indices):
            w, h = src[i].rect.width, src[i].rect.height
            q = side.new_page(width=2 * w, height=h)
            q.show_pdf_page(pdf.Rect(0, 0, w, h), src, i)
            q.show_pdf_page(pdf.Rect(w, 0, 2 * w, h), mono, pos)
        if toc:
            side.set_toc(toc)
        side.save(job / "dual.pdf", deflate=True, garbage=3)
        side.close()
        side = pdf.open(job / "dual.pdf")
        for pos, i in enumerate(indices):
            w, h = src[i].rect.width, src[i].rect.height
            diffs = [
                compare(src[i], side[pos], pdf.Rect(0, 0, w, h)),
                compare(mono[pos], side[pos], pdf.Rect(w, 0, 2 * w, h)),
            ]
            report["pages"][pos]["side_differences"] = diffs
            if max(diffs) > 0.003:
                report["review_required"].append(f"Inspect side-by-side page {i + 1}")
        side.close()
    for pos, i in enumerate(indices):
        if (
            len(indices) <= 30
            or not pos
            or report["pages"][pos]["review"]
            or report["pages"][pos]["regions_rebuilt"]
            or report["pages"][pos]["fractions_restored"]
        ):
            # Same physical scale on both sides and no unbounded posters.
            scale = min(1.6, 1800 / max(mono[pos].rect.width, mono[pos].rect.height))
            for prefix, pg in (("p", mono[pos]), ("s", src[i])):
                pg.get_pixmap(matrix=pdf.Matrix(scale, scale)).save(
                    proof / f"{prefix}{i + 1}.png"
                )
                save(
                    proof / f"{prefix}{i + 1}.json",
                    {
                        "scale": scale,
                        "lines": [
                            {
                                "box": coords(l["bbox"]),
                                "text": "".join(s["text"] for s in l["spans"]),
                            }
                            for l in lines(pg)
                        ],
                    },
                )
    mono.close()
    src.close()
    save(job / "review.json", report)
    print(f"Review {job / 'review.json'} and {proof}.")
    if a.draft:
        return
    if report["review_required"] and any(
        t.startswith(("Inspect side", "Check missing math", "Check numbering"))
        for t in report["review_required"]
    ):
        raise ValueError(
            "Check review.json and proof. Fix algorithm or side-by-side layout before export."
        )
    out = a.output.resolve()
    out.mkdir(exist_ok=True, parents=True)
    zh = a.lang_out.lower().startswith("zh")
    plans = []
    for skip, base, suffix in [
        (a.no_mono, "mono", "中文版" if zh else "译文"),
        (
            a.no_dual,
            "dual",
            "中英对照版" if zh and a.lang_in.startswith("en") else "双语版",
        ),
    ]:
        if skip:
            continue
        stem = srcpath.stem
        limit = min(200, 232 - len(str(out)) - len(suffix))
        if limit < 14:
            raise ValueError("Choose a shorter output path")
        if len(stem) > limit:
            stem = stem[: limit - 9].rstrip() + "-" + meta["sha256"][:8]
        dest = out / f"{stem}_{suffix}.pdf"
        if dest.exists():
            raise SystemExit(
                f"Output exists: {dest}. Choose a different --output directory."
            )
        plans.append((job / (base + ".pdf"), dest))
    for source, dest in plans:
        with source.open("rb") as r, dest.open("xb") as w:
            shutil.copyfileobj(r, w)
        print(dest)
