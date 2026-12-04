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
