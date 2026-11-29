"""Client file intake for workflows (ADR-0073 § 5)."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase  # noqa: E402

from devteam import gitignore, inputs  # noqa: E402
from devteam.errors import ConflictError  # noqa: E402

DEFINITION = {
    "inputs": [
        {"key": "briefing", "label": "Client briefing", "min": 1, "extensions": ["pdf", "docx", "doc", "txt", "md"]},
        {"key": "logo-reference", "label": "Logo references", "min": 1, "extensions": ["png", "jpg", "pdf"]},
    ]
}
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def make_docx(body_xml, doctype=""):
    xml = '<?xml version="1.0" encoding="UTF-8"?>{}<w:document xmlns:w="{}"><w:body>{}</w:body></w:document>'.format(
        doctype, W, body_xml)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
        archive.writestr("word/other.xml", "<ignored>never read</ignored>")
    return buffer.getvalue()


def paragraph(text):
    return "<w:p><w:r><w:t>{}</w:t></w:r></w:p>".format(text)


class Base(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.src = self.tmp / "src"
        self.src.mkdir()
        self.events = []

    def git_init(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)

    def client_file(self, name, data=b"data"):
        path = self.src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)

    def run_intake(self, mapping):
        return inputs.intake(self.project, DEFINITION, mapping, self.events.append)

    def gitignore_lines(self):
        path = self.project / ".gitignore"
        return path.read_text().splitlines() if path.exists() else []


class CheckTest(Base):
    def outcome(self, mapping):
        return {c["id"]: c for c in inputs.check(DEFINITION, mapping)}

    def good(self):
        return {"briefing": [self.client_file("b.pdf")], "logo-reference": [self.client_file("l.png")]}

    def test_ok_has_one_check_per_key_and_writes_nothing(self):
        mapping = self.good()
        before = sorted(p.name for p in self.src.iterdir())
        result = self.outcome(mapping)
        self.assertEqual(set(result), {"input:briefing", "input:logo-reference"})
        self.assertTrue(all(c["ok"] for c in result.values()))
        self.assertEqual(sorted(p.name for p in self.src.iterdir()), before)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_a_word_file_and_a_text_file_of_the_same_stem_are_refused_in_either_order(self):
        pairs = (["report.docx", "report.txt"], ["report.txt", "report.docx"], ["Report.DOCX", "report.txt"])
        for names in pairs:
            with self.subTest(names=names):
                mapping = self.good()
                mapping["briefing"] = [self.client_file(name) for name in names]
                check = self.outcome(mapping)["input:briefing"]
                self.assertFalse(check["ok"])
                self.assertIn("same name", check["message"])
        mapping = self.good()
        mapping["briefing"] = [self.client_file("report.pdf"), self.client_file("report.txt")]
        self.assertTrue(self.outcome(mapping)["input:briefing"]["ok"])

    def test_legacy_word_is_offered_only_where_it_can_be_converted(self):
        offered = ["pdf", "docx", "doc", "txt"]
        with mock.patch.object(inputs, "_textutil_available", lambda: True):
            self.assertEqual(inputs.readable_extensions(offered), offered)
        with mock.patch.object(inputs, "_textutil_available", lambda: False):
            self.assertEqual(inputs.readable_extensions(offered), ["pdf", "docx", "txt"])

    def test_too_few_files(self):
        result = self.outcome({"briefing": [], "logo-reference": [self.client_file("l.png")]})
        self.assertFalse(result["input:briefing"]["ok"])
        self.assertTrue(result["input:briefing"]["fix"])

    def test_bad_extension(self):
        mapping = self.good()
        mapping["logo-reference"] = [self.client_file("l.gif")]
        check = self.outcome(mapping)["input:logo-reference"]
        self.assertFalse(check["ok"])
        self.assertIn("png", check["fix"])

    def test_extension_is_case_insensitive(self):
        mapping = self.good()
        mapping["logo-reference"] = [self.client_file("L.PNG")]
        self.assertTrue(self.outcome(mapping)["input:logo-reference"]["ok"])

    def test_missing_file_and_directory(self):
        mapping = self.good()
        mapping["briefing"] = [str(self.src / "none.pdf")]
        self.assertFalse(self.outcome(mapping)["input:briefing"]["ok"])
        (self.src / "folder.pdf").mkdir()
        mapping["briefing"] = [str(self.src / "folder.pdf")]
        self.assertFalse(self.outcome(mapping)["input:briefing"]["ok"])

    def test_symlink_is_refused(self):
        real = self.client_file("real.pdf")
        link = self.src / "link.pdf"
        os.symlink(real, str(link))
        mapping = self.good()
        mapping["briefing"] = [str(link)]
        self.assertFalse(self.outcome(mapping)["input:briefing"]["ok"])

    def test_oversize_file_and_key_total(self):
        mapping = self.good()
        with mock.patch.object(inputs, "MAX_FILE_BYTES", 3):
            self.assertFalse(self.outcome(mapping)["input:briefing"]["ok"])
        mapping["briefing"] = [self.client_file("a.pdf", b"1234"), self.client_file("b.pdf", b"1234")]
        with mock.patch.object(inputs, "MAX_KEY_BYTES", 6):
            self.assertFalse(self.outcome(mapping)["input:briefing"]["ok"])

    def test_sanitised_name_collision(self):
        mapping = self.good()
        mapping["briefing"] = [self.client_file("a/Brief One.pdf"), self.client_file("b/Brief-One.pdf")]
        check = self.outcome(mapping)["input:briefing"]
        self.assertFalse(check["ok"])
        self.assertIn("same name", check["message"])

    def test_doc_is_refused_where_it_cannot_be_converted(self):
        mapping = self.good()
        mapping["briefing"] = [self.client_file("old.doc")]
        with mock.patch.object(inputs, "_platform", return_value="linux"):
            check = self.outcome(mapping)["input:briefing"]
        self.assertFalse(check["ok"])
        self.assertIn(".docx", check["fix"])

    def test_doc_is_accepted_where_textutil_exists(self):
        mapping = self.good()
        mapping["briefing"] = [self.client_file("old.doc")]
        with mock.patch.object(inputs, "_textutil_available", return_value=True):
            self.assertTrue(self.outcome(mapping)["input:briefing"]["ok"])

    def test_unknown_key_is_its_own_failed_check(self):
        mapping = self.good()
        mapping["extra"] = [self.client_file("x.pdf")]
        self.assertFalse(self.outcome(mapping)["input:extra"]["ok"])


class IntakeTest(Base):
    def mapping(self):
        return {"briefing": [self.client_file("brief.pdf", b"%PDF brief")],
                "logo-reference": [self.client_file("logo.png", b"PNG1"), self.client_file("logo2.png", b"PNG2")]}

    def test_inputs_dir_follows_the_briefing_document(self):
        expected = self.project / Path(inputs.docs_root.doc_path(str(self.project), "client-briefing")).parent
        self.assertEqual(inputs.inputs_dir(self.project), expected / "client-inputs")

    def test_copies_bytes_and_returns_relative_paths_in_order(self):
        self.git_init()
        mapping = self.mapping()
        result = self.run_intake(mapping)
        base = inputs._relative(self.project, inputs.inputs_dir(self.project))
        self.assertEqual(result["briefing"], [base + "/briefing/brief.pdf"])
        self.assertEqual(result["logo-reference"], [base + "/logo-reference/logo.png", base + "/logo-reference/logo2.png"])
        for key, files in result.items():
            for rel, source in zip(files, mapping[key]):
                self.assertEqual((self.project / rel).read_bytes(), Path(source).read_bytes())
        self.assertEqual(Path(mapping["briefing"][0]).read_bytes(), b"%PDF brief")

    def test_gitignore_line_written_once_after_the_managed_block(self):
        self.git_init()
        (self.project / ".gitignore").write_text(
            "node_modules/\n{}\n.dev-team-agents/x\n{}\ndist/\n".format(gitignore.BEGIN, gitignore.END))
        self.run_intake(self.mapping())
        self.run_intake(self.mapping())
        line = inputs._relative(self.project, inputs.inputs_dir(self.project)) + "/"
        lines = self.gitignore_lines()
        self.assertEqual(lines.count(line), 1)
        self.assertEqual(lines.index(line), lines.index(gitignore.END) + 1)
        self.assertEqual(lines[0], "node_modules/")
        self.assertEqual(lines[-1], "dist/")

    def test_crlf_gitignore_keeps_its_line_endings(self):
        self.git_init()
        (self.project / ".gitignore").write_bytes(b"a/\r\nb/\r\n")
        self.run_intake(self.mapping())
        raw = (self.project / ".gitignore").read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))

    def test_new_gitignore_is_created_and_the_directory_is_ignored(self):
        self.git_init()
        self.run_intake(self.mapping())
        rel = inputs._relative(self.project, inputs.inputs_dir(self.project))
        done = subprocess.run(["git", "-C", str(self.project), "check-ignore", "-q", rel + "/briefing/brief.pdf"])
        self.assertEqual(done.returncode, 0)

    def test_already_ignored_directory_leaves_gitignore_alone(self):
        self.git_init()
        (self.project / ".gitignore").write_text("client-inputs/\n")
        before = (self.project / ".gitignore").read_bytes()
        self.run_intake(self.mapping())
        self.assertEqual((self.project / ".gitignore").read_bytes(), before)

    def test_still_ignored_follows_the_gitignore_line(self):
        self.git_init()
        self.run_intake(self.mapping())
        self.assertIs(inputs.still_ignored(self.project), True)
        (self.project / ".gitignore").write_text("node_modules/\n")
        self.assertIs(inputs.still_ignored(self.project), False)

    def test_a_rewritten_line_that_keeps_only_a_made_up_name_ignored_does_not_pass(self):
        self.git_init()
        self.run_intake(self.mapping())
        rel = inputs._relative(self.project, inputs.inputs_dir(self.project))
        # The probe name `still_ignored` used to ask about stays ignored; the client's files do not.
        (self.project / ".gitignore").write_text(rel + "/.*\n")
        self.assertIs(inputs.still_ignored(self.project), False)

    def test_still_ignored_cannot_say_outside_a_git_repository(self):
        with mock.patch.object(inputs, "_git", return_value=subprocess.CompletedProcess([], 128, b"", b"")):
            self.assertIsNone(inputs.still_ignored(self.project))

    def test_not_a_git_repository_warns_and_writes_no_gitignore(self):
        with mock.patch.object(inputs, "_git", return_value=subprocess.CompletedProcess([], 128, b"", b"")):
            self.run_intake(self.mapping())
        self.assertFalse((self.project / ".gitignore").exists())
        self.assertTrue(any(e["level"] == "warn" for e in self.events))

    def test_rerun_is_idempotent(self):
        self.git_init()
        mapping = self.mapping()
        first = self.run_intake(mapping)
        second = self.run_intake(mapping)
        self.assertEqual(first, second)
        names = sorted(p.name for p in (inputs.inputs_dir(self.project) / "logo-reference").iterdir())
        self.assertEqual(names, ["logo.png", "logo2.png"])

    def test_different_content_under_the_same_name_gets_a_suffix(self):
        self.git_init()
        self.run_intake({"briefing": [self.client_file("a/brief.pdf", b"one")], "logo-reference": [self.client_file("l.png")]})
        result = self.run_intake({"briefing": [self.client_file("b/brief.pdf", b"two")], "logo-reference": [self.client_file("l.png")]})
        self.assertTrue(result["briefing"][0].endswith("brief-2.pdf"))
        folder = inputs.inputs_dir(self.project) / "briefing"
        self.assertEqual((folder / "brief.pdf").read_bytes(), b"one")

    def test_name_sanitisation(self):
        cases = {
            "../../x.pdf": "x.pdf",
            "..\\..\\y.PDF": "y.pdf",
            "-rf.pdf": "rf.pdf",
            ".hidden.pdf": "hidden.pdf",
            "Relatório Final ção.pdf": "Relatorio-Final-cao.pdf",
            "a b$c;d.TXT": "a-b-c-d.txt",
        }
        for raw, expected in cases.items():
            self.assertEqual(inputs.sanitise_name(raw), expected, raw)
        long_name = inputs.sanitise_name("x" * 400 + ".pdf")
        self.assertLessEqual(len(long_name), inputs.MAX_STEM_CHARS + 4)
        self.assertTrue(long_name.endswith(".pdf"))
        self.assertEqual(inputs.sanitise_name("日本語.pdf"), "file.pdf")

    def test_hostile_basename_stays_inside_the_folder(self):
        self.git_init()
        result = self.run_intake({"briefing": [self.client_file("..x.pdf")], "logo-reference": [self.client_file("l.png")]})
        resolved = (self.project / result["briefing"][0]).resolve()
        self.assertTrue(str(resolved).startswith(str((inputs.inputs_dir(self.project) / "briefing").resolve())))

    def test_symlinked_client_inputs_pointing_outside_is_refused(self):
        self.git_init()
        outside = self.tmp / "outside"
        outside.mkdir()
        base = inputs.inputs_dir(self.project)
        base.parent.mkdir(parents=True)
        os.symlink(str(outside), str(base))
        with self.assertRaises(ConflictError):
            self.run_intake(self.mapping())
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlinked_parent_pointing_outside_is_refused(self):
        self.git_init()
        outside = self.tmp / "outside"
        outside.mkdir()
        parent = inputs.inputs_dir(self.project).parent
        parent.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(str(outside), str(parent))
        with self.assertRaises(ConflictError):
            self.run_intake(self.mapping())
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlinked_key_folder_is_refused(self):
        self.git_init()
        outside = self.tmp / "outside"
        outside.mkdir()
        base = inputs.inputs_dir(self.project)
        base.mkdir(parents=True)
        os.symlink(str(outside), str(base / "briefing"))
        with self.assertRaises(ConflictError):
            self.run_intake(self.mapping())
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlink_source_is_refused_at_intake(self):
        self.git_init()
        real = self.client_file("real.pdf")
        os.symlink(real, str(self.src / "link.pdf"))
        with self.assertRaises(ConflictError):
            self.run_intake({"briefing": [str(self.src / "link.pdf")], "logo-reference": [self.client_file("l.png")]})

    def test_events_carry_no_file_content(self):
        self.git_init()
        self.run_intake({"briefing": [self.client_file("brief.pdf", b"SECRET-CLIENT-TEXT")],
                         "logo-reference": [self.client_file("l.png")]})
        self.assertTrue(self.events)
        for event in self.events:
            self.assertEqual(event["event"], "activity")
            self.assertNotIn("SECRET-CLIENT-TEXT", repr(event))
        self.assertTrue(any("Copied brief.pdf to " in e["message"] for e in self.events))


class DocxTest(Base):
    def intake_docx(self, data, name="brief.docx"):
        self.git_init()
        return self.run_intake({"briefing": [self.client_file(name, data)], "logo-reference": [self.client_file("l.png")]})

    def test_extracts_paragraphs_breaks_tabs_and_cells(self):
        body = (
            paragraph("Title")
            + "<w:p><w:r><w:t>one</w:t><w:tab/><w:t>two</w:t><w:br/><w:t>three</w:t></w:r></w:p>"
            + "<w:tbl><w:tr><w:tc>" + paragraph("A") + "</w:tc><w:tc>" + paragraph("B") + "</w:tc></w:tr>"
            + "<w:tr><w:tc>" + paragraph("C") + "</w:tc><w:tc>" + paragraph("D") + "</w:tc></w:tr></w:tbl>"
        )
        result = self.intake_docx(make_docx(body))
        docx = self.project / result["briefing"][0]
        text = docx.with_suffix(".txt").read_text()
        self.assertEqual(text, "Title\none\ttwo\nthree\nA\tB\nC\tD\n")
        self.assertEqual(result["briefing"], [inputs._relative(self.project, docx)])

    def test_extraction_is_idempotent_and_no_member_is_written_to_disk(self):
        data = make_docx(paragraph("Hello"))
        self.intake_docx(data)
        self.run_intake({"briefing": [self.client_file("brief.docx", data)], "logo-reference": [self.client_file("l.png")]})
        names = sorted(p.name for p in (inputs.inputs_dir(self.project) / "briefing").iterdir())
        self.assertEqual(names, ["brief.docx", "brief.txt"])

    def test_text_is_not_in_events(self):
        self.intake_docx(make_docx(paragraph("PRIVATE-WORDS")))
        self.assertNotIn("PRIVATE-WORDS", repr(self.events))

    def test_doctype_is_refused(self):
        data = make_docx(paragraph("x"), doctype='<!DOCTYPE d [<!ENTITY e "boom">]>')
        with self.assertRaises(ConflictError):
            self.intake_docx(data)

    def test_oversize_member_is_refused(self):
        data = make_docx(paragraph("x" * 5000))
        with mock.patch.object(inputs, "MAX_DOCX_XML_BYTES", 1000):
            with self.assertRaises(ConflictError):
                self.intake_docx(data)

    def test_oversize_text_is_refused(self):
        data = make_docx(paragraph("x" * 5000))
        with mock.patch.object(inputs, "MAX_TEXT_BYTES", 1000):
            with self.assertRaises(ConflictError):
                self.intake_docx(data)

    def test_header_that_lies_about_size_is_still_capped(self):
        xml = ('<?xml version="1.0"?><w:document xmlns:w="{}"><w:body>{}</w:body></w:document>'
               .format(W, paragraph("y" * 5000)))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("word/document.xml", xml)
        with mock.patch.object(inputs, "MAX_DOCX_XML_BYTES", 1000):
            with self.assertRaises(ConflictError):
                inputs.extract_docx_text(buffer.getvalue())

    def test_not_a_zip_and_missing_body_are_errors_naming_the_file(self):
        with self.assertRaises(ConflictError) as raised:
            inputs.extract_docx_text(b"not a zip", "bad.docx")
        self.assertIn("bad.docx", str(raised.exception))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("word/other.xml", "<a/>")
        with self.assertRaises(ConflictError):
            inputs.extract_docx_text(buffer.getvalue(), "empty.docx")

    def fake_textutil(self, returncode, out):
        calls = []

        def run(argv, **kwargs):
            if argv[0] == inputs.TEXTUTIL:
                calls.append((argv, kwargs))
                return subprocess.CompletedProcess(argv, returncode, out, b"")
            return _real_run(argv, **kwargs)

        return calls, run

    def test_doc_conversion_uses_textutil_with_an_argv_array(self):
        self.git_init()
        calls, run = self.fake_textutil(0, b"converted text")
        with mock.patch.object(inputs.subprocess, "run", side_effect=run):
            result = self.run_intake({"briefing": [self.client_file("old.doc", b"bin")],
                                      "logo-reference": [self.client_file("l.png")]})
        argv, kwargs = calls[0]
        self.assertEqual(argv[:7], [inputs.TEXTUTIL, "-format", "doc", "-noload", "-convert", "txt", "-stdout"])
        self.assertFalse(kwargs["shell"])
        self.assertTrue(kwargs["timeout"])
        txt = (self.project / result["briefing"][0]).with_suffix(".txt")
        self.assertEqual(txt.read_text(), "converted text")

    def test_failed_doc_conversion_names_the_file(self):
        self.git_init()
        _, run = self.fake_textutil(1, b"")
        with mock.patch.object(inputs.subprocess, "run", side_effect=run):
            with self.assertRaises(ConflictError) as raised:
                self.run_intake({"briefing": [self.client_file("old.doc", b"bin")],
                                 "logo-reference": [self.client_file("l.png")]})
        self.assertIn("old.doc", str(raised.exception))


_real_run = subprocess.run


if __name__ == "__main__":
    unittest.main()
