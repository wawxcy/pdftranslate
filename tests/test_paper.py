"""Regression tests using generated pages only. No external calls or model downloads."""

import shutil
import sys
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf as pdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

from paper_layout import fix_fractions
from paper_review import audit_page, fingerprint, finish, save, selected

import install


@contextmanager
def scratch():
    path = ROOT / "work" / uuid.uuid4().hex[:10]
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path)


class PaperTests(unittest.TestCase):
    def test_selection(self):
        self.assertEqual(selected("3-4,1,3", 5), [0, 2, 3])
        for spec in ("0", "3-1", "1,6"):
            with self.assertRaises(ValueError):
                selected(spec, 5)

    def test_fractions(self):
        expected = "Cost was 1/14 of baseline."
        plain = "Cost was 114 of baseline."
        for lines, correct in [
            ([plain], True),
            ([plain, plain], False),
            (["There were 114 samples."], False),
            ([expected], False),
        ]:
            with self.subTest(lines=lines), pdf.open() as doc:
                p = doc.new_page()
                for n, line in enumerate(lines):
                    p.insert_text((30, 70 + 30 * n), line)
                before = p.get_text()
                self.assertEqual(
                    fix_fractions(p, [expected]), ["1/14"] if correct else []
                )
                if correct:
                    self.assertIn("1/14", p.get_text())
                else:
                    self.assertEqual(p.get_text(), before)

    def test_numbers(self):
        with pdf.open() as a, pdf.open() as b:
            x, y = a.new_page(), b.new_page()
            x.insert_text((30, 50), "Accuracy 91.5% at 0.015")
            y.insert_text((30, 50), "Accuracy 91.2% at 0.15")
            notes = str(audit_page(x, y, [], {}, "zh-CN"))
            self.assertIn("91.5%", notes)
            self.assertIn("0.015", notes)

    def test_install_keeps_existing_skill(self):
        with scratch() as temp:
            dest = Path(temp) / "pdf-translate"
            install.copy_skill(dest)
            for name in install.FILES:
                self.assertEqual((dest / name).read_bytes(), (ROOT / name).read_bytes())
            with self.assertRaises(FileExistsError):
                install.copy_skill(dest)

    def test_skill_paths(self):
        with scratch() as home, patch.object(Path, "home", return_value=home):
            rel = Path("skills/pdf-translate")
            with patch.dict("os.environ", CODEX_HOME=""):
                self.assertEqual(install.skill_path(), home / ".agents" / rel)
            with patch.dict("os.environ", CODEX_HOME=str(home / "custom")):
                custom = home / "custom" / rel
                self.assertEqual(install.skill_path(), custom)
                existing = home / ".codex" / rel
                existing.mkdir(parents=True)
                self.assertEqual(install.skill_path(), existing)
                custom.mkdir(parents=True)
                with patch.object(install, "ROOT", existing):
                    self.assertEqual(install.skill_path(), existing)

    def test_preinstalled_skill_and_local_edits(self):
        with scratch() as temp:
            dest = temp / "pdf-translate"
            install.copy_skill(dest)
            skill = dest / "SKILL.md"
            original = skill.read_bytes().replace(b"\r\n", b"\n")
            skill.write_bytes(original.replace(b"\n", b"\r\n"))
            self.assertTrue(install.same_files(dest))
            skill.write_bytes(original + b"local changes")
            with (
                patch.object(install, "skill_path", return_value=dest),
                patch.object(sys, "argv", ["install.py"]),
                patch.object(install, "run") as run,
            ):
                with self.assertRaisesRegex(SystemExit, "Existing skill differs"):
                    install.main()
                run.assert_not_called()
            self.assertEqual(skill.read_bytes(), original + b"local changes")

    def test_dual_pages_and_bookmarks(self):
        with scratch() as temp:
            job = Path(temp)
            source = job / "sample.pdf"
            with pdf.open() as doc:
                for i in (1, 2, 3):
                    doc.new_page().insert_text((50, 60), f"Source page {i}")
                doc.set_toc([[1, "Results", 1], [1, "Discussion", 3]])
                doc.save(source)
            with pdf.open() as mono:
                for i in (1, 3):
                    mono.new_page().insert_text((50, 60), f"Translated page {i}")
                mono.save(job / "raw.pdf")
            mapping = {"Results": "结果", "Discussion": "讨论"}
            save(job / "source.json", {"segments": {"1": "Results", "2": "Discussion"}})
            save(job / "translations.json", {"1": "结果", "2": "讨论"})
            save(job / "render-state.json", {"meta": {}, "inputs": fingerprint(job)})
            args = SimpleNamespace(
                pages="1,3",
                lang_in="en",
                lang_out="zh-CN",
                output=job / "out",
                draft=False,
                no_mono=True,
                no_dual=False,
            )
            finish(source, job, args, {}, mapping)
            (result,) = args.output.glob("*.pdf")
            with pdf.open(result) as doc:
                self.assertEqual(len(doc), 2)
                self.assertEqual(doc.get_toc(), [[1, "结果", 1], [1, "讨论", 2]])
                for p, i in zip(doc, [1, 3]):
                    src = p.search_for(f"Source page {i}")[0]
                    dst = p.search_for(f"Translated page {i}")[0]
                    self.assertLess(src.x1, p.rect.width / 2)
                    self.assertGreater(dst.x0, p.rect.width / 2)
            before = result.read_bytes()
            with self.assertRaises(SystemExit):
                finish(source, job, args, {}, mapping)
            self.assertEqual(result.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
