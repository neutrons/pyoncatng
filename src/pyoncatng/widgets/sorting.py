"""JavaScript comparators that sort the columns of a table, with the blank cells last in both directions.

AG Grid calls a column comparator as ``comparator(valueA, valueB, nodeA, nodeB, isDescending)`` and negates the
result of a descending sort. A blank cell is ``null``, ``undefined``, or text without characters other than
whitespace. A blank cell is returned as larger than any other value for an ascending sort and as smaller for a
descending sort, so that it comes last once the grid has negated the result. Two blank cells compare as equal,
and the grid keeps their input order.

The comparators are Python strings, each holding one arrow-function expression. NiceGUI turns a column property
whose name starts with a colon, such as ``":comparator"``, into a function with ``new Function("return (" + source
+ ")")()``. Only ES2015 syntax is used, so that the same source runs under any Node.js in the tests.
"""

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
