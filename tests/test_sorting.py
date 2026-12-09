"""Tests of the JavaScript comparators of ``pyoncatng.widgets.sorting``.

The comparators run in the browser, so each test runs the source under Node.js in a subprocess. It sorts with a stable
sort that negates the result of a descending sort, as AG Grid does, and the tests skip when ``node`` is not installed.
"""

import json
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

import pytest

from pyoncatng.widgets.sorting import (
    NUMBER_COMPARATOR,
    TEXT_COMPARATOR,
    TIMESTAMP_COMPARATOR,
    TIMESTAMP_FORMATTER,
    is_timestamp_column,
)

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


# The time zone of the worked examples. The browser shows a timestamp in its own time zone, so the tests fix it.
VIEWER_ZONE = {**os.environ, "TZ": "America/New_York"}


def sort_indexes(source: str, values: List[Any], *, descending: bool = False, env: Optional[dict] = None) -> List[int]:
    """Return the input indexes of ``values`` in the order that the comparator ``source`` gives, under Node.js."""
    request = json.dumps({"source": source, "values": values, "descending": descending})
    result = subprocess.run(["node", "-e", _SCRIPT], input=request, capture_output=True, text=True, check=True, env=env)
    return json.loads(result.stdout)


def sort_with(source: str, values: List[Any], *, descending: bool = False, env: Optional[dict] = None) -> List[Any]:
    """Sort ``values`` with the comparator ``source`` under Node.js."""
    return [values[index] for index in sort_indexes(source, values, descending=descending, env=env)]


def format_with(values: List[Any]) -> List[str]:
    """Return the text that ``TIMESTAMP_FORMATTER`` gives for each of ``values``, under Node.js in ``VIEWER_ZONE``."""
    script = (
        f"const formatter = new Function('return (' + {json.dumps(TIMESTAMP_FORMATTER)} + ')')();\n"
        "const values = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n"
        "console.log(JSON.stringify(values.map((value) => formatter({value}))));"
    )
    result = subprocess.run(
        ["node", "-e", script], input=json.dumps(values), capture_output=True, text=True, check=True, env=VIEWER_ZONE
    )
    return json.loads(result.stdout)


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


@pytest.mark.parametrize("source", [NUMBER_COMPARATOR, TEXT_COMPARATOR, TIMESTAMP_COMPARATOR, TIMESTAMP_FORMATTER])
def test_source_is_one_function_expression(source: str) -> None:
    script = (
        f"const comparator = new Function('return (' + {json.dumps(source)} + ')')();\nconsole.log(typeof comparator);"
    )
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "function"


# The worked examples of the issue, for a viewer in America/New_York (EST is UTC-5 and EDT is UTC-4).
WORKED_EXAMPLES = [
    (
        "2026-10-18T12:30:47.880349123-05:00",
        "2026-10-18 01:30 PM",
    ),  # a fraction of 9 digits, other offset than the zone
    ("2026-10-18T17:30:00Z", "2026-10-18 01:30 PM"),
    ("2026-01-15T05:00:00Z", "2026-01-15 12:00 AM"),  # midnight
    ("2026-01-15T17:00:00Z", "2026-01-15 12:00 PM"),  # noon
    ("2026-01-16T03:30:00Z", "2026-01-15 10:30 PM"),  # the date moves back one day
    ("2026-01-15T12:00:00-05:00", "2026-01-15 12:00 PM"),  # the winter offset of the zone
    ("2026-07-15T12:00:00-04:00", "2026-07-15 12:00 PM"),  # the summer offset of the zone
    ("2026-07-15T12:00:00-05:00", "2026-07-15 01:00 PM"),  # the winter offset, in summer
    ("2026-11-01T05:30:00Z", "2026-11-01 01:30 AM"),  # the hour that occurs twice, first time
    ("2026-11-01T06:30:00Z", "2026-11-01 01:30 AM"),  # the hour that occurs twice, second time
    ("2026-03-08T07:30:00Z", "2026-03-08 03:30 AM"),  # the hour that is skipped
    ("2026-01-15T17:00-05:00", "2026-01-15 05:00 PM"),  # no seconds
    ("2026-01-15T17:00:00.5Z", "2026-01-15 12:00 PM"),  # a fraction of 1 digit
]


@pytest.mark.parametrize(("value", "text"), WORKED_EXAMPLES)
def test_timestamp_formatter_shows_the_local_time(value: str, text: str) -> None:
    assert format_with([value]) == [text]


def test_timestamp_formatter_shows_other_values_as_written() -> None:
    values = ["2026-02-30T10:00:00Z", "2026-01-15T24:00:00Z", "2026-13-01T10:00:00Z", "", "  ", "text", 5, True]
    assert format_with(values) == [
        "2026-02-30T10:00:00Z",
        "2026-01-15T24:00:00Z",
        "2026-13-01T10:00:00Z",
        "",
        "  ",
        "text",
        "5",
        "true",
    ]
    assert format_with([None]) == [""]


@pytest.mark.parametrize("descending", [False, True])
def test_timestamp_comparator_sorts_by_instant_not_by_text(descending: bool) -> None:
    # The first is 17:00Z and the second is 16:30Z, so the second is earlier although its text is later.
    values = ["2026-07-15T12:00:00-05:00", "2026-07-15T12:30:00-04:00"]
    assert sort_with(TIMESTAMP_COMPARATOR, values, descending=descending) == (values if descending else values[::-1])


@pytest.mark.parametrize("descending", [False, True])
def test_timestamp_comparator_puts_blanks_and_invalid_dates_last_in_both_directions(descending: bool) -> None:
    result = sort_with(
        TIMESTAMP_COMPARATOR,
        ["2026-02-30T10:00:00Z", "2026-01-15T17:00:00Z", None, "2026-01-14T17:00:00Z", " "],
        descending=descending,
    )
    assert result[:2] == (
        ["2026-01-15T17:00:00Z", "2026-01-14T17:00:00Z"]
        if descending
        else ["2026-01-14T17:00:00Z", "2026-01-15T17:00:00Z"]
    )
    assert result[2:] == ["2026-02-30T10:00:00Z", None, " "]


@pytest.mark.parametrize("descending", [False, True])
def test_timestamp_comparator_keeps_the_input_order_of_values_less_than_a_millisecond_apart(descending: bool) -> None:
    values = ["2026-01-15T17:00:00.000912345Z", "2026-01-15T17:00:00.000349123Z", "2026-01-15T17:00:00.0001Z"]
    assert sort_indexes(TIMESTAMP_COMPARATOR, values, descending=descending) == [0, 1, 2]


@pytest.mark.parametrize("value", [value for value, _ in WORKED_EXAMPLES])
def test_a_worked_example_is_a_timestamp(value: str) -> None:
    assert is_timestamp_column([value])


@pytest.mark.parametrize(
    "values",
    [
        ["2026-01-15T17:00:00Z", None, "", "  "],
        ["2026-02-30T10:00:00Z"],
        [
            datetime(2026, 1, 15, 12, tzinfo=timezone(timedelta(hours=-5))),
            datetime(2026, 1, 15, 12, tzinfo=timezone.utc),
        ],
    ],
)
def test_is_timestamp_column_accepts_values_that_have_the_form(values: list) -> None:
    assert is_timestamp_column(values)


@pytest.mark.parametrize(
    "values",
    [
        [],
        [None, "", "  "],
        ["2026-01-15T17:00:00Z", "2026-01-15 17:00"],
        ["2026-01-15 17:00:00-05:00"],
        ["2026-01-15T17:00:00-0500"],
        ["2026-01-15T17:00:00-05"],
        ["2026-01-15T17:00:00z"],
        ["2026-01-15"],
        ["2026-01-15T17:00:00"],
        [datetime(2026, 1, 15, 12)],
        ["２０２６-01-15T17:00:00Z"],
        ["2026-01-15T17:00:00Z\n"],
        [1, 2],
        [True],
    ],
)
def test_is_timestamp_column_rejects_other_columns(values: list) -> None:
    assert not is_timestamp_column(values)
