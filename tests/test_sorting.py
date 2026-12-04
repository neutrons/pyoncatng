"""Tests of the JavaScript comparators of ``pyoncatng.widgets.sorting``.

The comparators run in the browser, so each test runs the source under Node.js in a subprocess. It sorts with a stable
sort that negates the result of a descending sort, as AG Grid does, and the tests skip when ``node`` is not installed.
"""

import json
import shutil
import subprocess
from typing import Any, List

import pytest

from pyoncatng.widgets.sorting import NUMBER_COMPARATOR, TEXT_COMPARATOR

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

# Evaluates the comparator source as NiceGUI does, and sorts the values like AG Grid: the result of a descending sort
# is negated, and equal values keep their input order. The script prints the input indexes in sorted order. The value
# UNDEFINED, which JSON cannot hold, is given to the comparator as ``undefined``, as the grid does for a row without
# the column.
_SCRIPT = """
const request = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const comparator = new Function('return (' + request.source + ')')();
const sign = request.descending ? -1 : 1;
const revive = (value) => (value !== null && typeof value === 'object' && value.undefined ? undefined : value);
const sorted = request.values
  .map((value, index) => ({value: revive(value), index}))
  .sort((a, b) => {
    const result = comparator(a.value, b.value, null, null, request.descending) * sign;
    return result !== 0 ? result : a.index - b.index;
  })
  .map((entry) => entry.index);
console.log(JSON.stringify(sorted));
"""


UNDEFINED = {"undefined": True}


def sort_indexes(source: str, values: List[Any], *, descending: bool = False) -> List[int]:
    """Return the input indexes of ``values`` in the order that the comparator ``source`` gives, under Node.js."""
    request = json.dumps({"source": source, "values": values, "descending": descending})
    result = subprocess.run(["node", "-e", _SCRIPT], input=request, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def sort_with(source: str, values: List[Any], *, descending: bool = False) -> List[Any]:
    """Sort ``values`` with the comparator ``source`` under Node.js."""
    return [values[index] for index in sort_indexes(source, values, descending=descending)]


def test_number_comparator_sorts_by_value() -> None:
    values = [10, 9, 2.5, -1, 100]
    assert sort_with(NUMBER_COMPARATOR, values) == [-1, 2.5, 9, 10, 100]
    assert sort_with(NUMBER_COMPARATOR, values, descending=True) == [100, 10, 9, 2.5, -1]


@pytest.mark.parametrize("descending", [False, True])
def test_number_comparator_puts_blanks_last_in_both_directions(descending: bool) -> None:
    result = sort_with(NUMBER_COMPARATOR, [None, 3, "  ", 1, "", 2], descending=descending)
    assert result[:3] == ([3, 2, 1] if descending else [1, 2, 3])
    assert result[3:] == [None, "  ", ""]


def test_text_comparator_sorts_lexically_and_case_sensitively() -> None:
    assert sort_with(TEXT_COMPARATOR, ["9", "10", "a", "B"]) == ["10", "9", "B", "a"]
    assert sort_with(TEXT_COMPARATOR, ["9", "10", "a", "B"], descending=True) == ["a", "B", "9", "10"]


def test_text_comparator_sorts_false_before_true() -> None:
    assert sort_with(TEXT_COMPARATOR, [True, False, True]) == [False, True, True]
    assert sort_with(TEXT_COMPARATOR, [True, False, True], descending=True) == [True, True, False]


@pytest.mark.parametrize("descending", [False, True])
def test_text_comparator_puts_blanks_last_in_both_directions(descending: bool) -> None:
    result = sort_with(TEXT_COMPARATOR, ["b", None, " ", "a", ""], descending=descending)
    assert result[:2] == (["b", "a"] if descending else ["a", "b"])
    assert result[2:] == [None, " ", ""]


@pytest.mark.parametrize("source", [NUMBER_COMPARATOR, TEXT_COMPARATOR])
@pytest.mark.parametrize("descending", [False, True])
def test_equal_blanks_keep_the_input_order(source: str, descending: bool) -> None:
    values = ["", None, UNDEFINED, "   ", "\t", None]
    assert sort_with(source, values, descending=descending) == values


@pytest.mark.parametrize("source", [NUMBER_COMPARATOR, TEXT_COMPARATOR])
@pytest.mark.parametrize("descending", [False, True])
def test_undefined_is_blank_and_comes_last(source: str, descending: bool) -> None:
    result = sort_with(source, [UNDEFINED, 2, 1], descending=descending)
    assert result == ([2, 1, UNDEFINED] if descending else [1, 2, UNDEFINED])


@pytest.mark.parametrize(
    ("source", "values", "ascending", "descending"),
    [
        (TEXT_COMPARATOR, ["b", "a", "b"], [1, 0, 2], [0, 2, 1]),
        (NUMBER_COMPARATOR, [2, 1, 2], [1, 0, 2], [0, 2, 1]),
    ],
)
def test_equal_values_keep_the_input_order_in_both_directions(source, values, ascending, descending) -> None:
    assert sort_indexes(source, values) == ascending
    assert sort_indexes(source, values, descending=True) == descending


@pytest.mark.parametrize("source", [NUMBER_COMPARATOR, TEXT_COMPARATOR])
def test_source_is_one_function_expression(source: str) -> None:
    script = (
        f"const comparator = new Function('return (' + {json.dumps(source)} + ')')();\nconsole.log(typeof comparator);"
    )
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "function"
