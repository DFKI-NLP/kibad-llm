"""Unwrap extracted values and locate their evidence in source text."""

from collections.abc import Mapping
import re
from typing import Any


def is_metadata_wrapper(d: Mapping[str, Any], content_key: str) -> bool:
    """Recognize a content key with at least one accompanying metadata field.

    Args:
        d: Candidate wrapper.
        content_key: Key containing the extracted value.

    Returns:
        Whether the object has the shape of a metadata wrapper.
    """
    return content_key in d and len(d) >= 2


def strip_metadata(data: Any, *, content_key: str) -> Any:
    """Remove wrappers produced by `wrap_terminals_with_metadata`.

    A record with the content key and at least one other field is treated as a wrapper.
    Choose a distinct content key if ordinary records can also have that shape.

    Args:
        data: Parsed JSON with metadata wrappers.
        content_key: Key containing the extracted value.

    Returns:
        A copy with each wrapper replaced by its recursively unwrapped content.
    """

    def _strip(node: Any) -> Any:
        """Unwrap nested containers without changing the saved result."""
        if isinstance(node, list):
            return [_strip(x) for x in node]

        if isinstance(node, Mapping):
            # If this dict is a wrapper, discard metadata and recurse into the content.
            if is_metadata_wrapper(d=node, content_key=content_key):
                return _strip(node.get(content_key))

            # Otherwise recurse into all values.
            return {k: _strip(v) for k, v in node.items()}

        # scalars (str/int/float/bool/None)
        return node

    return _strip(data)


def _strip_wrapping_quotes(s: str) -> str:
    """Strip common wrapping quotes from the beginning and end of a string.

    Args:
        s: Text to strip wrapping quotes of.

    Returns:
        Text with the quotes stripped.
    """
    # Common quote pairs: ASCII, German/typographic, and apostrophe-like quotes
    quote_pairs = [
        ('"', '"'),
        ("'", "'"),
        ("`", "`"),
        ("“", "”"),
        ("„", "“"),
        ("„", "”"),
        ("‘", "’"),
        ("‚", "‘"),
        ("«", "»"),
        ("‹", "›"),
    ]

    s2 = s.strip()
    for left, right in quote_pairs:
        if len(s2) >= 2 and s2.startswith(left) and s2.endswith(right):
            return s2[1:-1].strip()
    return s2


def find_anchor_match_spans(text: str, anchor: str) -> list[tuple[int, int]]:
    """Find all character spans in `text` that match the given `anchor` string.
    The matching is whitespace-insensitive, meaning that any whitespace in the anchor
    can match any whitespace in the text (including different kinds of whitespace).

    Args:
        text: The original text to search within.
        anchor: The anchor string to search for.

    Returns:
        A list of (start_offset_in_text, end_offset_in_text) tuples for each match of the anchor.
    """

    # Preprocess anchor: strip wrapping quotes
    anchor = _strip_wrapping_quotes(anchor)

    # Guard: only search for non-empty string anchors.
    if not anchor:
        return []

    # Split the anchor on any whitespace. This lets us treat " " vs "\n" (or multiple spaces/tabs)
    # as equivalent when searching in the original text.
    # Example: "foo bar\nbaz" -> ["foo", "bar", "baz"]
    parts = re.split(r"\s+", anchor.strip())

    # If the anchor was only whitespace (or otherwise produced no meaningful parts), give up.
    if not parts or not any(parts):
        return []

    # Build a regex that matches the non-whitespace chunks in order, allowing *any* whitespace
    # between them in the text. We escape each chunk to avoid regex metacharacters being treated
    # specially (e.g., "." in the anchor should match a literal dot).
    # Example parts ["foo","bar"] -> pattern "foo\\s+bar"
    pattern = r"\s+".join(re.escape(p) for p in parts if p)

    # Find all non-overlapping matches of that pattern in the text and return their character spans.
    # Each span is (start_offset_in_text, end_offset_in_text).
    return [(m.start(), m.end()) for m in re.finditer(pattern, text)]
