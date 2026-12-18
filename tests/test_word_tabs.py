"""Duplo clique numa palavra das definições: abre a palavra numa aba nova (artigos e preposições ficam de fora)."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication, QTextCursor, QTextDocument

from app.ui.main_window import palavra_em
from test_tabs import make_window, settle, titles

QTest = pytest.importorskip("PySide6.QtTest").QTest


def test_palavra_em():
    t = "Poder exprimir-se ou realizar-se: caber no possível, 3 vezes."
    assert palavra_em(t, t.index("exprimir") + 2) == (6, 17, "exprimir-se")
    assert palavra_em(t, t.index("realizar-se") + 9) == (21, 32, "realizar-se")
    assert palavra_em(t, t.index(" ou")) is None  # espaço
    assert palavra_em(t, t.index(":")) is None  # pontuação
    assert palavra_em(t, t.index("no ")) is None  # contração (em + o)
    assert palavra_em(t, t.index("3")) is None  # número
    for w in ("na", "de", "pelo", "uma", "Ao", "às", "naquele"):
        assert palavra_em(w, 0) is None, w
    assert palavra_em("caber", 4) == (0, 5, "caber")


def show_word(qt, database, lemma="caber"):
    win = make_window(database)
    win.resize(1280, 860)
    win.show()
    if lemma:
        win.open_lemma(lemma)
    settle(qt)
    return win


def point_of(win, phrase, word=None):
    """Ponto (na área visível do verbete) no meio de `word`, dentro da 1ª ocorrência de `phrase`."""
    doc = win.entry.document()
    found = doc.find(phrase, 0, QTextDocument.FindCaseSensitively)
    assert not found.isNull(), phrase
    start = found.selectionStart() + (phrase.index(word) if word else 0)
    cur = QTextCursor(doc)
    cur.setPosition(start + len(word or phrase) // 2)
    win.entry.setTextCursor(cur)
    win.entry.ensureCursorVisible()
    r = win.entry.cursorRect(cur)
    return QPoint(r.center().x() + 1, r.center().y())


def dclick(qt, win, phrase, word=None):
    vp, p = win.entry.viewport(), point_of(win, phrase, word)
    QTest.mouseDClick(vp, Qt.LeftButton, Qt.NoModifier, p)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, p)  # a aba abre ao soltar o 2º clique
    qt.processEvents()
    settle(qt)


def test_double_click_opens_word_in_new_tab(qt, database):
    win = show_word(qt, database)
    dclick(qt, win, "compreendido")
    lemma = win.lookup.resolve("compreendido").main[0].lemma
    assert titles(win) == ["caber", lemma]
    assert win.tabbar.currentIndex() == 1 and win._cur_lemma == lemma
    assert win.search.text() == "compreendido"
    win.tabbar.setCurrentIndex(0)
    assert win._cur_lemma == "caber"  # a 1ª aba continua com o verbete de antes
    win.hide()


def test_double_click_in_example(qt, database):
    win = show_word(qt, database)
    dclick(qt, win, "cabem na estante", "estante")
    assert titles(win) == ["caber", "estante"]
    win.hide()


@pytest.mark.parametrize("phrase,word", [
    ("cabem na estante", "na"),  # contração de preposição e artigo
    ("Wikcionário", None),  # título de seção
    ("Presente", None),  # tabela de conjugação
    ("forma que também pertence", "forma"),  # seção "Formas encontradas nos textos"
])
def test_double_click_ignored(qt, database, phrase, word):
    win = show_word(qt, database)
    dclick(qt, win, phrase, word)
    assert titles(win) == ["caber"]
    win.hide()


def test_notice_before_first_section_is_ignored(qt, database):
    win = show_word(qt, database, "manga")
    dclick(qt, win, "Também é forma de", "Também")
    assert titles(win) == ["manga"]
    win.hide()


def test_single_click_does_nothing(qt, database):
    win = show_word(qt, database)
    QTest.mouseClick(win.entry.viewport(), Qt.LeftButton, Qt.NoModifier, point_of(win, "compreendido"))
    settle(qt)
    assert titles(win) == ["caber"]
    win.hide()


def test_welcome_page_has_no_word_links(qt, database):
    win = show_word(qt, database, lemma=None)
    dclick(qt, win, "forma flexionada", "forma")
    assert titles(win) == ["Início"]
    win.hide()


def test_hover_underlines_word(qt, database):
    win = show_word(qt, database)
    vp = win.entry.viewport()
    QTest.mouseMove(vp, point_of(win, "compreendido"))
    assert [s.cursor.selectedText() for s in win.entry.extraSelections()] == ["compreendido"]
    assert vp.cursor().shape() == Qt.PointingHandCursor
    QTest.mouseMove(vp, point_of(win, "cabem na estante", "na"))
    assert win.entry.extraSelections() == []
    assert vp.cursor().shape() != Qt.PointingHandCursor
    win.hide()


def test_ctrl_click_in_quotes_panel_acts_as_click(qt, database):
    win = show_word(qt, database)
    ql = win.quotes.exact
    assert ql.sents, "nenhum trecho carregado"
    sid, s = next(iter(ql.sents.items()))
    QGuiApplication.clipboard().clear()
    ql.view.link_new_tab.emit("cp", str(sid))  # o que o Ctrl+clique em "copiar" pede
    assert QGuiApplication.clipboard().text().startswith(s.text)
    win.hide()
