"""Ícones de copiar: um ao lado de cada fonte de definição e um, ao lado da palavra, para todas as fontes."""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QTextCursor, QTextDocument

from app.ui import themes
from app.ui.main_window import ICONE_COPIAR, section_text
from test_tabs import settle, titles
from test_word_tabs import show_word

QTest = pytest.importorskip("PySide6.QtTest").QTest

OBJ = chr(0xFFFC)  # caractere que ocupa, no texto do documento, o lugar de uma imagem
TODAS = "Copiar as definições de todas as fontes"
DA = "Copiar a definição (Dicionário Aberto)"
WIK = "Copiar a definição (Wikcionário)"


def icons(win):
    """(posição, link, dica) de cada ícone de copiar do verbete exibido, na ordem do texto."""
    out = []
    b = win.entry.document().begin()
    while b.isValid():
        it = b.begin()
        while not it.atEnd():
            f = it.fragment()
            fmt = f.charFormat()
            if f.isValid() and fmt.isImageFormat() and fmt.toImageFormat().name() == ICONE_COPIAR:
                out.append((f.position(), fmt.anchorHref(), fmt.toolTip()))
            it += 1
        b = b.next()
    return out


def tips(win):
    return [tip for _, _, tip in icons(win)]


def click_icon(qt, win, tip):
    """Clica com o mouse no meio do ícone de copiar que tem a dica `tip`."""
    pos = next(p for p, _, t in icons(win) if t == tip)
    cur = QTextCursor(win.entry.document())
    cur.setPosition(pos)
    win.entry.setTextCursor(cur)
    win.entry.ensureCursorVisible()
    r = win.entry.cursorRect(cur)
    QTest.mouseClick(win.entry.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(r.left() + 7, r.center().y()))
    qt.processEvents()


def clipboard():
    return QGuiApplication.clipboard().text()


def test_icons_in_entry(qt, database):
    win = show_word(qt, database)
    # o Aulete (sem internet nos testes), a Conjugação e as "Formas encontradas" ficam sem ícone
    assert tips(win) == [TODAS, DA, WIK]
    hrefs = [h for _, h, _ in icons(win)]
    assert hrefs[0] == "copy:todas" and all(h.startswith("copy:") for h in hrefs)
    win.hide()


def test_no_icons_on_welcome_page(qt, database):
    win = show_word(qt, database, lemma=None)
    assert icons(win) == []
    win.hide()


def test_click_copies_one_source(qt, database):
    win = show_word(qt, database)
    QGuiApplication.clipboard().clear()
    click_icon(qt, win, DA)
    text = clipboard()
    assert text.startswith("caber\nv. i.\n1. Poder ser compreendido, poder estar dentro.\n2.")
    assert text.endswith("(Do lat. capere)")
    assert "Dicionário Aberto" not in text and OBJ not in text  # a palavra e a definição, sem a fonte
    assert win.statusBar().currentMessage() == "Definição copiada (Dicionário Aberto)."
    QGuiApplication.clipboard().clear()
    click_icon(qt, win, WIK)
    text = clipboard()
    assert text.startswith("caber\nverbo")
    assert "1. poder ser contido em\n   Os livros não cabem na estante.\n2. ter lugar" in text
    assert "Wikcionário" not in text
    assert titles(win) == ["caber"]  # copiar não abre aba
    win.hide()


def test_click_copies_all_sources(qt, database):
    win = show_word(qt, database)
    QGuiApplication.clipboard().clear()
    click_icon(qt, win, TODAS)
    text = clipboard()
    assert text.startswith("caber\nv. i.\n1. Poder ser compreendido")
    assert "(Do lat. capere)\n\nverbo" in text  # fontes separadas por uma linha em branco
    for name in ("Dicionário Aberto", "Wikcionário", "Caldas Aulete", "Conjugação"):
        assert name not in text, name
    assert OBJ not in text
    assert win.statusBar().currentMessage() == "Definições copiadas (Dicionário Aberto, Wikcionário)."
    win.hide()


def test_ctrl_click_on_icon_copies_without_new_tab(qt, database):
    win = show_word(qt, database)
    QGuiApplication.clipboard().clear()
    win.entry.link_new_tab.emit("copy", "todas")  # o que o Ctrl+clique (ou o botão do meio) pede
    assert clipboard().startswith("caber\nv. i.")
    assert titles(win) == ["caber"]
    win.hide()


def test_icons_follow_theme(qt, database):
    win = show_word(qt, database)
    try:
        win.apply_theme("escuro", save=False)
        assert tips(win) == [TODAS, DA, WIK]
        img = win.entry.document().resource(QTextDocument.ImageResource, QUrl(ICONE_COPIAR))
        colors = {img.pixelColor(x, y).name() for x in range(img.width()) for y in range(img.height())
                  if img.pixelColor(x, y).alpha() == 255}
        assert colors == {themes.THEMES["escuro"]["css"]["muted"]}
    finally:
        win.apply_theme("claro", save=False)  # não deixa o tema escuro para os outros testes
    win.hide()


def test_icons_survive_tab_switch(qt, database):
    win = show_word(qt, database)
    win.new_tab()
    settle(qt)
    assert icons(win) == []  # aba nova: página inicial
    win.tabbar.setCurrentIndex(0)
    settle(qt)
    assert tips(win) == [TODAS, DA, WIK]
    win.hide()


def test_copied_text_rules_and_aulete(qt, database):
    body = (
        "<h1>caber</h1><h2>Caldas Aulete</h2>"
        "<p>Exibindo o Verbete Original | <a href='aulete:updated'>ver Verbete Atualizado</a></p>"
        "<p>1. Ter espaço suficiente.</p>"
        "<p style='margin-left: 12px'>Exemplo recuado.</p>"
        "<ol><li>item numerado</li></ol>"
        "<table><tr><td>tabela</td></tr></table>"
        "<h3>subtítulo</h3><p>Fim.</p>"
        "<p>Verbetes locais próximos: <a href='w:cabe'>cabe</a> | <a href='w:cabo'>cabo</a></p>"
        "<h2>Conjugação</h2><p>cabe</p>"
    )
    doc = QTextDocument()
    doc.setHtml(body)
    b = doc.begin()
    while b.text() != "Caldas Aulete":
        b = b.next()
    expected = "1. Ter espaço suficiente.\n   Exemplo recuado.\n1. item numerado\nsubtítulo\nFim."
    assert section_text(b) == expected

    win = show_word(qt, database)
    win._aulete_entry = SimpleNamespace(found=False)  # consulta do Aulete com erro ou sem verbete
    win.set_entry(body)
    assert icons(win) == []
    win._aulete_entry = SimpleNamespace(found=True)  # consulta do Aulete com definição
    win.set_entry(body)
    assert tips(win) == [TODAS, "Copiar a definição (Caldas Aulete)"]
    win.copy_definition("todas")
    assert clipboard() == "caber\n" + expected
    win.hide()
