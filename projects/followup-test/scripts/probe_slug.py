"""Contract probe for slugify (run from the workspace)."""

import os
import sys

sys.path.insert(0, os.getcwd())

from slug import slugify  # noqa: E402

cases = {
    "Hello World": "hello-world",
    "  Hello, World!  ": "hello-world",
    "A B   C": "a-b-c",
}
for source, expected in cases.items():
    got = slugify(source)
    assert got == expected, f"slugify({source!r}) -> {got!r}, expected {expected!r}"

print("probe ok: slugify matches the contract")
