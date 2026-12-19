import pytest


@pytest.fixture(autouse=True)
def agj_home(tmp_path, monkeypatch):
    """Every test gets its own ~/.agj: never touch the real one."""
    home = tmp_path / "agj-home"
    monkeypatch.setenv("AGJ_HOME", str(home))
    return home
