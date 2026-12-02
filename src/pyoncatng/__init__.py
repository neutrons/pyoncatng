"""pyoncatng: NiceGUI widgets for ONCAT login and data fetching."""

from pyoncatng.core.grouping import DEFAULT_SUMMARY_COLUMNS, by_pv, max_id, min_id, value_of_first

try:
    from pyoncatng._version import __version__  # noqa: F401
except (ModuleNotFoundError, ImportError):
    __version__ = "0.0.1"

__all__ = ["DEFAULT_SUMMARY_COLUMNS", "__version__", "by_pv", "max_id", "min_id", "value_of_first"]
