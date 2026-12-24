"""Paper-specific layout data stays in each job. All coordinates are PDF points, top left."""

import re
import unicodedata as ud
from pathlib import Path

import pymupdf as pdf


def canon(t):
    return re.sub(r"\s+", "", ud.normalize("NFKC", t)).casefold()


def rect(b):
    r = pdf.Rect(b)
    if r.is_empty or r.is_infinite:
        raise ValueError(f"Invalid rectangle {b}")
    return r


def coords(r):
    return [round(x, 2) for x in r]


def lines(p):
    for block in p.get_text(
        "dict", flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
    )["blocks"]:
        yield from block.get("lines", [])


def detect_algorithms(page):
    """High confidence only: ordered step markers, I/O heading and closing caption."""
    if page.rotation:
        return []
    words = page.get_text("words")
    result = []
    for i, w in enumerate(words):
        if not re.fullmatch(r"1[:.]", w[4]):
            continue

        def nearby(v, w=w):
            return abs(w[2] - v[2]) < 12

        indices = [w]
        for v in words[i + 1 :]:
            if (
                nearby(v)
                and re.fullmatch(str(len(indices) + 1) + r"[:.]", v[4])
                and v[1] > indices[-1][1]
            ):
                indices.append(v)
        if len(indices) < 3:
            continue
        headers = [
            v
            for v in words[:i]
            if v[4].lower().rstrip(":") in ("input", "inputs", "require")
            and 0 < w[1] - v[1] < 100
            and abs(w[0] - v[0]) < 25
        ]
        if not headers:
            continue
        h = headers[-1]
        captions = [
            v
            for v in words
            if v[4].lower() in ("algorithm", "procedure", "pseudocode")
            and 0 < v[1] - indices[-1][1] < 70
            and abs(v[0] - h[0]) < 70
        ]
        if not captions:
            continue
        bottom = min(v[1] for v in captions) - 0.6
        left = h[0]
        right = (
            page.rect.width if left > page.rect.width * 0.4 else page.rect.width * 0.51
        )
        body = [
            v
            for v in words
            if left - 1 <= v[0] < right and v[1] >= h[1] - 1 and v[1] < bottom - 1
        ]
        if not any(
            v[4].lower().rstrip(":") in ("output", "outputs", "ensure") for v in body
        ):
            continue
        # Group prose runs but keep the original math, variables and indices in place.
        runs = []
        prev = None
        for v in body:
            t = v[4]
            if (
                not re.fullmatch(r"[(/,]*[a-zA-Z][a-zA-Z\-]+[.,:;)]*|//|\d+\)", t)
                or t.strip(".,:;()")
                in (
                    "Var",
                    "Cov",
                    "exp",
                    "log",
                    "sin",
                    "cos",
                    "inf",
                    "tr",
                    "max",
                    "min",
                    "std",
                )
                or (t.isupper() and (len(t) == 1 or not prev))
                or re.fullmatch(r"[A-Z](?:inf|tr|test|train)", t)
            ):
                prev = None
                continue
            if prev and abs(prev[1] - v[1]) < 1.5 and -1 <= v[0] - prev[2] < 18:
                runs[-1]["text"] += " " + t
                runs[-1]["box"] = coords(pdf.Rect(runs[-1]["box"]) | pdf.Rect(v[:4]))
            else:
                runs.append({"text": t, "box": coords(v[:4])})
            prev = v
        if not runs:
            continue
        box = [left - 1.2, h[1] - 0.7, max(v[2] for v in body) + 1, bottom]
        result.append({"box": coords(box), "steps": len(indices), "runs": runs})
    return result


def fontfiles():
    base = Path.home() / ".cache/babeldoc/fonts"
    return [base / "SourceHanSerifCN-Regular.ttf", base / "NotoSerif-Regular.ttf"]


class Writer:
    def __init__(self, strings, job):
        from fontTools import subset

        self.fonts = []
        for i, f in enumerate(fontfiles()):
            small = job / f"layout{i}.ttf"
            font = subset.load_font(str(f), subset.Options())
            sub = subset.Subsetter()
            sub.populate(text=strings)
            sub.subset(font)
            font.save(small)
            font.close()
            self.fonts.append((pdf.Font(fontfile=str(small)), str(small)))

    def write(self, p, box, text, size=None, align="left"):
        if text == "":
            return
        r = rect(box)
        if not p.rect.contains(r):
            raise ValueError(f"Outside page: {r}")
        chunks = []
        for ch in text:
            idx = 1 if self.fonts[1][0].has_glyph(ord(ch)) else 0
            if not self.fonts[idx][0].has_glyph(ord(ch)):
                raise ValueError(f"Missing glyph {ch!r}. Use a source clip instead.")
            if not chunks or idx != chunks[-1][0]:
                chunks.append([idx, ""])
            chunks[-1][1] += ch
        w = sum(self.fonts[i][0].text_length(s, fontsize=1) for i, s in chunks)
        z = min(size or 9.6, r.height * 0.84, r.width / max(0.01, w))
        if z < 5.4:
            raise ValueError(f"Shorten {text!r} in {coords(r)} ({z:.1f} pt)")
        x = r.x0 + {"left": 0, "center": 0.5, "right": 1}[align] * (r.width - z * w)
        for i, s in chunks:
            f, path = self.fonts[i]
            p.insert_text(
                (x, (r.y0 + r.y1) / 2 + 0.36 * z),
                s,
                fontsize=z,
                fontname=f"localPaper{i}",
                fontfile=path,
            )
            x += f.text_length(s, fontsize=z)


def erase(page, boxes):
    if not boxes:
        return
    for b in boxes:
        r = rect(b)
        if not page.rect.contains(r):
            raise ValueError(f"Check the page box {r}")
        # Target the interior of the glyphs. Math fonts often report oversized ascenders.
        dx = min(0.55, r.width * 0.18)
        dy = min(r.height * 0.28, 2.8)
        page.add_redact_annot(r + (dx, dy, -dx, -dy), fill=False, cross_out=False)
    page.apply_redactions(images=0, graphics=0)
    for b in boxes:
        page.draw_rect(rect(b), color=None, fill=(1, 1, 1))


def insert_source(p, src, index, source, dest, edit=None):
    with pdf.open() as part:
        part.insert_pdf(src, from_page=index, to_page=index, links=False, annots=False)
        area = rect(source)
        if not part[0].rect.contains(area) or not p.rect.contains(rect(dest)):
            raise ValueError("Clip outside page")
        if edit:
            edit(part[0])
        part[0].clip_to_rect(area)
        p.show_pdf_page(rect(dest), part, 0, clip=area, keep_proportion=True)


def apply_layout(page, src, index, regions, labels, edits, writer):
    active = []
    for region in regions:
        if region["id"] not in labels:
            continue
        ts = labels[region["id"]]
        if (
            not isinstance(ts, list)
            or len(ts) != len(region["runs"])
            or any(not isinstance(t, str) for t in ts)
        ):
            raise ValueError("Expected a string per algorithm run in " + region["id"])
        active.append((region, ts))
    boxes = [reg["box"] for reg, _ in active] + [e["box"] for e in edits]
    if any(
        rect(a).intersects(rect(b)) for i, a in enumerate(boxes) for b in boxes[i + 1 :]
    ):
        raise ValueError("Overlapping layout edits. Use one replacement per region.")
    erase(page, boxes)
    for region, ts in active:

        def replace(q, region=region, ts=ts):
            items = [
                (r["box"], t) for r, t in zip(region["runs"], ts) if t != r["text"]
            ]
            # Only cross the baseline of prose. TeX's tall operator boxes can
            # extend into the next row and would be removed by full-box redaction.
            for (x, y, u, v), _ in items:
                q.add_redact_annot(
                    (x + 0.55, y + 0.66 * (v - y), u - 0.55, y + 0.69 * (v - y)),
                    fill=False,
                    cross_out=False,
                )
            if items:
                q.apply_redactions(images=0, graphics=0)
            for b, t in items:
                writer.write(q, b, t, 9)

        insert_source(page, src, index, region["box"], region["box"], replace)
    for edit in edits:
        for item in edit["items"]:
            if not rect(edit["box"]).contains(rect(item["box"])):
                raise ValueError("Item outside repair region")
            if "source" in item:
                insert_source(page, src, index, item["source"], item["box"])
            else:
                writer.write(
                    page,
                    item["box"],
                    item["text"],
                    item.get("size"),
                    item.get("align", "left"),
                )


fraction = re.compile(r"(?<![\d./])\d{1,6}/\d{1,6}(?![\d/])")


def char_lines(p):
    for b in p.get_text(
        "rawdict", flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
    )["blocks"]:
        for line in b.get("lines", []):
            if tuple(line["dir"]) != (1, 0):
                continue
            chars = [
                (c, s["size"])
                for s in line["spans"]
                for c in s["chars"]
                if not c["c"].isspace()
            ]
            t = canon("".join(c["c"] for c, z in chars))
            if len(t) == len(chars):
                yield t, chars


def fix_fractions(page, translations):
    """Recover a lost slash only when surrounding text uniquely locates the damaged digits."""
    rows = list(char_lines(page))
    fixes = {}
    existing = " ".join(canon(t) for t in page.get_text().splitlines())
    for v in translations:
        t = canon(v)
        for m in fraction.finditer(t):
            a = m.group()
            if a in existing:
                continue
            digits = a.replace("/", "")
            left = t[max(0, m.start() - 8) : m.start()]
            right = t[m.end() : m.end() + 8]
            found = []
            for line, chars in rows:
                for x in re.finditer(r"(?<!\d)" + digits + r"(?!\d)", line):
                    l = line[: x.start()][-8:]
                    r = line[x.end() :][:8]
                    score = 0
                    for side, other in [(left[::-1], l[::-1]), (right, r)]:
                        for u, b in zip(side, other):
                            if u != b:
                                break
                            score += 1
                    if score < 4 or not re.search("[A-Za-z\u3400-\u9fff]", l + r):
                        continue
                    section = chars[x.start() : x.end()]
                    if any(
                        abs(c["origin"][1] - section[0][0]["origin"][1]) > 0.35
                        for c, _ in section
                    ):
                        continue
                    box = rect(section[0][0]["bbox"]) | rect(section[-1][0]["bbox"])
                    found.append(
                        (
                            tuple(coords(box)),
                            a,
                            section[0][0]["origin"][1],
                            section[0][1],
                        )
                    )
            if len(found) == 1:
                fixes.setdefault(found[0][0], set()).add(found[0][1:])
    if not fixes:
        return []
    font = pdf.Font("tiro")
    accepted = []
    for b, options in fixes.items():
        if len(options) != 1:
            continue
        a, y, size = next(iter(options))
        r = rect(b)
        z = min(size, (r.width + 0.6) / font.text_length(a, fontsize=1))
        if z < 6:
            continue
        accepted.append((r, a, y, z))
    for r, a, y, z in accepted:
        page.add_redact_annot(
            pdf.Rect(r.x0 + 0.5, y - z * 0.55, r.x1 - 0.5, y - 0.5),
            fill=False,
            cross_out=False,
        )
    if accepted:
        page.apply_redactions(images=0, graphics=0)
    for r, a, y, z in accepted:
        page.insert_text((r.x0, y), a, fontname="tiro", fontsize=z)
    return [a for r, a, y, z in accepted]
