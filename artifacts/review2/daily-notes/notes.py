"""Simple Markdown-backed storage for short notes."""

from pathlib import Path


def add_note(text, path="notes.md"):
    """Append a note to the Markdown file at *path*.

    Each note is stored as a Markdown list item. Any additional lines in the
    note are indented so they remain part of the same item. Leading and
    trailing whitespace is removed. The parent directory of *path* must exist.

    Args:
        text: The note to add. It must be a non-empty string.
        path: Destination file. Defaults to ``notes.md``.

    Raises:
        TypeError: If *text* is not a string.
        ValueError: If *text* is empty or contains only whitespace.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    note = text.strip()
    if not note:
        raise ValueError("text must not be empty")

    target = Path(path)
    lines = note.splitlines()
    entry = f"- {lines[0]}"
    if len(lines) > 1:
        entry += "".join(f"\n  {line}" for line in lines[1:])

    # Keep the new entry separated from a previous final line that lacks one.
    prefix = ""
    if target.exists() and target.stat().st_size > 0:
        if not target.read_text(encoding="utf-8").endswith("\n"):
            prefix = "\n"

    with target.open("a", encoding="utf-8", newline="") as handle:
        handle.write(prefix + entry + "\n")


def list_notes(path="notes.md"):
    """Return all notes from *path* in the order they were added.

    A missing file is treated as a notebook with no notes. Each returned
    string is the note text without its Markdown list marker. Multi-line
    notes retain their line breaks.

    Args:
        path: Source file. Defaults to ``notes.md``.

    Returns:
        A list of note strings, oldest first.
    """
    target = Path(path)
    try:
        content = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []

    notes = []
    current = None
    for line in content.splitlines():
        if line.startswith("- "):
            current = [line[2:]]
            notes.append(current)
        elif line.startswith("  ") and current is not None:
            current.append(line[2:])

    return ["\n".join(note).rstrip() for note in notes]


def delete_note(text, path="notes.md"):
    """Remove the first note that exactly matches *text*.

    Leading and trailing whitespace is stripped from *text* before matching.
    Only the matching Markdown list item and its indented continuation lines
    are removed; all other file content is preserved. If *path* is missing or
    has no matching note, the file is left unchanged.

    *path* must resolve to the current working directory or one of its
    descendants. Paths that resolve outside that directory are rejected with
    ``ValueError`` before they are opened, whether or not they exist.

    Args:
        text: The note to remove. It must be a non-empty string.
        path: Source file. Defaults to ``notes.md``.

    Returns:
        ``True`` if a note was removed, otherwise ``False``.

    Raises:
        TypeError: If *text* is not a string.
        ValueError: If *text* is empty or contains only whitespace, or if
            *path* resolves outside the current working directory.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    note = text.strip()
    if not note:
        raise ValueError("text must not be empty")

    target = Path(path)
    resolved_cwd = Path.cwd().resolve()
    if not target.resolve(strict=False).is_relative_to(resolved_cwd):
        raise ValueError("path must be within the current working directory")

    try:
        with target.open("r", encoding="utf-8", newline="") as handle:
            lines = handle.readlines()
    except FileNotFoundError:
        return False

    blocks = []
    current_lines = None
    current_indexes = []
    for index, raw_line in enumerate(lines):
        line = raw_line.rstrip("\r\n")
        if line.startswith("- "):
            if current_lines is not None:
                blocks.append((current_indexes, current_lines))
            current_indexes = [index]
            current_lines = [line[2:]]
        elif line.startswith("  ") and current_lines is not None:
            current_indexes.append(index)
            current_lines.append(line[2:])
    if current_lines is not None:
        blocks.append((current_indexes, current_lines))

    for indexes, note_lines in blocks:
        if "\n".join(note_lines).rstrip() == note:
            removed = set(indexes)
            remaining = "".join(
                line for index, line in enumerate(lines) if index not in removed
            )
            with target.open("w", encoding="utf-8", newline="") as handle:
                handle.write(remaining)
            return True

    return False
