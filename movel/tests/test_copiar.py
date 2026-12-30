"""Testes do texto dos ícones de copiar (copiar.py): regras e comparação com o programa do Windows."""
import os
import random
import sqlite3
from pathlib import Path

import pytest

from abonario_movel.copiar import blocos, copias, texto_copiado

MOVEL = Path(__file__).resolve().parents[1]

# -- regras, com HTML feito à mão --------------------------------------------------------------


def test_listas_numeradas_letras_e_marcadores():
    html = ("<h1>palavra</h1><h2>Dicionário Aberto</h2>"
            "<ol><li>primeiro</li><li>segundo</li></ol>"
            "<ol type='a' start='3'><li>c de três</li></ol><ul><li>solto</li></ul>")
    c = copias(html, aulete_ok=False)
    assert c["palavra"] == "palavra"
    assert c["secoes"] == [{"h2": 0, "titulo": "Dicionário Aberto",
                            "texto": "1. primeiro\n2. segundo\nc. c de três\n• solto"}]


def test_recuo_quebras_e_espacos():
    html = ("<h1>p</h1><h2>Wikcionário (pt)</h2><p>Sentido   com\n espaços<br>e quebra</p>"
            "<blockquote>exemplo citado</blockquote><p style='margin-left: 12px'>outro exemplo</p>"
            "<p style='margin-left: 0'>sem recuo</p><script>nada()</script>")
    texto = copias(html, aulete_ok=False)["secoes"][0]
    assert texto["titulo"] == "Wikcionário"
    assert texto["texto"] == "Sentido com espaços\ne quebra\n   exemplo citado\n   outro exemplo\nsem recuo"


def test_o_que_fica_fora():
    html = ("<h1>p</h1><h2>Caldas Aulete</h2><p>definição do Aulete</p>"
            "<p class='aulete-switch'><a href='aulete:updated'>Atualizado</a></p>"
            "<p>Verbetes locais próximos: x, y</p>"
            "<h2>Conjugação</h2><table><tr><td>cabo</td></tr></table>"
            "<h2>Dicionário Aberto</h2><p>def</p><table><tr><td>tabela</td></tr></table>")
    com = copias(html, aulete_ok=True)["secoes"]
    assert [(s["h2"], s["titulo"], s["texto"]) for s in com] == [
        (0, "Caldas Aulete", "definição do Aulete"), (2, "Dicionário Aberto", "def")]
    sem = copias(html, aulete_ok=False)["secoes"]
    assert [s["titulo"] for s in sem] == ["Dicionário Aberto"]  # Aulete sem definição não entra


def test_texto_copiado():
    c = {"palavra": "caber", "secoes": [{"h2": 0, "titulo": "A", "texto": "um"},
                                        {"h2": 1, "titulo": "B", "texto": "dois"}]}
    assert texto_copiado(c) == "caber\num\n\ndois"
    assert texto_copiado(c, "1") == "caber\ndois"
    assert texto_copiado({"palavra": "", "secoes": c["secoes"]}, "0") == "um"


def test_html_mal_fechado_nao_quebra():
    bs = blocos("<h1>p<h2>Dicionário Aberto</h2><p>um<li>dois</ul></div><p>três")
    assert [b.texto for b in bs][-1] == "três"


# -- comparação com o Windows (section_text no documento do Qt) ---------------------------------

@pytest.fixture(scope="module")
def windows():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import QApplication

    from app.ui.main_window import FONTES, page_html, section_text

    app = QApplication.instance() or QApplication([])  # noqa: F841  o documento do Qt precisa dela

    def copiar_no_windows(corpo: str, aulete_ok: bool):
        doc = QTextDocument()
        doc.setHtml(page_html(corpo))
        palavra, secoes = "", []
        b = doc.begin()
        while b.isValid():
            nivel = b.blockFormat().headingLevel()
            texto = b.text().replace(chr(0xFFFC), "").strip()
            if nivel == 1 and not palavra:
                palavra = texto
            if nivel == 2 and texto.startswith(FONTES) and (aulete_ok or not texto.startswith("Caldas Aulete")):
                s = section_text(b)
                if s:
                    secoes.append((texto.split(" (")[0], s))
            b = b.next()
        return palavra, secoes

    return copiar_no_windows


@pytest.fixture(scope="module")
def aulete_salvo(tmp_path_factory):
    """Cópia do cache do Aulete do .apk (pelo backup do SQLite; o original só é lido), se existir."""
    from app.core.aulete import AuleteClient

    origem = MOVEL / "src" / "abonario" / "dados" / "aulete_cache.db"
    if not origem.exists():
        return None
    copia = tmp_path_factory.mktemp("aulete") / "aulete_cache.db"
    src = sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)
    dst = sqlite3.connect(copia)
    src.backup(dst)
    src.close()
    dst.close()
    return AuleteClient(cache_path=copia)


def test_igual_ao_windows(banco, windows, aulete_salvo):
    from app.core.db import Database
    from app.core.lookup import Lookup, LookupResult, Reading
    from app.ui import render

    db = Database(banco)
    lk = Lookup(db)
    palavras = ["caber", "casa", "ser", "ir", "saudade", "estrela", "fazer", "bem", "dar", "pôr",
                "guarda-chuva", "mão"]
    random.seed(7)
    palavras += [lema for _, lema in random.sample(db.headwords(), 48)]
    diferentes, com_aulete = [], 0
    for w in palavras:
        res = LookupResult(query=w, form=w.lower(), main=[Reading(w, [], db.is_headword(w))],
                           exact_terms=[w.lower()])
        entry = aulete_salvo.get_cached_candidates([w]) if aulete_salvo else None
        ok = bool(entry and entry.found)
        com_aulete += ok
        corpo, _, _ = render.entry_html(db, lk, res, w, aulete=entry)
        c = copias(corpo, ok)
        if (c["palavra"], [(s["titulo"], s["texto"]) for s in c["secoes"]]) != windows(corpo, ok):
            diferentes.append(w)
    assert diferentes == []
    if aulete_salvo is not None:
        assert com_aulete > 0  # a amostra precisa ter verbetes com Aulete
