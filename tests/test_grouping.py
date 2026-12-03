import functools
import subprocess
import sys
from types import MappingProxyType

import pytest

import pyoncatng
from pyoncatng import DEFAULT_SUMMARY_COLUMNS, by_pv, max_id, min_id, value_of_first
from pyoncatng.core.grouping import guard_grouping_function

LOGGER = "PYONCATNG"


def test_by_pv_returns_the_value_with_its_type():
    assert by_pv("Title")({"Title": "Sample A"}) == "Sample A"
    value = by_pv("Temperature")({"Temperature": 300})
    assert value == 300
    assert isinstance(value, int)
    assert by_pv("Ratio")({"Ratio": 2.5}) == 2.5


def test_by_pv_does_not_strip_whitespace():
    assert by_pv("Title")({"Title": " Sample A "}) == " Sample A "


def test_by_pv_keeps_none_and_the_empty_string_apart():
    grouping_function = by_pv("Title")
    assert grouping_function({"Title": None}) is None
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


@pytest.mark.parametrize(
    "value",
    [(1, 2), [1, 2], {"a": 1}, {1, 2}, b"ab", frozenset({1}), MappingProxyType({"a": 1})],
)
def test_the_guard_replaces_a_non_text_iterable_with_none_and_logs_it(value, caplog):
    guarded = guard_grouping_function(lambda _row: value)
    with caplog.at_level("ERROR", logger=LOGGER):
        assert guarded({}) is None
    assert len(caplog.records) == 1
    assert repr(value) in caplog.records[0].getMessage()
    assert "<lambda>" in caplog.records[0].getMessage()


@pytest.mark.parametrize("value", ["text", "", 1, 2.5, True, None, float("nan"), float("inf")])
def test_the_guard_passes_text_and_scalars_without_a_record(value, caplog):
    guarded = guard_grouping_function(lambda _row: value)
    with caplog.at_level("ERROR", logger=LOGGER):
        result = guarded({})
    assert result is value or result != result
    assert caplog.records == []


def test_the_guard_replaces_an_unhashable_object_with_none_and_logs_it(caplog):
    class Unhashable:
        __hash__ = None

    guarded = guard_grouping_function(lambda _row: Unhashable())
    with caplog.at_level("ERROR", logger=LOGGER):
        assert guarded({}) is None
    assert len(caplog.records) == 1
    assert "an unhashable value" in caplog.records[0].getMessage()


def test_the_guard_cuts_a_long_value_to_80_characters(caplog):
    guarded = guard_grouping_function(lambda _row: ["x" * 200])
    with caplog.at_level("ERROR", logger=LOGGER):
        guarded({})
    value_text = caplog.records[0].args[1]
    assert len(value_text) == 80
    assert value_text.endswith("...")


def test_the_guard_keeps_the_qualified_name():
    def grouping_function(_row):
        return 1

    assert guard_grouping_function(grouping_function).__qualname__ == grouping_function.__qualname__


def test_the_guard_names_a_partial_by_its_repr(caplog):
    partial = functools.partial(lambda _row, value: value, value=[1])
    with caplog.at_level("ERROR", logger=LOGGER):
        guard_grouping_function(partial)({})
    assert repr(partial) in caplog.records[0].getMessage()


def test_applying_the_guard_twice_returns_the_same_function_and_logs_once(caplog):
    guarded = guard_grouping_function(lambda _row: [1])
    assert guard_grouping_function(guarded) is guarded
    with caplog.at_level("ERROR", logger=LOGGER):
        guard_grouping_function(guarded)({})
    assert len(caplog.records) == 1


def test_a_wrapper_made_with_functools_wraps_around_a_guarded_function_is_guarded_again(caplog):
    def listify(function):
        @functools.wraps(function)
        def wrapper(row):
            return [function(row)]

        return wrapper

    wrapper = listify(by_pv("Title"))
    guarded = guard_grouping_function(wrapper)
    assert guarded is not wrapper
    with caplog.at_level("ERROR", logger=LOGGER):
        assert guarded({"Title": "A"}) is None
    assert len(caplog.records) == 1


class _UnprintableObject:
    def __repr__(self):
        raise RuntimeError("no repr")


def test_the_guard_names_the_type_of_a_result_whose_repr_raises(caplog):
    with caplog.at_level("ERROR", logger=LOGGER):
        assert guard_grouping_function(lambda _row: [_UnprintableObject()])({}) is None
    assert len(caplog.records) == 1
    assert "_UnprintableObject" in caplog.records[0].getMessage() or "list" in caplog.records[0].getMessage()


def test_the_guard_names_the_type_of_a_callable_whose_repr_raises(caplog):
    class Unprintable(_UnprintableObject):
        def __call__(self, _row):
            return [1]

    with caplog.at_level("ERROR", logger=LOGGER):
        assert guard_grouping_function(Unprintable())({}) is None
    assert "Unprintable" in caplog.records[0].getMessage()


def test_the_guard_does_not_catch_an_exception_of_the_function():
    def failing(_row):
        raise KeyError("Title")

    with pytest.raises(KeyError):
        guard_grouping_function(failing)({})


def test_by_pv_gives_none_for_a_list_value_and_names_itself_in_the_record(caplog):
    with caplog.at_level("ERROR", logger=LOGGER):
        assert by_pv("Meta")({"Meta": [1, 2]}) is None
    assert len(caplog.records) == 1
    assert "by_pv('Meta')" in caplog.records[0].getMessage()
    assert "[1, 2]" in caplog.records[0].getMessage()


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
