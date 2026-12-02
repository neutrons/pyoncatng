import subprocess
import sys

import pytest

import pyoncatng
from pyoncatng import DEFAULT_SUMMARY_COLUMNS, by_pv, max_id, min_id, value_of_first
from pyoncatng.core.grouping import _as_group_key


def test_as_group_key_returns_a_string_as_is():
    assert _as_group_key("Sample A") == "Sample A"


@pytest.mark.parametrize("value", [None, ""])
def test_as_group_key_gives_the_empty_string_for_none_and_empty(value):
    assert _as_group_key(value) == ""


@pytest.mark.parametrize(("value", "expected"), [(1, "1"), (2.5, "2.5"), ((1, 2), "(1, 2)")])
def test_as_group_key_applies_str_to_other_values(value, expected):
    assert _as_group_key(value) == expected


def test_by_pv_returns_the_value_as_a_string():
    assert by_pv("Title")({"Title": "Sample A"}) == "Sample A"
    assert by_pv("Temperature")({"Temperature": 300}) == "300"


def test_by_pv_does_not_strip_whitespace():
    assert by_pv("Title")({"Title": " Sample A "}) == " Sample A "


def test_by_pv_gives_the_empty_string_for_none_and_empty():
    grouping_function = by_pv("Title")
    assert grouping_function({"Title": None}) == ""
    assert grouping_function({"Title": ""}) == ""


@pytest.mark.parametrize("pv", ["", 3, None])
def test_by_pv_rejects_an_invalid_name_when_called(pv):
    with pytest.raises(ValueError, match="pv must be a non-empty string"):
        by_pv(pv)


def test_by_pv_raises_key_error_for_a_missing_key():
    with pytest.raises(KeyError):
        by_pv("Title")({"ID": 1})


def test_by_pv_names_the_returned_function():
    assert by_pv("Title").__qualname__ == "by_pv('Title')"


def test_importing_the_package_does_not_load_nicegui_or_the_widgets():
    code = (
        "import sys, pyoncatng; from pyoncatng import by_pv; "
        "sys.exit('nicegui' in sys.modules or 'pyoncatng.widgets' in sys.modules)"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_run_id_helpers_still_import_from_the_widget_module():
    from pyoncatng.core import grouping
    from pyoncatng.widgets import rungroupfrozentable

    assert rungroupfrozentable.run_id is grouping.run_id
    assert rungroupfrozentable.DEFAULT_RUN_IDKEY is grouping.DEFAULT_RUN_IDKEY == "ID"


def test_importing_the_core_grouping_module_does_not_load_nicegui():
    code = "import sys, pyoncatng.core.grouping; sys.exit('nicegui' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


ROWS = ({"ID": "12", "Title": "B"}, {"ID": 9, "Title": "A"}, {"ID": 30, "Title": "C"})


def test_min_id_and_max_id_cast_run_ids_to_int():
    assert min_id()(ROWS) == 9
    assert max_id()(ROWS) == 30


def test_min_id_and_max_id_read_a_custom_key():
    rows = ({"Run": 5}, {"Run": "3"})
    assert min_id("Run")(rows) == 3
    assert max_id("Run")(rows) == 5


def test_value_of_first_returns_the_value_of_the_smallest_run_id():
    assert value_of_first("Title")(ROWS) == "A"


def test_value_of_first_raises_key_error_when_the_first_member_lacks_the_key():
    with pytest.raises(KeyError):
        value_of_first("Title")(({"ID": 1}, {"ID": 2, "Title": "B"}))


@pytest.mark.parametrize("key", ["", None, 3])
def test_value_of_first_rejects_a_bad_key(key):
    with pytest.raises(ValueError):
        value_of_first(key)


def test_helpers_record_the_run_idkey_they_read():
    assert min_id().run_idkey == max_id().run_idkey == value_of_first("Title").run_idkey == "ID"
    assert min_id("Run").run_idkey == "Run"


def test_default_summary_columns():
    assert [label for label, _ in DEFAULT_SUMMARY_COLUMNS] == ["First", "Last", "Size"]
    assert [function(ROWS) for _, function in DEFAULT_SUMMARY_COLUMNS] == [9, 30, 3]
    assert isinstance(DEFAULT_SUMMARY_COLUMNS, tuple)


def test_the_package_exports_the_summary_helpers():
    for name in ("DEFAULT_SUMMARY_COLUMNS", "min_id", "max_id", "value_of_first"):
        assert name in pyoncatng.__all__
