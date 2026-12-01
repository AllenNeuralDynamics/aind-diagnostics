"""Example test module."""

from importlib.metadata import version

import aind_diagnostics


def test_version_is_the_installed_distributions():
    """Fails when the name __init__ looks up drifts from the distribution's."""
    assert aind_diagnostics.__version__ == version("aind-diagnostics")
