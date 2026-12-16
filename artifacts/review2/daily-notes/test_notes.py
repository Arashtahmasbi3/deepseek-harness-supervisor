"""Tests for the daily notes module."""

import os
from pathlib import Path
import tempfile
import unittest

from notes import add_note, delete_note, list_notes


class NotesTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp_dir.cleanup)
        self.notes_path = Path(self.temp_dir.name) / "notes.md"

    def test_add_note_creates_file_and_list_notes_reads_it(self):
        self.assertFalse(self.notes_path.exists())

        add_note("Buy milk", path=self.notes_path)

        self.assertTrue(self.notes_path.is_file())
        self.assertEqual(list_notes(path=self.notes_path), ["Buy milk"])

    def test_notes_are_listed_in_insertion_order(self):
        add_note("First", path=self.notes_path)
        add_note("Second", path=self.notes_path)
        add_note("Third", path=self.notes_path)

        self.assertEqual(
            list_notes(path=self.notes_path),
            ["First", "Second", "Third"],
        )

    def test_list_notes_returns_empty_list_for_missing_file(self):
        missing = Path(self.temp_dir.name) / "missing.md"

        self.assertEqual(list_notes(path=missing), [])
        self.assertFalse(missing.exists())

    def test_add_note_trims_surrounding_whitespace(self):
        add_note("  padded note \n", path=self.notes_path)

        self.assertEqual(list_notes(path=self.notes_path), ["padded note"])

    def test_multiline_note_round_trips(self):
        add_note("First line\nSecond line\n\nFourth line", path=self.notes_path)

        self.assertEqual(
            list_notes(path=self.notes_path),
            ["First line\nSecond line\n\nFourth line"],
        )

    def test_empty_note_is_rejected_without_creating_file(self):
        for value in ("", "   ", "\n\t"):
            with self.subTest(value=repr(value)):
                with self.assertRaises(ValueError):
                    add_note(value, path=self.notes_path)

        self.assertFalse(self.notes_path.exists())

    def test_non_string_note_is_rejected(self):
        with self.assertRaises(TypeError):
            add_note(123, path=self.notes_path)

        self.assertFalse(self.notes_path.exists())

    def test_delete_note_removes_matching_note_and_preserves_order(self):
        add_note("First", path=self.notes_path)
        add_note("Second", path=self.notes_path)
        add_note("Third", path=self.notes_path)

        self.assertTrue(delete_note("  Second  ", path=self.notes_path))
        self.assertEqual(
            list_notes(path=self.notes_path),
            ["First", "Third"],
        )

    def test_delete_note_requires_an_exact_match(self):
        add_note("Buy milk", path=self.notes_path)

        for value in ("Buy", "buy milk", "Buy milk extra"):
            with self.subTest(value=value):
                self.assertFalse(delete_note(value, path=self.notes_path))

        self.assertEqual(list_notes(path=self.notes_path), ["Buy milk"])

    def test_delete_note_removes_only_the_first_duplicate(self):
        add_note("Repeat", path=self.notes_path)
        add_note("Keep", path=self.notes_path)
        add_note("Repeat", path=self.notes_path)

        self.assertTrue(delete_note("Repeat", path=self.notes_path))
        self.assertEqual(
            list_notes(path=self.notes_path),
            ["Keep", "Repeat"],
        )

    def test_delete_note_second_delete_returns_false(self):
        add_note("Once", path=self.notes_path)
        add_note("Other", path=self.notes_path)

        self.assertTrue(delete_note("Once", path=self.notes_path))
        self.assertFalse(delete_note("Once", path=self.notes_path))
        self.assertEqual(list_notes(path=self.notes_path), ["Other"])

    def test_delete_note_removes_multiline_note_and_preserves_other_content(self):
        self.notes_path.write_text(
            "# Journal\n\n- Keep me\n  with detail\nnot a note\n",
            encoding="utf-8",
        )

        self.assertTrue(
            delete_note("Keep me\nwith detail", path=self.notes_path)
        )

        self.assertEqual(
            self.notes_path.read_text(encoding="utf-8"),
            "# Journal\n\nnot a note\n",
        )

    def test_delete_note_returns_false_when_note_or_file_is_missing(self):
        self.assertFalse(delete_note("Missing", path=self.notes_path))
        self.assertFalse(self.notes_path.exists())

        add_note("Keep", path=self.notes_path)
        original_content = self.notes_path.read_bytes()
        self.assertFalse(delete_note("Missing", path=self.notes_path))
        self.assertEqual(self.notes_path.read_bytes(), original_content)
        self.assertEqual(list_notes(path=self.notes_path), ["Keep"])

    def test_delete_note_returns_false_for_empty_file(self):
        self.notes_path.write_text("", encoding="utf-8")

        self.assertFalse(delete_note("Anything", path=self.notes_path))
        self.assertEqual(self.notes_path.read_bytes(), b"")

    def test_delete_note_raises_os_error_for_directory_path(self):
        directory = Path(self.temp_dir.name) / "notes-dir"
        directory.mkdir()

        with self.assertRaises(OSError):
            delete_note("Anything", path=directory)

    def test_delete_note_rejects_existing_outside_path_without_changing_it(self):
        with tempfile.TemporaryDirectory() as outside_directory:
            outside_path = Path(outside_directory) / "notes.md"
            if outside_path.resolve().is_relative_to(Path.cwd().resolve()):
                self.skipTest("system temporary directory is inside the workspace")

            original_content = b"- Remove me\n- Keep me\n"
            outside_path.write_bytes(original_content)

            with self.assertRaises(ValueError):
                delete_note("Remove me", path=outside_path)

            self.assertEqual(outside_path.read_bytes(), original_content)

    def test_delete_note_rejects_missing_outside_path_without_creating_it(self):
        with tempfile.TemporaryDirectory() as outside_directory:
            outside_path = Path(outside_directory) / "missing.md"
            if outside_path.resolve().is_relative_to(Path.cwd().resolve()):
                self.skipTest("system temporary directory is inside the workspace")

            self.assertFalse(outside_path.exists())

            with self.assertRaises(ValueError):
                delete_note("Missing", path=outside_path)

            self.assertFalse(outside_path.exists())

    def test_delete_note_rejects_empty_and_non_string_text(self):
        for value in ("", "   ", "\n\t"):
            with self.subTest(value=repr(value)):
                with self.assertRaises(ValueError):
                    delete_note(value, path=self.notes_path)

        with self.assertRaises(TypeError):
            delete_note(123, path=self.notes_path)

        self.assertFalse(self.notes_path.exists())

    def test_delete_note_uses_default_path(self):
        previous_directory = Path.cwd()
        try:
            os.chdir(self.temp_dir.name)
            add_note("First")
            add_note("Second")

            self.assertTrue(delete_note("First"))
            self.assertEqual(list_notes(), ["Second"])
        finally:
            os.chdir(previous_directory)

    def test_default_path_is_used(self):
        previous_directory = Path.cwd()
        try:
            os.chdir(self.temp_dir.name)
            add_note("Default location")

            self.assertTrue(Path("notes.md").is_file())
            self.assertEqual(list_notes(), ["Default location"])
        finally:
            os.chdir(previous_directory)


if __name__ == "__main__":
    unittest.main()
