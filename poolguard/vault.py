"""API keys encrypted with DPAPI for the current Windows user, kept out of the user environment that every
process inherits. Keys are never printed: `set` reads without echo and `import-env` copies a variable."""

from __future__ import annotations

import argparse
import ctypes
import getpass
import os
import sys
from ctypes import wintypes
from pathlib import Path


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))


def _crypt(function, data: bytes, entropy: bytes) -> bytes:
    source, extra, out = _blob(data), _blob(entropy), _Blob()
    if not function(ctypes.byref(source), None, ctypes.byref(extra), None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI recusou a operação (chave de outro usuário do Windows?)")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def directory() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "poolguard" / "keys"


def _path(name: str) -> Path:
    return directory() / f"{name.lower()}.key"


def _entropy(name: str) -> bytes:
    return f"poolguard/{name.lower()}".encode()


def save(name: str, key: str) -> Path:
    key = key.strip()
    if not key:
        raise ValueError("chave vazia")
    path = _path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_crypt(ctypes.windll.crypt32.CryptProtectData, key.encode(), _entropy(name)))
    return path


def load(name: str) -> str | None:
    path = _path(name)
    if not path.exists():
        return None
    return _crypt(ctypes.windll.crypt32.CryptUnprotectData, path.read_bytes(), _entropy(name)).decode()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m poolguard.vault", description="chaves de API no DPAPI")
    sub = parser.add_subparsers(dest="command", required=True)
    for command, help_text in (
        ("set", "pede a chave sem eco"),
        ("import-env", "copia a variável de ambiente"),
    ):
        sub.add_parser(command, help=help_text).add_argument(
            "name", help="ex.: ELEVENLABS_API_KEY, PIXABAY_API_KEY"
        )
    sub.add_parser("status", help="mostra quais chaves estão guardadas (sem o valor)")
    args = parser.parse_args(argv)

    if args.command == "status":
        names = sorted(p.stem.upper() for p in directory().glob("*.key"))
        print("\n".join(f"{n}: presente" for n in names) or "nenhuma chave guardada")
        return 0
    key = getpass.getpass(f"{args.name}: ") if args.command == "set" else os.environ.get(args.name, "")
    if not key.strip():
        print(f"{args.name}: vazia, nada guardado", file=sys.stderr)
        return 1
    print(f"{args.name}: guardada em {save(args.name, key)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
