"""Unit tests of the pure helpers of IPTSInput, which need no UI context."""

import pytest

from pyoncatng.widgets.iptsinput import IPTSInput


@pytest.mark.parametrize("text", ["1234", "IPTS-1234", "ipts-1234", "Ipts-1234", "  1234  ", "IPTS- 1234"])
def test_valid_text_gives_the_bare_number(text: str) -> None:
    assert IPTSInput.parse_ipts(text) == "1234"


@pytest.mark.parametrize("text", ["0038077", "IPTS-0038077", "ipts-  0038077"])
def test_leading_zeros_are_removed(text: str) -> None:
    assert IPTSInput.parse_ipts(text) == "38077"
    assert IPTSInput.normalize_ipts(text) == "IPTS-38077"


@pytest.mark.parametrize("text", ["1234", "IPTS-1234", "ipts-1234", "  1234  "])
def test_valid_text_normalizes_with_the_prefix(text: str) -> None:
    assert IPTSInput.normalize_ipts(text) == "IPTS-1234"


@pytest.mark.parametrize(
    "text",
    [None, "", "   ", "IPTS-", "ipts-   ", "abc", "IPTS-12x", "12 34", "-5", "1.5", "IPTS--5", "0", "000", "IPTS-0"],
)
def test_invalid_text_gives_none(text) -> None:
    assert IPTSInput.parse_ipts(text) is None
    assert IPTSInput.normalize_ipts(text) is None
