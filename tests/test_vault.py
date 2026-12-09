import pytest

from poolguard import stock, vault


def test_stored_key_is_encrypted_and_read_back():
    path = vault.save("EXEMPLO_API_KEY", " valor-de-teste ")

    assert b"valor-de-teste" not in path.read_bytes()
    assert vault.load("EXEMPLO_API_KEY") == "valor-de-teste"


def test_vault_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv("EXEMPLO_API_KEY", "do-ambiente")
    vault.save("EXEMPLO_API_KEY", "do-cofre")

    assert stock.api_key("EXEMPLO_API_KEY", "x") == "do-cofre"


def test_missing_key_points_to_the_vault_command(monkeypatch):
    monkeypatch.delenv("EXEMPLO_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="poolguard.vault set EXEMPLO_API_KEY"):
        stock.api_key("EXEMPLO_API_KEY", "x")


def test_import_env_copies_the_variable_without_printing_it(monkeypatch, capsys):
    monkeypatch.setenv("EXEMPLO_API_KEY", "segredo-de-teste")

    assert vault.main(["import-env", "EXEMPLO_API_KEY"]) == 0
    assert "segredo-de-teste" not in capsys.readouterr().out
    assert vault.load("EXEMPLO_API_KEY") == "segredo-de-teste"
