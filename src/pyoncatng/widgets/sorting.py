"""JavaScript comparators that sort the columns of a table, with the blank cells last in both directions.

AG Grid calls a column comparator as ``comparator(valueA, valueB, nodeA, nodeB, isDescending)`` and negates the
result of a descending sort. A blank cell is ``null``, ``undefined``, or text without characters other than
whitespace. A blank cell is returned as larger than any other value for an ascending sort and as smaller for a
descending sort, so that it comes last once the grid has negated the result. Two blank cells compare as equal,
and the grid keeps their input order.

The comparators are Python strings, each holding one arrow-function expression. NiceGUI turns a column property
whose name starts with a colon, such as ``":comparator"``, into a function with ``new Function("return (" + source
+ ")")()``. Only ES2015 syntax is used, so that the same source runs under any Node.js in the tests.

A column sorts by numeric value only when every non-blank value that the grid receives is a number, and as text
otherwise. :func:`is_number_column` makes this decision.

A column of timestamps sorts by instant and is shown in the time zone of the browser. A timestamp is text of the form
``YYYY-MM-DDTHH:mm[:ss[.fraction]](Z|±HH:mm)``, and a column holds timestamps only when every non-blank value that
the grid receives is one. :func:`is_timestamp_column` makes this decision. ``TIMESTAMP_FORMATTER`` is the AG Grid
``valueFormatter`` that shows such a value as ``YYYY-MM-DD hh:mm AM/PM``, and ``TIMESTAMP_COMPARATOR`` sorts by instant.
Both read a value with one parser, so that every value that the detection accepts is formatted. A value that has the
form but is not a real date, such as ``2026-02-30T10:00:00Z``, is shown as written and sorted after the valid values,
like a blank. The row values themselves are never changed.
"""

import re
from typing import Any, Iterable

from nicegui.json import dumps, loads

_COMPARATOR_TEMPLATE = """(valueA, valueB, nodeA, nodeB, isDescending) => {
  const isBlank = (value) =>
    value === null || value === undefined || (typeof value === 'string' && value.trim() === '');
  const blankA = isBlank(valueA);
  const blankB = isBlank(valueB);
  if (blankA || blankB) {
    return blankA === blankB ? 0 : (blankA ? 1 : -1) * (isDescending ? -1 : 1);
  }
  @COMPARE@
}"""

# Compares two values that are not blank: numbers by value.
NUMBER_COMPARATOR = _COMPARATOR_TEMPLATE.replace("@COMPARE@", "return valueA - valueB;")

# Compares two values that are not blank: as text, by UTF-16 code unit, so "10" is before "9" and "B" before "a".
TEXT_COMPARATOR = _COMPARATOR_TEMPLATE.replace(
    "@COMPARE@",
    "const textA = String(valueA);\n"
    "  const textB = String(valueB);\n"
    "  return textA < textB ? -1 : (textA > textB ? 1 : 0);",
)

# A timestamp: date, ``T``, hour and minute, optional seconds with an optional fraction, and ``Z`` or an offset with a
# colon. The expression has no anchors and is valid in Python and in JavaScript, so that both read the same text. The
# digit classes are ASCII only, because ``\d`` of Python matches every Unicode digit.
TIMESTAMP_PATTERN = (
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]+))?)?(Z|[+-][0-9]{2}:[0-9]{2})"
)
_TIMESTAMP = re.compile(TIMESTAMP_PATTERN)

# Reads a timestamp and returns its instant in milliseconds, or ``NaN`` for a value that is not text, does not have the
# form, or is not a real date. ``Date.parse`` of V8 accepts a day that the month does not have and rolls it over, so the
# day is checked here. The fraction is cut or padded to 3 digits, because ``Date.parse`` guarantees only milliseconds.
_PARSE_INSTANT = """(value) => {
    if (typeof value !== 'string') {
      return NaN;
    }
    const match = /^(?:@PATTERN@)$/.exec(value);
    if (match === null) {
      return NaN;
    }
    const seconds = match[6] === undefined ? '' : ':' + match[6];
    const fraction = match[7] === undefined ? '' : '.' + (match[7] + '00').slice(0, 3);
    const instant = Date.parse(
      match[1] + '-' + match[2] + '-' + match[3] + 'T' + match[4] + ':' + match[5] + seconds + fraction + match[8]
    );
    const day = new Date(0);
    day.setUTCFullYear(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
    return Number.isNaN(instant) || Number(match[4]) > 23 || day.getUTCDate() !== Number(match[3]) ? NaN : instant;
  }""".replace("@PATTERN@", TIMESTAMP_PATTERN)

# The valueFormatter of a timestamp column: ``YYYY-MM-DD hh:mm AM/PM`` in the time zone of the browser, without seconds.
# Blank values give no text, and any other value that is not a real timestamp is shown as written.
TIMESTAMP_FORMATTER = """(params) => {
  const parse = @PARSE@;
  const value = params.value;
  if (value === null || value === undefined) {
    return '';
  }
  const instant = parse(value);
  if (Number.isNaN(instant)) {
    return String(value);
  }
  const date = new Date(instant);
  const pad = (number) => ('0' + number).slice(-2);
  const hours = date.getHours();
  return ('0000' + date.getFullYear()).slice(-4) + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' '
    + pad(hours % 12 || 12) + ':' + pad(date.getMinutes()) + ' ' + (hours < 12 ? 'AM' : 'PM');
}""".replace("@PARSE@", _PARSE_INSTANT)

# Compares two values by instant. A value that is blank or not a real date counts as blank, so it comes last in both
# directions. Instants that are equal to the millisecond compare as equal, and the grid keeps their input order.
TIMESTAMP_COMPARATOR = """(valueA, valueB, nodeA, nodeB, isDescending) => {
  const parse = @PARSE@;
  const compareInstants = @NUMBER@;
  const instantOf = (value) => {
    const instant = parse(value);
    return Number.isNaN(instant) ? null : instant;
  };
  return compareInstants(instantOf(valueA), instantOf(valueB), nodeA, nodeB, isDescending);
}""".replace("@PARSE@", _PARSE_INSTANT).replace("@NUMBER@", NUMBER_COMPARATOR)


# The characters that ``String.prototype.trim`` of JavaScript removes. Python's ``str.strip`` removes a different set,
# for example the control characters from U+001C to U+001F, and the two must agree on which text is blank.
_JAVASCRIPT_WHITESPACE = re.compile("[\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]*")


def _is_blank(value: Any) -> bool:
    """Tell whether a value that the grid received is blank: ``None``, or text with only whitespace."""
    return value is None or (isinstance(value, str) and _JAVASCRIPT_WHITESPACE.fullmatch(value) is not None)


def is_number_column(values: Iterable[Any]) -> bool:
    """Tell whether a column sorts by numeric value.

    The values are serialized and read back with the JSON functions of NiceGUI, so the decision is made on the values
    as the grid receives them: ``numpy.int64`` and ``Decimal`` arrive as numbers, while ``NaN`` and infinite values
    arrive as ``None``. A column is numeric when it has at least one non-blank value and every non-blank value is an
    ``int`` or a ``float`` that is not a ``bool``. A column with only blank values is text. So is a column whose values
    cannot be serialized, although the grid could not display such values at all.

    Parameters
    ----------
    values : Iterable
        The value of the column in each row, ``None`` for a row without the column.
    """
    try:
        received = loads(dumps(list(values)))
    except (TypeError, ValueError):
        return False
    present = [value for value in received if not _is_blank(value)]
    return bool(present) and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in present)


def is_timestamp_column(values: Iterable[Any]) -> bool:
    """Tell whether a column holds timestamps, so that it is shown in local time and sorts by instant.

    The values are serialized and read back with the JSON functions of NiceGUI, as :func:`is_number_column` does, so
    the decision is made on the values as the grid receives them. A ``datetime`` with a time zone arrives as text with
    an offset and counts, while a ``datetime`` without one arrives without an offset and does not. A column holds
    timestamps when it has at least one non-blank value and every non-blank value is text of the form
    ``YYYY-MM-DDTHH:mm[:ss[.fraction]](Z|±HH:mm)``. A value of that form counts even when it is not a real date. A
    column with only blank values is not a column of timestamps. Neither is a column whose values cannot be
    serialized.

    Parameters
    ----------
    values : Iterable
        The value of the column in each row, ``None`` for a row without the column.
    """
    try:
        received = loads(dumps(list(values)))
    except (TypeError, ValueError):
        return False
    present = [value for value in received if not _is_blank(value)]
    return bool(present) and all(isinstance(value, str) and _TIMESTAMP.fullmatch(value) for value in present)
