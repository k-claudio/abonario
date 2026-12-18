"""Abas: cada aba guarda a sua palavra, o seu "voltar/avançar" e a sua posição."""
import pytest
from PySide6.QtCore import Qt, QThreadPool

from app.core.aulete import AuleteEntry


class FakeAulete:
    """Substituto do Aulete nos testes: responde "sem internet" e nunca acessa o site."""
    cache_path = None

    def cached_count(self):
        return 0

    def get_cached_candidates(self, candidates):
        return None

    def lookup_candidates(self, candidates, force_refresh=False):
        return AuleteEntry(query=candidates[0] if candidates else "", error="sem internet (teste)")

    def close(self):
        pass


def make_window(database):
    from app.ui.main_window import MainWindow
    win = MainWindow(database, aulete=FakeAulete())
    win.persist = False  # não grava preferências do usuário
    return win


def settle(qt):
    """Espera as tarefas em segundo plano (contagens, Aulete) e processa os avisos delas."""
    QThreadPool.globalInstance().waitForDone()
    qt.processEvents()


def titles(win):
    return [win.tabbar.tabText(i) for i in range(win.tabbar.count())]


def test_each_tab_keeps_its_word(qt, database):
    win = make_window(database)
    assert titles(win) == ["Início"]
    win.open_lemma("caber")
    win.new_tab()
    win.open_lemma("fazer")
    settle(qt)
    assert titles(win) == ["caber", "fazer"]
    win.tabbar.setCurrentIndex(0)
    assert win._cur_lemma == "caber" and win.quotes.lemma == "caber"
    assert win.windowTitle().startswith("caber")
    win.tabbar.setCurrentIndex(1)
    assert win._cur_lemma == "fazer" and win.quotes.lemma == "fazer"
    settle(qt)


def test_history_is_per_tab(qt, database):
    win = make_window(database)
    win.open_lemma("caber")
    win.open_lemma("saber")
    win.new_tab()
    win.open_lemma("fazer")
    assert not win.act_back.isEnabled()  # aba nova: só uma palavra, nada para voltar
    win.tabbar.setCurrentIndex(0)
    assert win.act_back.isEnabled()
    win.go_history(-1)
    assert win._cur_lemma == "caber"
    win.tabbar.setCurrentIndex(1)
    assert win._cur_lemma == "fazer"  # o "voltar" da primeira aba não mexeu na segunda
    settle(qt)


def test_close_tabs(qt, database):
    win = make_window(database)
    win.open_lemma("caber")
    win.new_tab()
    win.open_lemma("fazer")
    win.close_tab(1)  # fecha a aba atual: volta para a vizinha
    assert titles(win) == ["caber"] and win._cur_lemma == "caber"
    win.close_tab(0)  # última aba: não fecha, volta para o início
    assert titles(win) == ["Início"]
    assert win._cur_lemma is None and win.history == []
    settle(qt)


def test_link_opens_in_new_tab(qt, database):
    win = make_window(database)
    win.open_lemma("caber")
    win.on_link_new_tab("w", "manga")  # o que o Ctrl+clique / botão do meio num link faz
    assert win.tabbar.count() == 2 and win.tabbar.currentIndex() == 1
    assert win._cur_lemma == "manga"
    win.tabbar.setCurrentIndex(0)
    assert win._cur_lemma == "caber"
    settle(qt)


def test_alt_enter_searches_in_new_tab(qt, database):
    QTest = pytest.importorskip("PySide6.QtTest").QTest
    win = make_window(database)
    win.open_lemma("caber")
    win.search.setText("fazer")
    QTest.keyClick(win.search, Qt.Key_Return, Qt.AltModifier)
    assert titles(win) == ["caber", "fazer"]
    assert win._cur_lemma == "fazer"
    settle(qt)
