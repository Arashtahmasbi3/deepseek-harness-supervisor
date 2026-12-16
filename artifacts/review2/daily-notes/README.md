# Daily Notes

A small, dependency-free Python module for adding notes to a Markdown file
and reading them back.

## Files

- `notes.py` — the `add_note` and `list_notes` functions.
- `test_notes.py` — `unittest` tests for both functions.
- `README.md` — this documentation.

## Usage

```python
from notes import add_note, list_notes

add_note("Buy milk")
add_note("Call the dentist tomorrow")

print(list_notes())
# ['Buy milk', 'Call the dentist tomorrow']
```

Both functions accept an optional `path` argument, which defaults to
`notes.md` in the current working directory.

## Behavior

- `add_note(text, path='notes.md')` appends a note to `path`, creating the
  file if it does not exist. The parent directory must already exist.
- Leading and trailing whitespace is removed from a note. A note that is
  empty or only whitespace raises `ValueError`; a non-string raises
  `TypeError`.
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
- Files are read and written as UTF-8. Only entries added with `add_note`
  (Markdown lines starting with `- `) are returned by `list_notes`; other
  text in the file is ignored.

## Running the tests

```powershell
python -B -m unittest -v test_notes.py
```

The `-B` flag prevents Python from writing `__pycache__` files.
