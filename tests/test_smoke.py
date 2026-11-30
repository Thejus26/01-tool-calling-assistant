"""Smoke test: the package imports and exposes a version."""

import assistant


def test_package_imports() -> None:
    """The package imports and has a non-empty version string."""
    assert isinstance(assistant.__version__, str)
    assert assistant.__version__
