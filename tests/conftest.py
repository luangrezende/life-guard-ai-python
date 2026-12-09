import pytest

from poolguard import vault


@pytest.fixture(autouse=True)
def isolated_vault(tmp_path, monkeypatch):
    """Keys stored by the owner must not leak into tests, and tests must not write to the real vault."""
    monkeypatch.setattr(vault, "directory", lambda: tmp_path / "vault")
