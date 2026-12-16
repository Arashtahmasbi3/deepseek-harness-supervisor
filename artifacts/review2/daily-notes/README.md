# Daily Notes

A small, dependency-free Python module for adding, listing, and deleting
notes in a Markdown file.

## Files

- `notes.py` — the `add_note`, `list_notes`, and `delete_note` functions.
- `test_notes.py` — `unittest` tests for all three functions.
- `README.md` — this documentation.

## Usage

```python
from notes import add_note, delete_note, list_notes

add_note("Buy milk")
add_note("Call the dentist tomorrow")
print(list_notes())
# ['Buy milk', 'Call the dentist tomorrow']

delete_note("Buy milk")
print(list_notes())
# ['Call the dentist tomorrow']
```

All three functions accept an optional `path` argument, which defaults to
`notes.md` in the current working directory.

## Behavior

- `add_note(text, path='notes.md')` appends a note to `path`, creating the
  file if it does not exist. The parent directory must already exist.
- `add_note` removes leading and trailing whitespace from its `text`
  argument. An empty or whitespace-only value raises `ValueError`; a
  non-string raises `TypeError`.
- Notes are stored as Markdown list items, oldest first:

  ```markdown
  - Buy milk
  - Finish the report
  ```

  Extra lines in a note are indented under the same list item, and
  `list_notes` returns them with their line breaks intact.
- `list_notes(path='notes.md')` returns a list of note strings, oldest
  first. It returns an empty list when `path` does not exist and does not
  create the file.
- `delete_note(text, path='notes.md')` removes the first exact matching
  note and reports whether a note was removed. Its full contract is below.
- Files are read and written as UTF-8. Only Markdown list entries (lines
  starting with `- `) are managed by `list_notes` and `delete_note`; other
  text in the file is ignored and preserved.

## `delete_note` contract

- `text` is stripped of leading and trailing whitespace and must then match
  a note exactly; substrings and case differences do not match. An empty or
  whitespace-only `text` raises `ValueError`, and a non-string raises
  `TypeError`. Validation happens before the file is accessed.
- Only the first matching list item and its indented continuation lines are
  removed. Remaining notes keep their order, other file content is
  preserved, and duplicate copies after the first match remain. Deleting a
  unique note twice returns `True` and then `False`. With duplicates, each
  call removes at most one copy and returns `False` once none remains.
- Inside the current working directory, it returns `True` when a note is
  removed and `False` for a missing file, a missing note, or an empty file.
  A missing file is not created, and when no note is removed an existing file
  is left unchanged.
- If `path` is an existing directory inside the current working directory,
  opening it raises an `OSError` (for example `IsADirectoryError` or
  `PermissionError`), and that error is not swallowed.
- `path` is a caller-supplied filesystem path, but `delete_note` confines it
  to the current working directory. It resolves `path` (including symlinks)
  and requires the resolved path to be the current working directory or a
  descendant. A resolved path outside that directory raises `ValueError`
  before anything is opened, whether or not the target exists. An existing
  outside file is left untouched, and a missing outside path is not created.
  The current working directory is the only root used for this check; callers
  or the Supervisor remain responsible for choosing an appropriate working
  directory and any stricter confinement.
- This confinement applies only to `delete_note`; `add_note` and
  `list_notes` are unchanged.

## Running the tests

```powershell
python -B -m unittest -v test_notes.py
```

The `-B` flag prevents Python from writing `__pycache__` files.
