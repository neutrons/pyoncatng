"""Widget tests of IPTSInput that need a browser session (``app.storage.user``) via NiceGUI's ``user`` simulation."""

from nicegui import app
from nicegui.testing import User

from pyoncatng.widgets.iptsinput import IPTSInput


def _inputs(user: User) -> list[IPTSInput]:
    return list(user.find(IPTSInput).elements)


def _placeholder(element: IPTSInput) -> str:
    return element.props.get("placeholder")


async def test_there_is_no_placeholder_when_nothing_is_stored(user: User) -> None:
    await user.open("/iptsinput")

    (element,) = _inputs(user)
    assert _placeholder(element) is None
    assert "dense" in element.props


async def test_remembered_number_is_the_placeholder_of_a_new_input(user: User) -> None:
    await user.open("/iptsinput")
    (element,) = _inputs(user)
    element.remember("24703")

    await user.open("/iptsinput")

    (new_element,) = _inputs(user)
    assert _placeholder(new_element) == "24703"
    assert new_element.value in ("", None)


async def test_inputs_with_different_keys_keep_separate_numbers(user: User) -> None:
    await user.open("/iptsinput-keyed")
    by_key = {element._storage_key: element for element in _inputs(user)}
    by_key["ipts_other"].remember("11111")

    await user.open("/iptsinput-keyed")

    by_key = {element._storage_key: element for element in _inputs(user)}
    assert _placeholder(by_key["ipts_other"]) == "11111"
    assert _placeholder(by_key[IPTSInput.DEFAULT_STORAGE_KEY]) is None


async def test_unavailable_storage_gives_no_placeholder_and_does_not_fail(user: User, monkeypatch) -> None:

    def _unavailable(_self):
        raise RuntimeError("storage unavailable")

    monkeypatch.setattr(type(app.storage), "user", property(_unavailable))

    await user.open("/iptsinput")

    (element,) = _inputs(user)
    assert _placeholder(element) is None
    element.remember("24703")  # must not raise


async def test_parse_reads_the_typed_value(user: User) -> None:
    await user.open("/iptsinput")
    (element,) = _inputs(user)

    element.value = "IPTS-24703"
    assert element.parse() == "24703"
    element.value = "abc"
    assert element.parse() is None
