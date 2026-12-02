"""An IPTS input that remembers the last IPTS number that the user loaded.

``IPTSInput`` is the text field shared by ``IPTSTable`` and ``IPTSRunGroupFrozenTable``. It shows the
last remembered IPTS number as its placeholder, and shows no placeholder when nothing is stored, so
that no experiment is suggested to a first-time user. The number is kept per browser profile in
``app.storage.user``; storage is best-effort, so the input still works, without remembering, where no
``storage_secret`` is configured.
"""

import logging
import re
from typing import Optional

from nicegui import app, ui

logger = logging.getLogger("PYONCATNG")

# An integer, optionally prefixed by ``IPTS-`` in any case.
_IPTS_PATTERN = re.compile(r"(?:ipts-\s*)?([0-9]+)", re.IGNORECASE)


class IPTSInput(ui.input):
    """A dense ``ui.input`` for an IPTS number, with the last loaded number as its placeholder.

    Parameters
    ----------
    storage_key : str, optional
        Key under which the last number is kept in ``app.storage.user``. Inputs that use the same
        key share one remembered number; use distinct keys to keep their numbers apart.
    """

    DEFAULT_STORAGE_KEY = "ipts_last"

    def __init__(self, storage_key: str = DEFAULT_STORAGE_KEY) -> None:
        # The placeholder is needed to build the input, so read it before ``ui.input`` is initialized.
        super().__init__(placeholder=self._read(storage_key) or None)
        self.props("dense")
        self._storage_key = storage_key

    @staticmethod
    def _read(storage_key: str) -> Optional[str]:
        """Return the stored number, or ``None`` when nothing valid is stored or storage is unavailable.

        The storage is shared with the host application, so a value that is not a bare IPTS number is ignored.
        """
        try:
            stored = app.storage.user.get(storage_key)
        except Exception as error:  # noqa: BLE001 - storage may be unconfigured or have no client context
            logger.debug("IPTS storage unavailable on read: %s", error)
            return None
        if isinstance(stored, str) and IPTSInput.parse_ipts(stored) == stored:
            return stored
        return None

    @staticmethod
    def parse_ipts(text: Optional[str]) -> Optional[str]:
        """Return the bare IPTS number in ``text``, or ``None`` when ``text`` is not a valid IPTS number.

        Valid text is an integer, optionally prefixed by ``IPTS-`` or ``ipts-``, with surrounding
        whitespace ignored. ``"1234"`` and ``"IPTS-1234"`` both give ``"1234"``. Leading zeros are
        removed, so ``"0038077"`` gives ``"38077"``, and a number that is only zeros is not valid.
        """
        match = _IPTS_PATTERN.fullmatch((text or "").strip())
        return match.group(1).lstrip("0") or None if match else None

    @staticmethod
    def normalize_ipts(text: Optional[str]) -> Optional[str]:
        """Return ``text`` as an ``IPTS-<number>`` identifier, or ``None`` when it is not valid."""
        number = IPTSInput.parse_ipts(text)
        return None if number is None else f"IPTS-{number}"

    def parse(self) -> Optional[str]:
        """Return the bare IPTS number typed into the input, or ``None`` when it is not valid."""
        return self.parse_ipts(self.value)

    def remember(self, number: str) -> None:
        """Store ``number`` (the bare number) as the last IPTS number. Does nothing where storage is unavailable."""
        try:
            app.storage.user[self._storage_key] = number
        except Exception as error:  # noqa: BLE001 - best-effort persistence
            logger.debug("IPTS storage unavailable on remember: %s", error)
