"""Deterministic contract probe for step 1 (run from the workspace)."""

import os
import sys

sys.path.insert(0, os.getcwd())

import textstats  # noqa: E402

for name in ("tokenize", "word_counts", "top_words", "stats"):
    assert hasattr(textstats, name), f"missing function {name}"

tokens = textstats.tokenize("سلام دنیا! Hello, world 42.")
assert [t.lower() for t in tokens] == ["سلام", "دنیا", "hello", "world", "42"], tokens

counts = textstats.word_counts("سلام دنیا سلام")
assert counts["سلام"] == 2, counts

top = textstats.top_words("a b b c c c", 2)
assert top == [("c", 3), ("b", 2)], top

info = textstats.stats("یک دو سه. چهار پنج!")
assert info["words"] == 5, info
assert info["sentences"] == 2, info
assert 2 <= float(info["avg_word_length"]) <= 4, info

print("probe ok: tokenize/word_counts/top_words/stats match the contract")
