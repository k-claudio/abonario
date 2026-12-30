"""Caminhos e banco para os testes do app do celular.

Banco: variável ABONARIO_DB, o banco leve gerado, o copiado para o .apk ou o da instalação do Windows
(os testes não dependem de números exatos, então servem os dois). Sem banco, os testes que precisam
dele são pulados.
"""
import os
import sys
from pathlib import Path

import pytest

MOVEL = Path(__file__).resolve().parents[1]
RAIZ = MOVEL.parent
for p in (str(MOVEL), str(MOVEL / "src"), str(RAIZ)):
    if p not in sys.path:
        sys.path.insert(0, p)

_candidatos = [
    os.environ.get("ABONARIO_DB"),
    Path(r"D:\AbonarioMovelBuild\bancos\abonario-leve.db"),
    MOVEL / "src" / "abonario_leve" / "dados" / "abonario.db",
    MOVEL / "src" / "abonario" / "dados" / "abonario.db",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Abonario" / "abonario.db",
]
DB = next((Path(c) for c in _candidatos if c and Path(c).is_file()), None)


@pytest.fixture(scope="session")
def banco() -> Path:
    if DB is None:
        pytest.skip("banco não encontrado")
    return DB
