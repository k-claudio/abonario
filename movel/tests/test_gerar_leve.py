"""Testes do gerador da versão leve (movel/gerar_leve.py), com um banco pequeno de exemplo."""
import hashlib
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gerar_leve as gl  # noqa: E402

FTS = ("CREATE VIRTUAL TABLE sent_fts USING fts5(terms, content='', detail=none, "
       "tokenize=\"unicode61 remove_diacritics 0 tokenchars '-'''\")")


def banco_exemplo(caminho: Path) -> None:
    """Dois autores, três obras, alguns trechos, índice e um pedaço de dicionário."""
    db = sqlite3.connect(caminho)
    db.executescript(f"""
        CREATE TABLE authors(id INTEGER PRIMARY KEY, name TEXT NOT NULL, birth INTEGER, death INTEGER, country TEXT);
        CREATE TABLE works(id INTEGER PRIMARY KEY, author_id INTEGER, title TEXT, translator TEXT, year INTEGER,
                           country TEXT, source TEXT, ref TEXT, nsent INTEGER);
        CREATE TABLE sentences(id INTEGER PRIMARY KEY, work_id INTEGER NOT NULL, rk INTEGER NOT NULL, text TEXT NOT NULL);
        CREATE UNIQUE INDEX sentences_rk ON sentences(rk);
        CREATE INDEX sentences_work ON sentences(work_id);
        {FTS};
        CREATE TABLE term_freq(term TEXT PRIMARY KEY, n INTEGER NOT NULL) WITHOUT ROWID;
        CREATE TABLE entries(id INTEGER PRIMARY KEY, key TEXT NOT NULL, lemma TEXT NOT NULL, source INTEGER NOT NULL,
                             homograph INTEGER, pos TEXT, html TEXT NOT NULL);
        CREATE TABLE forms(form TEXT NOT NULL, lemma TEXT NOT NULL, tags TEXT, src INTEGER NOT NULL,
                           PRIMARY KEY(form, lemma)) WITHOUT ROWID;
        INSERT INTO authors VALUES (1, 'Autor Um', 1800, 1880, 'BR'), (2, 'Autor Dois', 1820, 1890, 'PT');
        INSERT INTO works VALUES (1, 1, 'Livro A', NULL, 1850, 'BR', 'wikisource', 'A', 3),
                                 (2, 2, 'Livro B', NULL, 1860, 'PT', 'wikisource', 'B', 2),
                                 (3, 1, 'Livro C', NULL, 1870, 'BR', 'gutenberg', 'C', 2);
        INSERT INTO entries VALUES (1, 'gato', 'gato', 1, NULL, 's.m.', '<p>felino</p>');
        INSERT INTO forms VALUES ('gatos', 'gato', 'pl', 1);
    """)
    trechos = [  # (id, obra, rk, texto, termos do índice)
        (1, 1, 10, "O gato dorme.", "o gato dorme"),
        (2, 1, 11, "A casa caiu.", "a casa caiu cair"),
        (3, 1, 12, "Gato e casa.", "gato e casa"),
        (4, 2, 13, "O gato foge.", "o gato foge fugir"),
        (5, 2, 14, "Guarda-chuva d'água.", "guarda-chuva d'água"),
        (6, 3, 15, "Casa velha.", "casa velha"),
        (7, 3, 16, "O guarda-chuva.", "o guarda-chuva"),
    ]
    for sid, w, rk, texto, termos in trechos:
        db.execute("INSERT INTO sentences VALUES (?,?,?,?)", (sid, w, rk, texto))
        db.execute("INSERT INTO sent_fts(rowid, terms) VALUES (?,?)", (rk, termos))
    db.execute("CREATE VIRTUAL TABLE temp.v USING fts5vocab(main, sent_fts, row)")
    db.execute("INSERT INTO term_freq SELECT term, doc FROM temp.v")
    db.commit()
    db.close()


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def test_chave_titulo_junta_grafias_e_subtitulos():
    k = gl.chave_titulo
    assert k("Memorias Posthumas de Braz Cubas") == k("Memórias Póstumas de Brás Cubas")
    assert k("O crime do padre Amaro, scenas da vida devota") == k("O Crime do Padre Amaro")
    assert k("A Morgadinha dos Cannaviaes: (Chronica da aldeia)") == k("A Morgadinha dos Canaviais")
    assert k("Amor de Perdição (1862)") == k("Amor de Perdição: Memorias d'uma familia")
    assert k("A Filha do Arcediago: Terceira Edição") == k("A Filha do Arcediago")
    assert k("Lendas e Narrativas (Tomo I)") != k("Lendas e Narrativas (Tomo II)")
    assert k("Contos") != k("Contos fluminenses")


def test_livros_junta_contos_e_escolhe_a_edicao_maior(tmp_path):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE works(id INTEGER PRIMARY KEY, author_id INTEGER, title TEXT, "
               "translator TEXT, source TEXT, nsent INTEGER)")
    db.executemany("INSERT INTO works VALUES (?,?,?,?,?,?)", [
        (1, 7, "Várias Histórias", None, "wikisource", 200),   # contos do mesmo livro
        (2, 7, "Várias Histórias", None, "wikisource", 150),
        (3, 7, "Varias Historias", None, "gutenberg", 300),    # outra edição, menor que 350
        (4, 7, "Quincas Borba", None, "wikisource", 4800),
        (5, 7, "Quincas Borba", None, "gutenberg", 1300),
        (6, 7, "Um Conto", "Fulano", "wikisource", 99),        # tradução: fica de fora
        (7, 7, "Sem Contagem", None, "wikisource", None),
    ])
    livros = {l["chave"]: l for l in gl.livros_do_autor(db, [7])}
    assert livros[gl.chave_titulo("Várias Histórias")]["ids"] == [1, 2]
    assert livros[gl.chave_titulo("Várias Histórias")]["trechos"] == 350
    assert livros[gl.chave_titulo("Quincas Borba")]["ids"] == [4]
    assert gl.chave_titulo("Um Conto") not in livros
    assert livros[gl.chave_titulo("Sem Contagem")]["trechos"] == 0


def _livros(*pares):
    return [{"chave": gl.chave_titulo(t), "titulo": t, "trechos": n, "ids": [i]}
            for i, (t, n) in enumerate(pares)]


def test_gigante_segue_a_ordem_e_o_teto(monkeypatch):
    monkeypatch.setitem(gl.GIGANTES, "Fulano", (1000, ["Primeiro", "Grande", "Pequeno", "Inexistente"]))
    livros = _livros(("Primeiro", 600), ("Grande", 500), ("Pequeno", 300), ("Fora da lista", 10))
    assert [l["titulo"] for l in gl.escolher("Fulano", livros)] == ["Primeiro", "Pequeno"]


def test_principais_entram_mesmo_acima_do_teto(monkeypatch):
    monkeypatch.setitem(gl.PRINCIPAIS, "Beltrano", ["Obra-prima"])
    monkeypatch.setattr(gl, "TETO_GERAL", 1000)
    livros = _livros(("Obra-prima", 1500), ("Outra", 400), ("Menor", 50))
    assert [l["titulo"] for l in gl.escolher("Beltrano", livros)] == ["Obra-prima"]
    # sem obras principais: maiores primeiro, até o teto
    livros = _livros(("A", 700), ("B", 400), ("C", 300))
    assert [l["titulo"] for l in gl.escolher("Sicrano", livros)] == ["A", "C"]


def test_gerar_mantem_so_as_obras_escolhidas(tmp_path):
    origem, destino = tmp_path / "completo.db", tmp_path / "leve.db"
    banco_exemplo(origem)
    antes = md5(origem)
    info = gl.gerar(origem, destino, obras={1, 3}, log=lambda *a: None)

    assert md5(origem) == antes                      # a origem não é alterada
    assert not (tmp_path / "leve.db.tmp").exists()
    assert info["sentences"] == 5 and info["works"] == 2 and info["authors"] == 1

    db = sqlite3.connect(destino)
    assert [r[0] for r in db.execute("SELECT id FROM sentences ORDER BY id")] == [1, 2, 3, 6, 7]
    assert [r[0] for r in db.execute("SELECT id FROM works ORDER BY id")] == [1, 3]

    def busca(t):
        q = '"' + t + '"'
        return [r[0] for r in db.execute(
            "SELECT rowid FROM sent_fts WHERE sent_fts MATCH ? ORDER BY rowid", (q,))]

    assert busca("gato") == [10, 12]                 # o trecho 13 (obra 2) saiu
    assert busca("casa") == [11, 12, 15]
    assert busca("guarda-chuva") == [16]
    assert busca("fugir") == []
    assert busca("cair") == [11]
    freq = dict(db.execute("SELECT term, n FROM term_freq"))
    assert freq["gato"] == 2 and freq["casa"] == 3 and "fugir" not in freq and "d'água" not in freq
    assert db.execute("SELECT html FROM entries").fetchone()[0] == "<p>felino</p>"
    assert db.execute("SELECT count(*) FROM forms").fetchone()[0] == 1
    db.close()


def test_gerar_recusa_origem_igual_ao_destino(tmp_path):
    origem = tmp_path / "completo.db"
    banco_exemplo(origem)
    with pytest.raises(SystemExit):
        gl.gerar(origem, origem, obras={1}, log=lambda *a: None)
