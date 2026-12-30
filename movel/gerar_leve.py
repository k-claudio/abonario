"""Gera o banco da versão leve do Abonário para Android.

Lê o abonario.db completo só para leitura e grava um banco novo com:
- todas as tabelas do dicionário, iguais às do completo;
- só os trechos das obras escolhidas abaixo, sempre obras inteiras (para o
  "contexto" funcionar), com os mesmos ids e a mesma ordem do completo;
- o índice dos trechos copiado do original palavra por palavra (fts5vocab no
  modo "instance"), sem recalcular nada;
- o mesmo acabamento do build do completo: optimize, term_freq, ANALYZE, VACUUM.

Uso:
    python movel/gerar_leve.py ORIGEM DESTINO

Grava também DESTINO com extensão .txt: a lista de autores e obras mantidas.
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Escolha (aprovada pelo usuário em 30/12/2026). Só obras originais, sem traduções.
# Cada escritor reúne todos os seus cadastros em `authors` (o mesmo nome pode
# aparecer com mais de um id).
# ---------------------------------------------------------------------------

BR = {
    "Machado de Assis": [11], "José de Alencar": [24], "Aluísio Azevedo": [41],
    "Lima Barreto": [10], "Monteiro Lobato": [75], "Joaquim Manuel de Macedo": [72],
    "Artur Azevedo": [1], "Euclides da Cunha": [96], "Júlia Lopes de Almeida": [28],
    "Coelho Neto": [43, 840], "Bernardo Guimarães": [50], "Franklin Távora": [388],
    "Raul Pompeia": [9], "Manuel de Oliveira Paiva": [18], "Adolfo Caminha": [83, 680],
    "França Júnior": [71], "Olavo Bilac": [25], "Visconde de Taunay": [91, 819],
    "Martins Pena": [177], "Humberto de Campos": [4], "Cruz e Sousa": [13],
    "Simões Lopes Neto": [7], "Graciliano Ramos": [12], "Álvares de Azevedo": [5],
    "Gregório de Matos": [52], "Inglês de Sousa": [117], "Alcântara Machado": [26],
    "Joaquim Nabuco": [230], "Rui Barbosa": [68], "Mário de Andrade": [350],
    "Gonçalves Dias": [32, 896], "Domingos Olímpio": [390], "Castro Alves": [33],
    "Tomás Antônio Gonzaga": [40, 236], "Sílvio Romero": [21], "Capistrano de Abreu": [217],
    "Júlio Ribeiro": [37], "Manuel Antônio de Almeida": [179], "Maria Firmina dos Reis": [97],
    "José Veríssimo": [358], "Augusto dos Anjos": [17], "Gonçalves de Magalhães": [42],
    "Frei Vicente do Salvador": [360], "Casimiro de Abreu": [8], "Fagundes Varela": [47],
    "Junqueira Freire": [172], "Vicente de Carvalho": [142], "Alphonsus de Guimaraens": [36],
    "Afonso Arinos": [116], "Basílio da Gama": [51], "Santa Rita Durão": [218],
    "Francisca Júlia": [163], "Oswald de Andrade": [492, 899], "Pero de Magalhães Gândavo": [359],
    "Gabriel Soares de Sousa": [586], "Antonil": [893], "José de Anchieta": [175],
}
PT = {
    "Eça de Queirós": [20], "Camilo Castelo Branco": [35], "Alexandre Herculano": [16],
    "Júlio Dinis": [77], "Almeida Garrett": [46],
    "Raul Brandão": [637], "Fialho de Almeida": [475], "Luís de Camões": [606, 48],
    "António Feliciano de Castilho": [625], "Oliveira Martins": [833],
    "Rebelo da Silva": [701], "Antero de Quental": [64],
    "Fernando Pessoa": [3], "Luís António Verney": [894], "Teixeira de Pascoaes": [394],
    "Trindade Coelho": [615], "Guerra Junqueiro": [612], "João de Deus": [238],
    "Gomes Leal": [638], "António Nobre": [614], "Gil Vicente": [190],
    "Garcia de Resende": [152], "Francisco Rodrigues Lobo": [263],
    "Almada Negreiros": [658], "Rui de Pina": [610], "Mendes Leal": [636],
    "Abel Botelho": [695], "Bocage": [74, 626], "Cesário Verde": [54],
    "Bernardim Ribeiro": [169], "Camilo Pessanha": [168, 654], "Florbela Espanca": [6, 616],
    "Mário de Sá-Carneiro": [153], "Gonçalves Crespo": [856, 466], "Bulhão Pato": [487],
    "Soares de Passos": [852], "Nicolau Tolentino": [611], "Wenceslau de Moraes": [705],
    "Fernão Lopes": [613], "Padre Antônio Vieira": [361, 542], "Ramalho Ortigão": [766],
    "Júlio César Machado": [824],
}

# Autores grandes: (teto de trechos, obras principais em ordem de prioridade).
# Entram na ordem enquanto couberem no teto.
GIGANTES = {
    "Machado de Assis": (45000, [
        "Memorias Posthumas de Braz Cubas", "Dom Casmurro", "Quincas Borba", "Esaú e Jacob",
        "Memorial de Ayres", "Helena", "Yayá Garcia", "A Mão e a Luva", "Ressurreição",
        "Casa Velha", "Papeis Avulsos", "Várias Histórias", "Historias Sem Data",
        "Contos fluminenses", "Reliquias de Casa Velha", "Missa do galo", "A Igreja do Diabo",
        "Noite de Almirante", "Antes da missa", "Páginas Recolhidas", "Americanas",
        "Poesias Completas", "Crisálidas", "Falenas", "Ocidentais"]),
    "José de Alencar": (30000, [
        "O Guarani", "Iracema", "Ubirajara", "Senhora", "Diva", "A Pata da Gazela",
        "A viuvinha e Cinco minutos", "Cinco Minutos", "O Sertanejo", "O Gaúcho", "Til",
        "O Tronco do Ipê", "Sonhos D'ouro", "Encarnação", "Como e porque sou romancista",
        "Demônio Familiar", "Guerra dos Mascates"]),
    "Aluísio Azevedo": (21000, ["O Cortiço", "O Mulato", "Casa de Pensão", "O Coruja", "O Homem"]),
    "Lima Barreto": (17000, [
        "Triste Fim de Policarpo Quaresma", "Recordações do Escrivão Isaías Caminha",
        "Clara dos Anjos (romance)", "Vida e morte de M. J. Gonzaga de Sá", "Os Bruzundangas",
        "O homem que sabia javanês", "A Nova Califórnia", "Numa e a Ninfa", "Historias e sonhos"]),
    "Monteiro Lobato": (12000, [
        "Cidades Mortas", "Negrinha", "As Reinações de Narizinho", "Jéca Tatuzinho", "Fabulas",
        "O Saci", "O Choque das Raças"]),
    "Joaquim Manuel de Macedo": (11500, [
        "A Moreninha", "O moço loiro", "A luneta magica", "Memórias da Rua do Ouvidor"]),
    "Artur Azevedo": (7000, [
        "O Mambembe", "Contos em verso", "A Joia", "O Dote", "Amor por Anexins"]),
    "Eça de Queirós": (48000, [
        "Os Maias", "O Primo Basílio", "O Crime do Padre Amaro", "A illustre Casa de Ramires",
        "A Relíquia", "A cidade e as serras", "O mandarim", "Contos",
        "Singularidades de uma rapariga loura", "José Matias", "Civilização", "O Defunto",
        "O suave milagre", "Suave Milagre", "A Aia", "No moinho", "O Tesouro", "Um poeta lírico",
        "A correspondencia de Fradique Mendes", "O Mysterio da Estrada de Cintra"]),
    "Camilo Castelo Branco": (30000, [
        "Amor de Perdição", "Amor de Salvação", "A Brazileira de Prazins", "Novelas do Minho",
        "A Queda d'um Anjo", "Os Brilhantes do Brasileiro", "O Romance de um Homem Rico",
        "Livro de Consolação", "O Bem e o Mal", "Estrellas Funestas", "Estrellas Propícias",
        "Agulha em Palheiro", "A Filha do Arcediago", "A Neta do Arcediago"]),
    "Alexandre Herculano": (14000, [
        "Eurico, o Presbítero", "O Bobo", "Lendas e Narrativas", "Lendas e Narrativas (Tomo I)",
        "Lendas e Narrativas (Tomo II)", "A Abóbada", "O Alcaide de Santarém",
        "A Morte do Lidador", "O Bispo Negro", "O Castelo de Faria", "A arrábida",
        "Arras por Foro de Espanha", "O Parocho da Aldeia", "De Jersey a Granville",
        "A Harpa do Crente", "Poesias"]),
    "Júlio Dinis": (19000, [
        "As Pupilas do Senhor Reitor", "A Morgadinha dos Canaviais", "Os Fidalgos da Casa Mourisca",
        "Uma Família Ingleza"]),
}

# Autores médios: obras principais que sempre entram; o resto completa até o
# teto geral, maiores primeiro.
PRINCIPAIS = {
    "Euclides da Cunha": ["Os Sertões", "À margem da História"],
    "Júlia Lopes de Almeida": ["A Fallencia", "A Viúva Simões"],
    "Franklin Távora": ["O cabelleira", "O Matuto"],
    "Manuel de Oliveira Paiva": ["Dona Guidinha do Poço"],
    "Adolfo Caminha": ["Bom Crioulo", "A Normalista"],
    "Visconde de Taunay": ["Inocência", "A Retirada da Laguna"],
    "Almeida Garrett": ["Viagens na Minha Terra", "Frei Luiz de Sousa", "Fábulas—folhas cahidas"],
    "Raul Brandão": ["Humus", "Os Pobres"],
    "Oliveira Martins": ["Historia de Portugal"],
    "Rebelo da Silva": ["Contos e Lendas"],
}

TETO_GERAL = 6000              # demais autores: maiores obras até este total
TETOS = {"Olavo Bilac": 8000}  # exceções ao teto geral


# ---------------------------------------------------------------------------
# Escolha das obras
# ---------------------------------------------------------------------------

def chave_titulo(t: str) -> str:
    """Título comparável: sem acento, grafia antiga aproximada da atual, sem subtítulo."""
    t = re.split(r"[:|,;]|\.\s", t)[0]
    t = re.sub(r"\([^)]*(?:edi[cç][aã]o|grafia|vers[aã]o|\d)[^)]*\)?", " ", t, flags=re.I)
    t = re.sub(r"\((?:grafia|edi)[^)]*$", " ", t, flags=re.I)
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    for a, b in (("ph", "f"), ("th", "t"), ("y", "i"), ("z", "s")):
        t = t.replace(a, b)
    t = re.sub(r"([b-df-hj-np-tv-z])\1", r"\1", t)  # consoantes dobradas (não "ii" de "Tomo II")
    t = re.sub(r"ae(s?)\b", r"ai\1", t)
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return t


def livros_do_autor(con: sqlite3.Connection, ids: list[int]) -> list[dict]:
    """Livros do autor, sem traduções.

    Na Wikisource um livro de contos vem conto a conto com o mesmo título, então
    obras de mesmo título e mesma fonte formam um livro. O mesmo título em fontes
    diferentes é edição repetida: fica a fonte com mais trechos."""
    q = (f"SELECT id, title, coalesce(nsent, 0), source FROM works WHERE translator IS NULL "
         f"AND author_id IN ({','.join('?' * len(ids))}) ORDER BY id")
    por = defaultdict(lambda: defaultdict(list))
    for wid, titulo, ns, fonte in con.execute(q, ids):
        por[chave_titulo(titulo or "")][fonte].append((wid, titulo, ns))
    livros = []
    for chave, fontes in por.items():
        tot = {f: sum(w[2] for w in ws) for f, ws in fontes.items()}
        fica = max(tot, key=lambda f: (tot[f], f or ""))
        ws = fontes[fica]
        livros.append({"chave": chave, "titulo": ws[0][1], "trechos": tot[fica],
                       "ids": [w[0] for w in ws]})
    return livros


def escolher(nome: str, livros: list[dict]) -> list[dict]:
    """Livros que entram na versão leve para um autor."""
    por_chave = {l["chave"]: l for l in livros}

    def achar(titulos):
        achados = []
        for t in titulos:
            l = por_chave.get(chave_titulo(t))
            if l is None:
                print(f"   aviso: {nome}: não achei '{t}'")
            elif l not in achados:
                achados.append(l)
        return achados

    if nome in GIGANTES:
        teto, ordem = GIGANTES[nome]
        ficam, tot = [], 0
        for l in achar(ordem):
            if tot + l["trechos"] <= teto:
                ficam.append(l)
                tot += l["trechos"]
        return ficam
    ficam = achar(PRINCIPAIS.get(nome, []))
    tot = sum(l["trechos"] for l in ficam)
    teto = TETOS.get(nome, TETO_GERAL)
    for l in sorted(livros, key=lambda l: (-l["trechos"], l["chave"])):
        if l not in ficam and tot + l["trechos"] <= teto:
            ficam.append(l)
            tot += l["trechos"]
    return ficam


def selecionar(con: sqlite3.Connection) -> tuple[set[int], list[str]]:
    """Ids das obras da versão leve e as linhas do relatório."""
    obras: set[int] = set()
    linhas: list[str] = []
    for pais, grupo in (("Brasil", BR), ("Portugal", PT)):
        linhas.append(f"== {pais}")
        for nome, ids in grupo.items():
            ficam = escolher(nome, livros_do_autor(con, ids))
            for l in ficam:
                obras.update(l["ids"])
            tot = sum(l["trechos"] for l in ficam)
            titulos = "; ".join(l["titulo"] for l in ficam)
            linhas.append(f"{nome} ({tot} trechos): {titulos}")
        linhas.append("")
    return obras, linhas


# ---------------------------------------------------------------------------
# Geração do banco
# ---------------------------------------------------------------------------

def _uri(caminho: Path, ro: bool = False) -> str:
    return caminho.resolve().as_uri() + ("?mode=ro" if ro else "")


def gerar(origem: Path, destino: Path, obras: set[int] | None = None, log=print) -> dict:
    """Grava `destino` a partir de `origem` (aberta só para leitura).

    `obras`: ids das obras a manter; se None, usa a escolha deste arquivo."""
    origem, destino = Path(origem), Path(destino)
    if origem.resolve() == destino.resolve():
        raise SystemExit("origem e destino são o mesmo arquivo")
    t0 = time.time()
    tmp = destino.with_name(destino.name + ".tmp")
    if tmp.exists():
        tmp.unlink()

    src = sqlite3.connect(_uri(origem, ro=True), uri=True)
    relatorio: list[str] = []
    if obras is None:
        obras, relatorio = selecionar(src)
    log(f"obras escolhidas: {len(obras)}")

    log("copiando o banco completo para o arquivo temporário...")
    db = sqlite3.connect(tmp)
    src.backup(db)
    src.close()
    db.close()

    db = sqlite3.connect(_uri(tmp), uri=True)
    db.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-200000;")
    db.execute("CREATE TEMP TABLE keep(id INTEGER PRIMARY KEY)")
    db.executemany("INSERT INTO temp.keep VALUES (?)", ((w,) for w in sorted(obras)))

    log("tirando trechos, obras e autores fora da escolha...")
    db.execute("DELETE FROM sentences WHERE work_id NOT IN (SELECT id FROM temp.keep)")
    db.execute("DELETE FROM works WHERE id NOT IN (SELECT id FROM temp.keep)")
    db.execute("DELETE FROM authors WHERE id NOT IN "
               "(SELECT author_id FROM works WHERE author_id IS NOT NULL)")
    db.commit()

    log("refazendo o índice dos trechos a partir do original...")
    fts_sql = db.execute("SELECT sql FROM sqlite_master WHERE name='sent_fts'").fetchone()[0]
    db.execute("DROP TABLE sent_fts")
    db.execute(fts_sql)
    db.execute("ATTACH DATABASE ? AS orig", (_uri(origem, ro=True),))
    db.execute("CREATE VIRTUAL TABLE temp.vi USING fts5vocab(orig, sent_fts, instance)")
    db.execute("INSERT INTO main.sent_fts(rowid, terms) "
               "SELECT doc, group_concat(term, ' ') FROM temp.vi "
               "WHERE doc IN (SELECT rk FROM main.sentences) GROUP BY doc ORDER BY doc")
    db.execute("DROP TABLE temp.vi")
    db.commit()
    db.execute("DETACH DATABASE orig")

    log("otimizando o índice...")
    db.execute("INSERT INTO sent_fts(sent_fts) VALUES('optimize')")
    db.commit()

    log("refazendo a contagem de palavras (term_freq)...")
    db.execute("DELETE FROM term_freq")
    db.execute("CREATE VIRTUAL TABLE temp.vocab USING fts5vocab(main, sent_fts, row)")
    db.execute("INSERT INTO term_freq SELECT term, doc FROM temp.vocab")
    db.execute("DROP TABLE temp.vocab")
    db.commit()

    log("conferindo a integridade do índice...")
    db.execute("INSERT INTO sent_fts(sent_fts) VALUES('integrity-check')")

    log("ANALYZE e VACUUM...")
    db.execute("DROP TABLE temp.keep")
    db.commit()
    db.execute("ANALYZE")
    db.commit()
    db.execute("VACUUM")
    info = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("authors", "works", "sentences", "term_freq", "entries", "forms")}
    db.close()

    os.replace(tmp, destino)
    if relatorio:
        destino.with_suffix(".txt").write_text("\n".join(relatorio) + "\n", encoding="utf-8")
    info["mb"] = round(destino.stat().st_size / 2**20)
    info["min"] = round((time.time() - t0) / 60, 1)
    log(f"pronto: {destino} ({info['mb']} MiB, {info['min']} min)")
    for k in ("authors", "works", "sentences", "term_freq", "entries", "forms"):
        log(f"  {k}: {info[k]}")
    return info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("origem", type=Path, help="abonario.db completo (só leitura)")
    ap.add_argument("destino", type=Path, help="banco leve a gravar")
    a = ap.parse_args(argv)
    gerar(a.origem, a.destino)
    return 0


if __name__ == "__main__":
    sys.exit(main())
