"""Phase 0 smoke test: proves the package imports in tests and CI."""

import app


def test_package_imports_and_has_version() -> None:
    assert isinstance(app.__version__, str)
    assert app.__version__
