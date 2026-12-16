"""Tests for the daily notes module."""

import os
from pathlib import Path
import tempfile
import unittest

from notes import add_note, delete_note, list_notes


class NotesTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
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

    def test_delete_note_removes_only_the_first_duplicate(self):
        add_note("Repeat", path=self.notes_path)
        add_note("Keep", path=self.notes_path)
        add_note("Repeat", path=self.notes_path)

        self.assertTrue(delete_note("Repeat", path=self.notes_path))
        self.assertEqual(
            list_notes(path=self.notes_path),
            ["Keep", "Repeat"],
        )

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
        self.assertFalse(delete_note("Missing", path=self.notes_path))
        self.assertEqual(list_notes(path=self.notes_path), ["Keep"])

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
