"""Janela principal do Abonário (Qt Widgets, sem navegador embutido)."""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import unquote

from PySide6.QtCore import (QAbstractListModel, QModelIndex, QObject, QPointF, QRectF, QRunnable, QSettings, Qt,
                            QThreadPool, QTimer, QUrl, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QColor, QFont, QGuiApplication, QIcon, QImage, QKeySequence,
                           QPainter, QPainterPath, QPen, QTextCharFormat, QTextCursor, QTextDocument,
                           QTextImageFormat)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListView, QMainWindow, QMessageBox,
                               QPushButton, QSplitter, QStyle, QTabBar, QTabWidget, QTextBrowser, QTextEdit,
                               QToolBar, QToolButton, QMenu,
                               QVBoxLayout, QWidget)

from ..core.aulete import AuleteClient, AuleteEntry, default_cache_path
from .. import __version__
from ..core.db import Database, Sentence
from ..core.lookup import Lookup, LookupResult, Reading
from ..core.textnorm import WORD_RE, normalize_token, tokenize
from . import render, themes

PAGE = 25
LAYOUTS = {"abaixo": "Abonações embaixo", "lado": "Abonações ao lado"}


def page_html(body: str) -> str:
    return f"<html><head><style>{render.CSS}</style></head><body>{body}</body></html>"


# ---------------------------------------------------------------------------
class HeadwordModel(QAbstractListModel):
    def __init__(self, heads: list[tuple[str, str]]) -> None:
        super().__init__()
        self.heads = heads

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.heads)

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and index.isValid():
            return self.heads[index.row()][1]
        return None


# -- palavras das definições: duplo clique abre a palavra numa aba nova ---------------
# artigos, preposições e as contrações delas não viram "link"
NAO_CLICAVEIS = frozenset("""
o a os as um uma uns umas
ante após até com contra de desde em entre para per perante por sem sob sobre trás pra pro pras pros
ao aos à às do da dos das no na nos nas pelo pela pelos pelas
dum duma duns dumas num numa nuns numas
dele dela deles delas nele nela neles nelas
deste desta destes destas disto desse dessa desses dessas disso
daquele daquela daqueles daquelas daquilo
neste nesta nestes nestas nisto nesse nessa nesses nessas nisso
naquele naquela naqueles naquelas naquilo
àquele àquela àqueles àquelas àquilo
""".split())
# seções do verbete que não são definições (títulos h2 que começam assim)
SECOES_SEM_PALAVRAS = ("Conjugação", "Formas encontradas")


def palavra_em(texto: str, i: int) -> tuple[int, int, str] | None:
    """(início, fim, palavra) da palavra na posição i do texto; nada se for artigo, preposição ou não for palavra."""
    for ini, fim, palavra in tokenize(texto):
        if ini <= i < fim:
            return None if normalize_token(palavra) in NAO_CLICAVEIS else (ini, fim, palavra)
        if ini > i:
            break
    return None


# -- copiar a definição: um ícone por fonte e um, ao lado da palavra, para todas -------
FONTES = ("Caldas Aulete", "Dicionário Aberto", "Wikcionário")  # títulos h2 das fontes de definição
ICONE_COPIAR = "abonario:copiar"  # nome da imagem do ícone no documento do verbete


def copy_icon(cor: str, dpr: float = 1.0, size: int = 14) -> QImage:
    """Ícone de copiar (duas folhas sobrepostas) na cor dada, na densidade de pixels da tela."""
    img = QImage(round(size * dpr), round(size * dpr), QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(cor), 1.2))
    front = QRectF(1.5, 4.5, 8, 8.5)
    back = front.translated(3, -3)
    covered = QPainterPath()
    covered.addRoundedRect(front.adjusted(-1, -1, 1, 1), 2, 2)
    whole = QPainterPath()
    whole.addRect(QRectF(0, 0, size, size))
    p.setClipPath(whole.subtracted(covered))  # a folha de trás só aparece onde a da frente não cobre
    p.drawRoundedRect(back, 1.5, 1.5)
    p.setClipping(False)
    p.drawRoundedRect(front, 1.5, 1.5)
    p.end()
    return img


def _has_link(block, prefix: str) -> bool:
    it = block.begin()
    while not it.atEnd():
        f = it.fragment()
        if f.isValid() and f.charFormat().anchorHref().startswith(prefix):
            return True
        it += 1
    return False


# linha que render.not_found_html põe depois do Aulete quando a palavra não está no banco local
SUGESTOES = "Verbetes locais próximos"


def section_text(h2) -> str:
    """Texto simples da seção que começa no título h2 (até o próximo h1/h2), para copiar.

    Itens numerados levam o número; blocos recuados (exemplos), 3 espaços. Ficam fora as tabelas,
    as linhas com links "aulete:" (controles do Aulete), a linha "Verbetes locais próximos" e o
    próprio ícone de copiar.
    """
    lines = []
    b = h2.next()
    while b.isValid() and b.blockFormat().headingLevel() not in (1, 2):
        if QTextCursor(b).currentTable() is None and not _has_link(b, "aulete:"):
            text = b.text().replace("\ufffc", "").replace("\u2028", "\n").strip()
            if text and not text.startswith(SUGESTOES):
                lst = b.textList()
                if lst is not None:
                    text = f"{lst.itemText(b) or '•'} {text}"
                elif b.blockFormat().indent() or b.blockFormat().leftMargin():
                    text = "   " + text.replace("\n", "\n   ")
                lines.append(text)
        b = b.next()
    return "\n".join(lines)


class Browser(QTextBrowser):
    link = Signal(str, str)  # tipo, valor
    link_new_tab = Signal(str, str)  # Ctrl+clique ou botão do meio: abrir numa aba nova
    word_new_tab = Signal(str)  # duplo clique numa palavra das definições: abrir numa aba nova

    def __init__(self) -> None:
        super().__init__()
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.anchorClicked.connect(self._clicked)
        self.document().setDocumentMargin(14)
        # palavras das definições: só o verbete liga (função que diz se a página tem uma palavra aberta)
        self.word_links: Callable[[], bool] | None = None
        self._pending_word: str | None = None  # palavra do duplo clique, aberta ao soltar o botão
        self._link_time = 0.0  # quando um link foi clicado: o 2º clique já cai na página nova
        self._hover: tuple[int, int] | None = None  # palavra sublinhada sob o mouse
        self._hand = False  # a mãozinha foi posta por nós (e não pelo QTextBrowser, sobre um link)
        self._normal_cursor = self.viewport().cursor()

    def _clicked(self, url) -> None:
        self._link_time = time.monotonic()
        s = url.toString()
        kind, _, value = s.partition(":")
        self.link.emit(kind, unquote(value))

    def setHtml(self, html: str) -> None:  # noqa: N802
        self._set_hover(None)  # o conteúdo muda: tira o sublinhado
        super().setHtml(html)

    # -- palavras das definições -------------------------------------------------------
    def _word_under(self, pos) -> tuple[int, int, str] | None:
        """Palavra das definições sob o ponto (área visível): (início, fim) no documento e a palavra."""
        if self.word_links is None or not self.word_links() or self.anchorAt(pos):
            return None
        doc = self.document()
        p = doc.documentLayout().hitTest(
            QPointF(pos.x() + self.horizontalScrollBar().value(), pos.y() + self.verticalScrollBar().value()),
            Qt.ExactHit)
        if p < 0:
            return None
        block = doc.findBlock(p)
        if block.blockFormat().headingLevel() or QTextCursor(block).currentTable() is not None:
            return None  # títulos e tabelas (conjugação)
        sec = block.previous()
        while sec.isValid() and sec.blockFormat().headingLevel() != 2:
            sec = sec.previous()
        if not sec.isValid() or sec.text().startswith(SECOES_SEM_PALAVRAS):
            return None  # avisos antes da 1ª seção, conjugação, formas encontradas
        found = palavra_em(block.text(), p - block.position())
        if found is None:
            return None
        start, end, word = found
        return block.position() + start, block.position() + end, word

    def _set_hover(self, span: tuple[int, int] | None, over_link: bool = False) -> None:
        """Sublinha a palavra sob o mouse e põe a mãozinha (span=None desfaz)."""
        if span != self._hover:
            self._hover = span
            sels = []
            if span:
                cur = QTextCursor(self.document())
                cur.setPosition(span[0])
                cur.setPosition(span[1], QTextCursor.KeepAnchor)
                fmt = QTextCharFormat()
                fmt.setFontUnderline(True)
                sel = QTextEdit.ExtraSelection()
                sel.cursor = cur
                sel.format = fmt
                sels.append(sel)
            self.setExtraSelections(sels)
        if span and not self._hand:
            self._hand = True
            self.viewport().setCursor(Qt.PointingHandCursor)
        elif not span and self._hand:
            self._hand = False
            if not over_link:  # sobre um link, o QTextBrowser já cuida do cursor
                self.viewport().setCursor(self._normal_cursor)

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        super().mouseMoveEvent(ev)
        pos = ev.position().toPoint()
        found = None if ev.buttons() else self._word_under(pos)
        self._set_hover(found[:2] if found else None, over_link=bool(self.anchorAt(pos)))

    def leaveEvent(self, ev) -> None:  # noqa: N802
        self._set_hover(None)
        super().leaveEvent(ev)

    def mouseDoubleClickEvent(self, ev) -> None:  # noqa: N802
        """Duplo clique numa palavra das definições: guarda a palavra (a aba abre ao soltar o botão)."""
        interval = QGuiApplication.styleHints().mouseDoubleClickInterval() / 1000
        if ev.button() == Qt.LeftButton and time.monotonic() - self._link_time > interval:
            found = self._word_under(ev.position().toPoint())
            if found:
                self._pending_word = found[2]
                ev.accept()
                return
        super().mouseDoubleClickEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        """Fim do duplo clique numa palavra; ou botão do meio / Ctrl + botão esquerdo num link: aba nova."""
        word, self._pending_word = self._pending_word, None
        if word:
            super().mouseReleaseEvent(ev)  # a palavra não é link: o clique termina sem ativar nada
            QTimer.singleShot(0, lambda: self.word_new_tab.emit(word))
            return
        href = self.anchorAt(ev.position().toPoint())
        middle = ev.button() == Qt.MiddleButton
        ctrl_left = ev.button() == Qt.LeftButton and bool(ev.modifiers() & Qt.ControlModifier)
        if href and (middle or ctrl_left):
            self._link_time = time.monotonic()
            kind, _, value = href.partition(":")
            self.link_new_tab.emit(kind, unquote(value))
            ev.accept()
            return
        super().mouseReleaseEvent(ev)


class SearchBox(QLineEdit):
    """Campo de busca; Alt+Enter pede a pesquisa numa aba nova."""
    new_tab_requested = Signal()

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and ev.modifiers() & Qt.AltModifier:
            self.new_tab_requested.emit()
            ev.accept()
            return
        super().keyPressEvent(ev)


class HeadwordList(QListView):
    """Lista de verbetes; botão do meio, ou Ctrl + botão esquerdo, abre a palavra numa aba nova."""
    open_in_new_tab = Signal(QModelIndex)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        idx = self.indexAt(ev.position().toPoint())
        middle = ev.button() == Qt.MiddleButton
        ctrl_left = ev.button() == Qt.LeftButton and bool(ev.modifiers() & Qt.ControlModifier)
        if idx.isValid() and (middle or ctrl_left):
            self.open_in_new_tab.emit(idx)
            ev.accept()
            return
        super().mouseReleaseEvent(ev)


class TabBar(QTabBar):
    """Barra de abas; o botão do meio sobre uma aba a fecha (como no navegador)."""
    middle_clicked = Signal(int)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.MiddleButton:
            i = self.tabAt(ev.position().toPoint())
            if i >= 0:
                self.middle_clicked.emit(i)
                ev.accept()
                return
        super().mouseReleaseEvent(ev)


@dataclass
class TabState:
    """O "caderninho" de cada aba: o que é guardado ao sair dela e reaberto ao voltar."""
    title: str = "Início"
    history: list = field(default_factory=list)   # o "voltar/avançar" desta aba
    hpos: int = -1
    res: LookupResult | None = None               # palavra pesquisada e sua análise
    lemma: str | None = None                      # verbete aberto
    aulete_entry: object = None                   # verbete do Aulete já carregado
    aulete_mode: str = "original"                 # versão do Aulete escolhida
    body: str = ""                                # páginas sem verbete (início, definições)
    scroll: int = 0                               # posição de leitura no verbete
    quotes: tuple | None = None                   # o que o painel de trechos mostrava
    quotes_tab: int = 0
    search_text: str = ""


# -- contagem em segundo plano ------------------------------------------------------------
class _CountSignals(QObject):
    done = Signal(int, int)


class _CountTask(QRunnable):
    def __init__(self, fn, token: int, signals: _CountSignals) -> None:
        super().__init__()
        self.fn, self.token, self.signals = fn, token, signals

    def run(self) -> None:
        try:
            n = self.fn()
        except Exception:  # noqa: BLE001
            n = -1
        try:
            self.signals.done.emit(self.token, n)
        except RuntimeError:  # painel já fechado (programa encerrando)
            pass


# -- consulta online ao Aulete ------------------------------------------------------------
class _AuleteSignals(QObject):
    done = Signal(int, object, bool)


class _AuleteTask(QRunnable):
    def __init__(
        self,
        client: AuleteClient,
        candidates: list[str],
        token: int,
        signals: _AuleteSignals,
        force_refresh: bool = False,
    ) -> None:
        super().__init__()
        self.client = client
        self.candidates = candidates
        self.token = token
        self.signals = signals
        self.force_refresh = force_refresh

    def run(self) -> None:
        try:
            entry = self.client.lookup_candidates(self.candidates, force_refresh=self.force_refresh)
        except Exception as exc:  # noqa: BLE001
            entry = AuleteEntry(query=self.candidates[0] if self.candidates else "", error=str(exc))
        try:
            self.signals.done.emit(self.token, entry, self.force_refresh)
        except RuntimeError:  # janela já fechada (programa encerrando)
            pass


class QuotesList(QWidget):
    """Lista paginada de trechos para um conjunto de termos."""
    counted = Signal()

    def __init__(self, db: Database, owner: "QuotesPanel") -> None:
        super().__init__()
        self.db, self.owner = db, owner
        self.view = Browser()
        self.view.link.connect(self._link)
        self.view.link_new_tab.connect(self._link)  # Ctrl+clique / botão do meio: como clique normal
        self.more = QPushButton("Carregar mais trechos")
        self.more.clicked.connect(self.load_more)
        self.info = QLabel()
        bar = QHBoxLayout()
        bar.addWidget(self.info, 1)
        bar.addWidget(self.more)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view, 1)
        lay.addLayout(bar)
        self.terms: list[str] = []
        self.termset: set[str] = set()
        self.parts: list[str] = []
        self.sents: dict[int, Sentence] = {}
        self.last_rk = 0
        self.total: int | None = None
        self.token = 0
        self.signals = _CountSignals()
        self.signals.done.connect(self._count_done)
        self.empty_msg = ""
        self._has_more = False
        self.phrase: list[str] | None = None

    def set_terms(self, terms: list[str], empty_msg: str = "", phrase: list[str] | None = None) -> None:
        """terms: formas (busca por qualquer uma); phrase: palavras de uma expressão (em sequência)."""
        self.token += 1
        self.phrase = phrase if phrase and len(phrase) > 1 else None
        self.terms = list(self.phrase) if self.phrase else [t for t in dict.fromkeys(terms) if t]
        self.termset = set(self.terms)
        self.parts, self.sents, self.last_rk, self.total = [], {}, 0, None
        self.empty_msg = empty_msg
        if self.terms:
            db, terms_, words = self.db, list(self.terms), self.phrase
            if words:
                fn = lambda: db.count_filtered(  # noqa: E731
                    list(dict.fromkeys(words)), lambda t: render.contains_phrase(t, words, db.terms_for))
            else:
                fn = lambda: db.count_sentences(terms_)  # noqa: E731
            QThreadPool.globalInstance().start(_CountTask(fn, self.token, self.signals))
        self.load_more(reset=True)

    def _count_done(self, token: int, n: int) -> None:
        if token == self.token:
            self.total = n if n >= 0 else None
            self._update_info()
            self.counted.emit()

    def _update_info(self) -> None:
        shown = len(self.sents)
        tot = "…" if self.total is None else render.fmt_n(self.total)
        self.info.setText(f"{render.fmt_n(shown)} de {tot} trechos" if self.terms else "")
        self.more.setEnabled(bool(self.terms) and (self.total is None or shown < self.total) and self._has_more)

    def load_more(self, reset: bool = False) -> None:
        country, author = self.owner.filters()
        words = self.phrase
        op = "OR"
        if words:  # expressão: todas as palavras, depois confere a sequência exata
            op = "AND"
            accept = lambda t: render.contains_phrase(t, words, self.db.terms_for)  # noqa: E731
        elif not self.owner.proper_query():  # pula trechos em que a palavra só aparece como nome próprio
            accept = lambda t: render.has_common_match(t, self.termset, self.db.terms_for)  # noqa: E731
        else:
            accept = None
        try:
            terms = list(dict.fromkeys(self.terms))
            new, self.last_rk = self.db.sentences(terms, self.last_rk, PAGE, country, author, accept, op)
        except Exception:  # noqa: BLE001  nunca deixa na tela os trechos da busca anterior
            new = []
        self._has_more = len(new) == PAGE
        for s in new:
            self.sents[s.id] = s
            self.parts.append(render.quote_html(s, self.termset, self.db.terms_for, words))
        self.rerender(keep_scroll=not reset)
        self._update_info()

    def rerender(self, keep_scroll: bool = True) -> None:
        """Redesenha os trechos já carregados (usado também ao trocar de tema)."""
        bar = self.view.verticalScrollBar()
        pos = bar.value() if keep_scroll else 0
        if not self.parts:
            msg = self.empty_msg or "Nenhum trecho encontrado nos textos."
            self.view.setHtml(page_html(f'<p class="muted">{render.e(msg)}</p>'))
        else:
            self.view.setHtml(page_html("".join(self.parts)))
        bar.setValue(pos)

    def _link(self, kind: str, value: str) -> None:
        if not value.isdigit():
            return
        s = self.sents.get(int(value))
        if kind == "cp" and s:
            QGuiApplication.clipboard().setText(f"{s.text}\n— {s.work.citation()}")
            self.owner.window().statusBar().showMessage("Trecho copiado com a referência.", 4000)
        elif kind == "ctx" and s:
            ContextDialog(self.db, s, self.termset, self, self.phrase).exec()


class ContextDialog(QDialog):
    def __init__(self, db: Database, s: Sentence, termset: set[str], parent=None,
                 phrase: list[str] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Contexto")
        self.resize(720, 460)
        view = QTextBrowser()
        parts = []
        for sid, text in db.context(s.id, 4):
            if phrase:
                body = render.highlight_phrase(text, phrase, db.terms_for)
            else:
                body = render.highlight(text, termset, db.terms_for)
            parts.append(f"<p><b>{body}</b></p>" if sid == s.id else f'<p class="muted">{body}</p>')
        parts.append(f'<p class="qcit">— {render.e(s.work.citation())}</p>')
        view.setHtml(page_html("".join(parts)))
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        copy = buttons.addButton("Copiar trecho", QDialogButtonBox.ActionRole)
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(f"{s.text}\n— {s.work.citation()}"))
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(view)
        lay.addWidget(buttons)


class QuotesPanel(QWidget):
    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self.title = QLabel("Abonações")
        f = self.title.font()
        f.setBold(True)
        self.title.setFont(f)
        self.country = QComboBox()
        self.country.addItem("Brasil e Portugal", "")
        self.country.addItem("Só autores brasileiros", "BR")
        self.country.addItem("Só autores portugueses", "PT")
        self.author = QLineEdit()
        self.author.setPlaceholderText("filtrar por autor")
        self.author.setClearButtonEnabled(True)
        self.author.setMaximumWidth(220)
        self.no_amb = QCheckBox("excluir formas ambíguas")
        self.no_amb.setToolTip("Na aba de todas as formas, ignora formas que também pertencem a outro lema")
        self.header = QGridLayout()
        self.header.setContentsMargins(0, 0, 0, 0)
        self._compact: bool | None = None
        self.set_compact(False)
        self.tabs = QTabWidget()
        self.exact = QuotesList(db, self)
        self.all = QuotesList(db, self)
        self.tabs.addTab(self.exact, "Esta forma")
        self.tabs.addTab(self.all, "Todas as formas")
        self.exact.counted.connect(self._labels)
        self.all.counted.connect(self._labels)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.addLayout(self.header)
        lay.addWidget(self.tabs, 1)
        self.country.currentIndexChanged.connect(self.reload)
        self.author.editingFinished.connect(self.reload)
        self.no_amb.toggled.connect(self.reload)
        self.form = ""
        self.lemma = ""
        self.query = ""
        self.forms: list[str] = []

    TITLE = "Abonações — trechos de escritores brasileiros e portugueses"

    def set_compact(self, compact: bool) -> None:
        """Cabeçalho numa linha (abonações embaixo) ou em duas (abonações ao lado, coluna estreita)."""
        if compact == self._compact:
            return
        self._compact = compact
        h = self.header
        for w in (self.title, self.no_amb, self.country, self.author):
            h.removeWidget(w)
        for col in range(4):
            h.setColumnStretch(col, 0)
        if compact:
            h.addWidget(self.title, 0, 0, 1, 4)
            h.addWidget(self.no_amb, 1, 0)
            h.addWidget(self.country, 1, 1)
            h.addWidget(self.author, 1, 2)
            h.setColumnStretch(3, 1)
            self.title.setText("Abonações")
        else:
            h.addWidget(self.title, 0, 0)
            h.addWidget(self.no_amb, 0, 1)
            h.addWidget(self.country, 0, 2)
            h.addWidget(self.author, 0, 3)
            h.setColumnStretch(0, 1)
            self.title.setText(self.TITLE)

    def filters(self) -> tuple[str, str]:
        return self.country.currentData() or "", self.author.text().strip()

    def proper_query(self) -> bool:
        """O usuário pesquisou um nome próprio (Brasil, Lisboa)? Então não filtra maiúsculas."""
        return bool(self.lemma[:1].isupper() or self.query[:1].isupper())

    def set_queries(self, form: str, lemma: str | None, forms: list[str], query: str = "") -> None:
        lemma = lemma or ""
        self.form, self.lemma, self.forms, self.query = form, lemma, forms, query
        self.reload()
        multi = len(WORD_RE.findall(lemma)) > 1  # expressão: não há "outras formas"
        self.tabs.setCurrentIndex(0 if (not lemma or multi or form != lemma.lower()) else 1)

    def _set_exact(self, form: str) -> None:
        words = [normalize_token(w) for w in WORD_RE.findall(form)] if form else []
        if len(words) > 1:
            self.exact.set_terms([], "A expressão não aparece, nessa sequência, nos textos.", phrase=words)
        else:
            self.exact.set_terms(words)

    def show_form(self, form: str) -> None:
        self.form = form
        self._set_exact(form)
        self._labels()
        self.tabs.setCurrentIndex(0)

    def reload(self) -> None:
        self._set_exact(self.form)
        multi = len(WORD_RE.findall(self.lemma)) > 1
        forms = [] if multi else self.forms
        if self.no_amb.isChecked() and forms:
            amb = self.db.lemma_count(forms)
            forms = [f for f in forms if amb.get(f, 0) <= 1 or f == self.lemma.lower()]
        self.all.set_terms(forms, "Sem trechos para as formas deste lema.")
        self.tabs.setTabEnabled(1, bool(self.lemma) and not multi)
        self._labels()

    def _labels(self) -> None:
        def n(lst: QuotesList) -> str:
            return "" if lst.total is None else f" ({render.fmt_n(lst.total)})"
        multi = len(WORD_RE.findall(self.form)) > 1
        label0 = "Esta expressão" if multi else "Esta forma"
        self.tabs.setTabText(0, f"{label0}: {self.form}{n(self.exact)}" if self.form else label0)
        if self.lemma and len(WORD_RE.findall(self.lemma)) > 1:
            self.tabs.setTabText(1, "Todas as formas")
        else:
            self.tabs.setTabText(1, f"Todas as formas de {self.lemma}{n(self.all)}" if self.lemma else "Todas as formas")
        self.title.setText("Abonações" if self._compact else self.TITLE)

    def zoom(self, step: int) -> None:
        for b in (self.exact.view, self.all.view):
            b.zoomIn(step) if step > 0 else b.zoomOut(-step)

    def restyle(self, muted: str) -> None:
        for lst in (self.exact, self.all):
            lst.info.setStyleSheet(f"color:{muted}")
            lst.rerender()


# ---------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, db: Database, aulete: AuleteClient | None = None) -> None:
        super().__init__()
        self.db = db
        self.lookup = Lookup(db)
        self.aulete = aulete or AuleteClient(cache_path=default_cache_path(db.path))
        self._aulete_signals = _AuleteSignals()
        self._aulete_signals.done.connect(self._aulete_done)
        self._aulete_token = 0
        self._aulete_mode = "original"
        self._aulete_entry: AuleteEntry | None = None
        self._cur_res: LookupResult | None = None
        self._cur_lemma: str | None = None
        self.settings = QSettings("Abonario", "Abonario")
        self.history: list[tuple[str, str]] = []
        self.hpos = -1
        self.zoom_level = 0
        self.setWindowTitle("Abonário — dicionário da língua portuguesa com abonações")
        self.resize(1280, 860)

        # barra de ferramentas
        tb = QToolBar("Navegação")
        tb.setMovable(False)
        self.addToolBar(tb)
        st = self.style()
        self.act_back = QAction(st.standardIcon(QStyle.SP_ArrowBack), "Voltar", self)
        self.act_back.setShortcut(QKeySequence.Back)
        self.act_back.triggered.connect(lambda: self.go_history(-1))
        self.act_fwd = QAction(st.standardIcon(QStyle.SP_ArrowForward), "Avançar", self)
        self.act_fwd.setShortcut(QKeySequence.Forward)
        self.act_fwd.triggered.connect(lambda: self.go_history(1))
        tb.addAction(self.act_back)
        tb.addAction(self.act_fwd)
        self.search = SearchBox()
        self.search.new_tab_requested.connect(lambda: self.do_search(new_tab=True))
        self.search.setPlaceholderText("Pesquise uma palavra ou forma flexionada — ex.: fizéramos, coubesse, meninas, coracao, *ção")
        self.search.setClearButtonEnabled(True)
        f = self.search.font()
        f.setPointSize(f.pointSize() + 2)
        self.search.setFont(f)
        self.search.returnPressed.connect(self.do_search)
        self.search.textEdited.connect(self.scroll_list)
        self.mode = QComboBox()
        self.mode.addItem("Palavra ou forma", "word")
        self.mode.addItem("Nas definições", "defs")
        go = QPushButton("Pesquisar")
        go.clicked.connect(self.do_search)
        tb.addWidget(self.search)
        tb.addWidget(self.mode)
        tb.addWidget(go)
        find = QAction("Pesquisar", self)
        find.setShortcut(QKeySequence.Find)
        find.triggered.connect(lambda: (self.search.setFocus(), self.search.selectAll()))
        self.addAction(find)
        # atalhos das abas: Ctrl+T nova, Ctrl+W fecha, Ctrl+Tab / Ctrl+Shift+Tab alternam
        for text, keys, slot in (
            ("Nova aba", QKeySequence.AddTab, lambda: self.new_tab()),
            ("Fechar aba", QKeySequence.Close, lambda: self.close_tab(self.tabbar.currentIndex())),
            ("Próxima aba", QKeySequence.NextChild, lambda: self._cycle_tab(1)),
            ("Aba anterior", QKeySequence.PreviousChild, lambda: self._cycle_tab(-1)),
        ):
            act = QAction(text, self)
            act.setShortcuts(keys)
            act.triggered.connect(slot)
            self.addAction(act)
        tb.addSeparator()
        a_minus = QAction("A−", self)
        a_minus.setShortcut(QKeySequence.ZoomOut)
        a_minus.triggered.connect(lambda: self.zoom(-1))
        a_plus = QAction("A+", self)
        a_plus.setShortcut(QKeySequence.ZoomIn)
        a_plus.triggered.connect(lambda: self.zoom(1))
        tb.addAction(a_minus)
        tb.addAction(a_plus)
        # tema: claro, sépia ou escuro
        self.theme_btn = QToolButton()
        self.theme_btn.setText("Tema")
        self.theme_btn.setToolTip("Aparência: claro, sépia ou escuro")
        self.theme_btn.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self)
        group = QActionGroup(self)
        group.setExclusive(True)
        self.theme_actions: dict[str, QAction] = {}
        for key, t in themes.THEMES.items():
            act = QAction(t["label"], self, checkable=True)
            act.triggered.connect(lambda _checked=False, k=key: self.apply_theme(k))
            group.addAction(act)
            menu.addAction(act)
            self.theme_actions[key] = act
        self.theme_btn.setMenu(menu)
        tb.addWidget(self.theme_btn)
        # disposição: abonações embaixo do verbete ou ao lado (escolha de cada usuário)
        self.layout_btn = QToolButton()
        self.layout_btn.setText("Disposição")
        self.layout_btn.setToolTip("Abonações embaixo do verbete ou ao lado dele")
        self.layout_btn.setPopupMode(QToolButton.InstantPopup)
        lmenu = QMenu(self)
        lgroup = QActionGroup(self)
        lgroup.setExclusive(True)
        self.layout_actions: dict[str, QAction] = {}
        for key, label in LAYOUTS.items():
            act = QAction(label, self, checkable=True)
            act.triggered.connect(lambda _checked=False, k=key: self.set_layout(k))
            lgroup.addAction(act)
            lmenu.addAction(act)
            self.layout_actions[key] = act
        self.layout_btn.setMenu(lmenu)
        tb.addWidget(self.layout_btn)
        a_about = QAction("Fontes e licenças", self)
        a_about.triggered.connect(self.about)
        tb.addAction(a_about)

        # lista de verbetes
        self.model = HeadwordModel(db.headwords())
        self.list = HeadwordList()
        self.list.open_in_new_tab.connect(lambda idx: self.list_open(idx, new_tab=True))
        self.list.setModel(self.model)
        self.list.setUniformItemSizes(True)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.activated.connect(self.list_open)
        self.list.clicked.connect(self.list_open)
        self.list.setMinimumWidth(190)

        self.entry = Browser()
        self.entry.link.connect(self.on_link)
        self.entry.link_new_tab.connect(self.on_link_new_tab)
        # duplo clique numa palavra das definições (com uma palavra aberta): abre numa aba nova
        self.entry.word_links = lambda: self._cur_res is not None
        self.entry.word_new_tab.connect(lambda w: self.on_link_new_tab("w", w))
        self.quotes = QuotesPanel(db)
        right = QSplitter(Qt.Vertical)  # orientação trocada por set_layout()
        right.addWidget(self.entry)
        right.addWidget(self.quotes)
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 2)
        right.setChildrenCollapsible(False)
        self.split = right
        self.layout_mode: str | None = None
        self._split_states: dict[str, object] = {}
        # abas: cada uma guarda uma palavra (verbete, trechos e "voltar/avançar" próprios)
        self.tabbar = TabBar()
        self.tabbar.setTabsClosable(True)
        self.tabbar.setMovable(True)
        self.tabbar.setDocumentMode(True)
        self.tabbar.setExpanding(False)
        self.tabbar.setElideMode(Qt.ElideRight)
        self.tabbar.currentChanged.connect(self._tab_changed)
        self.tabbar.tabCloseRequested.connect(self.close_tab)
        self.tabbar.middle_clicked.connect(self.close_tab)
        self.tabbar.tabMoved.connect(self._tab_moved)
        new_btn = QToolButton()
        new_btn.setText("+")
        new_btn.setToolTip("Nova aba (Ctrl+T)")
        new_btn.setAutoRaise(True)
        new_btn.clicked.connect(lambda: self.new_tab())
        tabrow = QHBoxLayout()
        tabrow.setContentsMargins(0, 0, 0, 0)
        tabrow.setSpacing(2)
        tabrow.addWidget(self.tabbar)
        tabrow.addWidget(new_btn)
        tabrow.addStretch(1)
        content = QWidget()
        clay = QVBoxLayout(content)
        clay.setContentsMargins(0, 0, 0, 0)
        clay.setSpacing(0)
        clay.addLayout(tabrow)
        clay.addWidget(right, 1)
        self.tab_states: list[TabState] = []
        self._cur_tab: TabState | None = None
        self._tab_loading = False
        main = QSplitter(Qt.Horizontal)
        main.addWidget(self.list)
        main.addWidget(content)
        main.setStretchFactor(1, 1)
        main.setSizes([230, 1050])
        self.hsplit = main
        self.setCentralWidget(main)
        s = db.stats
        cached = self.aulete.cached_count()
        cached_txt = f" ({render.fmt_n(cached)} salvos offline)" if cached else ""
        self.statusBar().showMessage(
            f"Busca primária: aulete.com.br (Verbete Original){cached_txt} · base local: "
            f"{render.fmt_n(s['verbetes'])} verbetes · {render.fmt_n(s['formas'])} formas · "
            f"{render.fmt_n(s['trechos'])} trechos de {render.fmt_n(s['obras'])} obras")
        self._restore()
        self._entry_body = ""
        self._muted = themes.THEMES["claro"]["css"]["muted"]  # cor do ícone de copiar (segue o tema)
        self._native_style = QApplication.instance().style().name()
        self.set_entry(self.welcome())
        first = TabState(body=self._entry_body)
        self.tab_states.append(first)
        self._cur_tab = first
        self._tab_loading = True
        self.tabbar.addTab("Início")
        self._tab_loading = False
        self.apply_theme(str(self.settings.value("theme", "claro")), save=False)
        self._nav_buttons()

    # -- tema e conteúdo ---------------------------------------------------------------
    def set_entry(self, body: str) -> None:
        self._entry_body = body
        self.entry.setHtml(page_html(body))
        self._add_copy_icons()

    # -- copiar a definição ------------------------------------------------------------
    def _copy_sections(self) -> list[tuple[int, str, str]]:
        """Fontes do verbete exibido que têm definição: (nº do bloco do título, título, texto)."""
        if self._cur_res is None:
            return []
        aulete_ok = self._aulete_entry is not None and self._aulete_entry.found
        out = []
        b = self.entry.document().begin()
        while b.isValid():
            if b.blockFormat().headingLevel() == 2:
                title = b.text().replace(chr(0xFFFC), "").strip()
                if title.startswith(FONTES) and (aulete_ok or not title.startswith("Caldas Aulete")):
                    text = section_text(b)
                    if text:
                        out.append((b.blockNumber(), title, text))
            b = b.next()
        return out

    def _add_copy_icons(self) -> None:
        """Ícone de copiar no título de cada fonte com definição e, se houver alguma, ao lado da palavra (h1)."""
        sections = self._copy_sections()
        if not sections:
            return
        doc = self.entry.document()
        doc.addResource(QTextDocument.ImageResource, QUrl(ICONE_COPIAR),
                        copy_icon(self._muted, self.entry.devicePixelRatioF()))
        for number, title, _ in sections:
            self._insert_copy_icon(doc.findBlockByNumber(number), f"copy:{number}",
                                   f"Copiar a definição ({title.split(' (')[0]})")
        h1 = self._h1()
        if h1.isValid():
            self._insert_copy_icon(h1, "copy:todas", "Copiar as definições de todas as fontes")

    def _h1(self):
        """Bloco do título da palavra (h1) no verbete exibido; inválido se não houver."""
        b = self.entry.document().begin()
        while b.isValid() and b.blockFormat().headingLevel() != 1:
            b = b.next()
        return b

    @staticmethod
    def _insert_copy_icon(block, href: str, tip: str) -> None:
        cur = QTextCursor(block)
        cur.movePosition(QTextCursor.EndOfBlock)
        space = cur.charFormat()
        space.setToolTip(tip)  # a dica aparece também com o mouse na metade esquerda do ícone
        cur.insertText("  ", space)
        fmt = QTextImageFormat()
        fmt.setName(ICONE_COPIAR)
        fmt.setWidth(14)
        fmt.setHeight(14)
        fmt.setVerticalAlignment(QTextCharFormat.AlignMiddle)
        fmt.setAnchor(True)
        fmt.setAnchorHref(href)
        fmt.setToolTip(tip)
        cur.insertImage(fmt)

    def copy_definition(self, which: str) -> None:
        """Copia a palavra e a definição de uma fonte (nº do bloco do título) ou de todas ("todas").

        O nome das fontes não entra no texto; definições de fontes diferentes ficam separadas por uma linha
        em branco.
        """
        sections = self._copy_sections()
        if which != "todas":
            sections = [s for s in sections if str(s[0]) == which]
        if not sections:
            return
        text = "\n\n".join(body for _, _, body in sections)
        h1 = self._h1()
        word = h1.text().replace(chr(0xFFFC), "").strip() if h1.isValid() else ""
        if word:
            text = f"{word}\n{text}"
        QGuiApplication.clipboard().setText(text)
        names = ", ".join(title.split(" (")[0] for _, title, _ in sections)
        what = "Definições copiadas" if which == "todas" else "Definição copiada"
        self.statusBar().showMessage(f"{what} ({names}).", 4000)

    def apply_theme(self, name: str, save: bool = True) -> None:
        if name not in themes.THEMES:
            name = "claro"
        t = themes.THEMES[name]
        app = QApplication.instance()
        app.setStyle(t["style"] or self._native_style)
        app.setPalette(themes.palette(t) if t["palette"] else app.style().standardPalette())
        render.CSS = themes.css(t)
        self._muted = t["css"]["muted"]
        bar = self.entry.verticalScrollBar()
        pos = bar.value()
        self.set_entry(self._entry_body)  # remonta com as cores novas (e os ícones de copiar)
        bar.setValue(pos)
        self.quotes.restyle(t["css"]["muted"])
        st = app.style()
        for act, sp in ((self.act_back, QStyle.SP_ArrowBack), (self.act_fwd, QStyle.SP_ArrowForward)):
            icon = st.standardIcon(sp)
            if name == "escuro":  # ícones padrão são escuros: pinta com a cor do texto
                pm = icon.pixmap(32, 32)
                p = QPainter(pm)
                p.setCompositionMode(QPainter.CompositionMode_SourceIn)
                p.fillRect(pm.rect(), QColor(t["css"]["text"]))
                p.end()
                icon = QIcon(pm)
            act.setIcon(icon)
        self.theme_actions[name].setChecked(True)
        self.theme = name
        if save and self.persist:
            self.settings.setValue("theme", name)

    # -- disposição -----------------------------------------------------------------
    def set_layout(self, name: str, save: bool = True) -> None:
        """'abaixo': abonações embaixo do verbete; 'lado': verbete | abonações, lado a lado."""
        if name not in LAYOUTS:
            name = "abaixo"
        cur = self.layout_mode
        if cur and cur != name:
            self._split_states[cur] = self.split.saveState()
        restored = False
        state = self._split_states.get(name)
        if state is not None and cur != name:
            restored = self.split.restoreState(state)
        self.split.setOrientation(Qt.Horizontal if name == "lado" else Qt.Vertical)
        if not restored and cur != name:
            sizes = [500, 500] if name == "lado" else [600, 400]
            self.split.setSizes(sizes)
            # reaplica depois que a janela calcular o tamanho real (proporção: meio a meio / 60-40)
            QTimer.singleShot(0, lambda s=sizes, n=name: self.layout_mode == n and self.split.setSizes(s))
        self.quotes.set_compact(name == "lado")
        self.layout_actions[name].setChecked(True)
        self.layout_mode = name
        if save and self.persist:
            self.settings.setValue("layout", name)

    # -- estado ------------------------------------------------------------------
    def _restore(self) -> None:
        g = self.settings.value("geometry")
        if g is not None:
            self.restoreGeometry(g)
        legacy = self.settings.value("vsplit")  # versões anteriores: só havia "abaixo"
        for key in LAYOUTS:
            v = self.settings.value(f"split_{key}")
            if v is None and key == "abaixo":
                v = legacy
            if v is not None:
                self._split_states[key] = v
        self.set_layout(str(self.settings.value("layout", "abaixo")), save=False)
        z = int(self.settings.value("zoom", 0))
        if z:
            self.zoom(z)

    persist = True  # o modo de teste (--smoke) não grava preferências

    def closeEvent(self, ev) -> None:  # noqa: N802
        if self.persist:
            self.settings.setValue("geometry", self.saveGeometry())
            if self.layout_mode:
                self._split_states[self.layout_mode] = self.split.saveState()
                self.settings.setValue("layout", self.layout_mode)
            for key, state in self._split_states.items():
                self.settings.setValue(f"split_{key}", state)
            self.settings.setValue("zoom", self.zoom_level)
        self.aulete.close()
        super().closeEvent(ev)

    def zoom(self, step: int) -> None:
        self.zoom_level += step
        (self.entry.zoomIn(step) if step > 0 else self.entry.zoomOut(-step))
        self.quotes.zoom(step)

    def welcome(self) -> str:
        s = self.db.stats
        cached = self.aulete.cached_count()
        cached_txt = f" · {render.fmt_n(cached)} verbetes do Aulete salvos offline" if cached else ""
        return (
            "<h1>Abonário</h1>"
            "<p>Dicionário da língua portuguesa com consulta primária no Caldas Aulete "
            "(<i>aulete.com.br</i>, priorizando o <b>Verbete Original</b>) e abonações de escritores "
            "brasileiros e portugueses.</p>"
            "<h2>Como usar</h2><ul>"
            "<li>Digite qualquer palavra ou <b>forma flexionada</b>: <a href='w:fizéramos'>fizéramos</a>, "
            "<a href='w:coubesse'>coubesse</a>, <a href='w:meninas'>meninas</a>, "
            "<a href='w:dir-lhe-ia'>dir-lhe-ia</a>. O programa encontra o verbete-base, consulta "
            "o <b>Verbete Original</b> no Aulete e exibe abaixo as fontes locais e abonações.</li>"
            "<li><b>Acesso offline:</b> todo verbete encontrado no Aulete é salvo automaticamente no cache "
            "local para abrir instantaneamente sem internet nas próximas consultas (use <i>atualizar</i> "
            "para recarregar quando estiver online).</li>"
            "<li>Também reconhece grafias antigas: <a href='w:pharmacia'>pharmacia</a>, "
            "<a href='w:elle'>elle</a>, <a href='w:hontem'>hontem</a>; e palavras sem acento: "
            "<a href='w:coracao'>coracao</a>.</li>"
            "<li>Use <b>*</b> como coringa (<a href='w:*ção'>*ção</a>) ou escolha <i>Nas definições</i> "
            "para buscar dentro dos verbetes locais.</li>"
            "<li>No painel de abonações, a primeira aba mostra os trechos com a forma pesquisada; a segunda, "
            "com todas as formas do lema. Clique numa forma da conjugação para ver só os trechos dela.</li>"
            "<li><b>Abas:</b> <b>+</b> ou Ctrl+T abre uma aba nova; Ctrl+clique (ou o botão do meio do mouse) "
            "numa palavra a abre em outra aba; <b>clique duas vezes</b> numa palavra das definições para "
            "abri-la em outra aba (artigos e preposições ficam de fora); Alt+Enter na busca pesquisa numa aba "
            "nova; Ctrl+Tab passa "
            "para a próxima aba; Ctrl+W fecha a aba.</li>"
            "<li><b>Copiar:</b> o ícone ao lado do nome de cada fonte copia a palavra e a definição dela; "
            "o que fica ao lado da palavra copia a palavra e as definições de todas as fontes.</li></ul>"
            f"<p class='muted'>Base local: {render.fmt_n(s['verbetes'])} verbetes · {render.fmt_n(s['formas'])} formas · "
            f"{render.fmt_n(s['trechos'])} trechos de {render.fmt_n(s['obras'])} obras{cached_txt}.</p>"
        )

    # -- abas ------------------------------------------------------------------------
    def _set_title(self, text: str) -> None:
        """Título da janela e da aba atual (o nome da palavra aberta)."""
        self.setWindowTitle(f"{text} — Abonário")
        i = self.tabbar.currentIndex()
        if i >= 0:
            self.tabbar.setTabText(i, text if len(text) <= 28 else text[:27] + "…")
            self.tabbar.setTabToolTip(i, text)
        if self._cur_tab is not None:
            self._cur_tab.title = text

    def _save_tab(self, st: TabState | None) -> None:
        """Guarda no caderninho da aba o que está na tela agora."""
        if st is None:
            return
        st.history, st.hpos = self.history, self.hpos
        st.res, st.lemma = self._cur_res, self._cur_lemma
        st.aulete_entry, st.aulete_mode = self._aulete_entry, self._aulete_mode
        st.body = self._entry_body
        st.scroll = self.entry.verticalScrollBar().value()
        q = self.quotes
        st.quotes = (q.form, q.lemma or None, list(q.forms), q.query)
        st.quotes_tab = q.tabs.currentIndex()
        st.search_text = self.search.text()

    def _load_tab(self, st: TabState) -> None:
        """Reabre na tela o que o caderninho da aba guardou."""
        self._cur_tab = st
        self.history, self.hpos = st.history, st.hpos
        self._aulete_token += 1  # descarta respostas do Aulete pedidas por outra aba
        self._cur_res, self._cur_lemma = st.res, st.lemma
        self._aulete_entry, self._aulete_mode = st.aulete_entry, st.aulete_mode
        if st.res is not None:
            loading = False
            if st.aulete_entry is None:  # a consulta ao Aulete não tinha terminado nesta aba
                _, loading = self._start_aulete(self._aulete_candidates(st.res, st.lemma))
                self._aulete_mode = st.aulete_mode
            self._rerender_entry(keep_scroll=False, aulete_loading=loading)
        else:
            self.set_entry(st.body)
        # volta à posição de leitura depois que o texto for desenhado
        QTimer.singleShot(0, lambda v=st.scroll, s=st: self._cur_tab is s
                          and self.entry.verticalScrollBar().setValue(v))
        if st.quotes:
            self.quotes.set_queries(*st.quotes)
            self.quotes.tabs.setCurrentIndex(st.quotes_tab)
        else:
            self.quotes.set_queries("", None, [])
        self.search.setText(st.search_text)
        self.setWindowTitle(f"{st.title} — Abonário")
        if st.lemma:
            self._select_in_list(st.lemma)
        else:
            self.list.clearSelection()
        self._nav_buttons()

    def _select_in_list(self, lemma: str) -> None:
        """Rola a lista de verbetes até a palavra e a marca (se ela estiver na lista)."""
        row = self.db.headword_position(lemma)
        if 0 <= row < self.model.rowCount() and self.model.heads[row][0] == lemma.lower():
            idx = self.model.index(row)
            self.list.scrollTo(idx, QAbstractItemView.PositionAtCenter)
            self.list.setCurrentIndex(idx)

    def _tab_changed(self, i: int) -> None:
        if self._tab_loading or not (0 <= i < len(self.tab_states)):
            return
        st = self.tab_states[i]
        if st is self._cur_tab:
            return
        self._save_tab(self._cur_tab)
        self._load_tab(st)

    def _tab_moved(self, frm: int, to: int) -> None:
        self.tab_states.insert(to, self.tab_states.pop(frm))

    def _cycle_tab(self, step: int) -> None:
        n = self.tabbar.count()
        if n > 1:
            self.tabbar.setCurrentIndex((self.tabbar.currentIndex() + step) % n)

    def new_tab(self) -> int:
        """Abre uma aba nova com a página inicial e põe o cursor na busca."""
        self._save_tab(self._cur_tab)
        st = TabState(body=self.welcome())
        self.tab_states.append(st)
        self._tab_loading = True
        i = self.tabbar.addTab("Início")
        self.tabbar.setCurrentIndex(i)
        self._tab_loading = False
        self._load_tab(st)
        self.search.setFocus()
        return i

    def close_tab(self, k: int) -> None:
        """Fecha a aba k; a última não fecha: volta para a página inicial."""
        if not (0 <= k < len(self.tab_states)):
            return
        if len(self.tab_states) == 1:
            st = TabState(body=self.welcome())
            self.tab_states[0] = st
            self.tabbar.setTabText(0, "Início")
            self.tabbar.setTabToolTip(0, "")
            self._load_tab(st)
            return
        closing_current = self.tab_states[k] is self._cur_tab
        self._tab_loading = True
        del self.tab_states[k]
        self.tabbar.removeTab(k)
        self._tab_loading = False
        if closing_current:
            self._load_tab(self.tab_states[self.tabbar.currentIndex()])

    # -- navegação --------------------------------------------------------------------
    def _nav_buttons(self) -> None:
        self.act_back.setEnabled(self.hpos > 0)
        self.act_fwd.setEnabled(self.hpos < len(self.history) - 1)

    def _push(self, kind: str, value: str) -> None:
        if self.hpos >= 0 and self.history[self.hpos] == (kind, value):
            return
        self.history = self.history[: self.hpos + 1] + [(kind, value)]
        self.hpos = len(self.history) - 1
        self._nav_buttons()

    def go_history(self, step: int) -> None:
        i = self.hpos + step
        if 0 <= i < len(self.history):
            self.hpos = i
            kind, value = self.history[i]
            self._open(kind, value, push=False)
            self._nav_buttons()

    def _open(self, kind: str, value: str, push: bool = True) -> None:
        if kind == "w":
            self.navigate(value, push)
        elif kind == "l":
            self.open_lemma(value, push)
        elif kind == "d":
            self.search_defs(value, push)

    def scroll_list(self, text: str) -> None:
        t = text.strip()
        if t and not any(c in t for c in "*?"):
            row = min(self.db.headword_position(t), self.model.rowCount() - 1)
            if row >= 0:
                idx = self.model.index(row)
                self.list.scrollTo(idx, QAbstractItemView.PositionAtTop)
                self.list.setCurrentIndex(idx)

    def list_open(self, idx, new_tab: bool = False) -> None:
        key, lemma = self.model.heads[idx.row()]
        if new_tab:
            self.new_tab()
        self.open_lemma(lemma)

    def do_search(self, new_tab: bool = False) -> None:
        q = self.search.text().strip()
        if not q:
            return
        if new_tab:  # Alt+Enter: pesquisa numa aba nova
            self.new_tab()
            self.search.setText(q)
        if self.mode.currentData() == "defs":
            self.search_defs(q)
        else:
            self.navigate(q)

    def on_link(self, kind: str, value: str) -> None:
        if kind == "w":
            self.search.setText(value)
            self.navigate(value)
        elif kind == "l":
            self.open_lemma(value)
        elif kind == "f":
            self.quotes.show_form(value)
        elif kind == "aulete":
            if value == "refresh":
                self.refresh_aulete()
            else:
                self.set_aulete_mode(value)
        elif kind == "copy":
            self.copy_definition(value)

    def on_link_new_tab(self, kind: str, value: str) -> None:
        """Ctrl+clique ou botão do meio num link: palavras abrem numa aba nova."""
        if kind in ("w", "l"):
            self.new_tab()
        self.on_link(kind, value)

    def set_aulete_mode(self, mode: str) -> None:
        self._aulete_mode = "updated" if mode == "updated" else "original"
        self._rerender_entry(keep_scroll=False)

    def refresh_aulete(self) -> None:
        if self._cur_res is None:
            return
        candidates = self._aulete_candidates(self._cur_res, self._cur_lemma)
        if not candidates:
            return
        self._aulete_token += 1
        if self._aulete_entry and self._aulete_entry.found:
            self.statusBar().showMessage("Atualizando verbete em aulete.com.br…", 4000)
        else:
            self._aulete_entry = None
            self._rerender_entry(keep_scroll=True, aulete_loading=True)
        QThreadPool.globalInstance().start(
            _AuleteTask(self.aulete, candidates, self._aulete_token, self._aulete_signals, force_refresh=True)
        )

    @staticmethod
    def _aulete_candidates(res: LookupResult, lemma: str | None) -> list[str]:
        if lemma:
            cands = [lemma]
            if res.form and res.form != lemma.lower():
                cands.append(res.form)
            return cands
        cands = [res.query.strip()] if res.query.strip() else []
        if res.form and res.form not in cands:
            cands.append(res.form)
        return cands

    def _start_aulete(self, candidates: list[str]) -> tuple[AuleteEntry | None, bool]:
        self._aulete_token += 1
        self._aulete_mode = "original"
        self._aulete_entry = None
        if not candidates:
            return None, False
        cached = self.aulete.get_cached_candidates(candidates)
        if cached is not None:
            self._aulete_entry = cached
            return cached, False
        QThreadPool.globalInstance().start(
            _AuleteTask(self.aulete, candidates, self._aulete_token, self._aulete_signals)
        )
        return None, True

    def _aulete_done(self, token: int, entry: AuleteEntry, is_refresh: bool = False) -> None:
        if token != self._aulete_token:
            return
        if is_refresh and entry.error and self._aulete_entry and self._aulete_entry.found:
            self.statusBar().showMessage("Sem conexão para atualizar; exibindo cópia salva offline.", 5000)
            return
        self._aulete_entry = entry
        self._rerender_entry(keep_scroll=True)
        if self._cur_lemma is None and self._cur_res is not None and entry.found:
            hw = entry.headword or self._cur_res.query
            self._set_title(hw)
            if hw.lower() != self._cur_res.form:
                self.quotes.set_queries(hw.lower(), hw, [hw.lower()], self._cur_res.query)
        if is_refresh and entry.found:
            self.statusBar().showMessage("Verbete atualizado a partir de aulete.com.br.", 4000)

    def _rerender_entry(self, keep_scroll: bool = True, aulete_loading: bool = False) -> None:
        if self._cur_res is None:
            return
        bar = self.entry.verticalScrollBar()
        pos = bar.value() if keep_scroll else 0
        if self._cur_lemma is not None:
            html, _, _ = render.entry_html(
                self.db, self.lookup, self._cur_res, self._cur_lemma,
                aulete=self._aulete_entry, aulete_mode=self._aulete_mode, aulete_loading=aulete_loading,
            )
        else:
            html = render.not_found_html(
                self._cur_res, aulete=self._aulete_entry,
                aulete_mode=self._aulete_mode, aulete_loading=aulete_loading,
            )
        self.set_entry(html)
        bar.setValue(pos)

    def navigate(self, query: str, push: bool = True) -> None:
        res = self.lookup.resolve(query)
        if push:
            self._push("w", query)
        if res.found:
            self.show_entry(res, res.main[0].lemma)
        elif res.wildcard:
            self._aulete_token += 1
            self._aulete_entry = None
            self._cur_res = None
            self._cur_lemma = None
            self.set_entry(render.not_found_html(res))
            self.quotes.set_queries("", None, [])
            self._set_title(query)
        else:
            self._cur_res = res
            self._cur_lemma = None
            entry, loading = self._start_aulete(self._aulete_candidates(res, None))
            self.set_entry(
                render.not_found_html(res, aulete=entry, aulete_mode=self._aulete_mode, aulete_loading=loading)
            )
            if entry and entry.found:
                hw = entry.headword or res.query
                self._set_title(hw)
                if hw.lower() != res.form:
                    self.quotes.set_queries(hw.lower(), hw, [hw.lower()], res.query)
                else:
                    self.quotes.set_queries(res.form, None, [], res.query)
            else:
                self._set_title(query)
                self.quotes.set_queries(res.form, None, [], res.query)

    def open_lemma(self, lemma: str, push: bool = True) -> None:
        if push:
            self._push("l", lemma)
        res = LookupResult(query=lemma, form=lemma.lower(),
                           main=[Reading(lemma, [], self.db.is_headword(lemma))], exact_terms=[lemma.lower()])
        head, others = self.lookup._readings(lemma.lower())
        res.also = [r for r in others if r.lemma != lemma]
        self.show_entry(res, lemma)

    def show_entry(self, res: LookupResult, lemma: str) -> None:
        self._cur_res = res
        self._cur_lemma = lemma
        entry, loading = self._start_aulete(self._aulete_candidates(res, lemma))
        html, forms, freq = render.entry_html(
            self.db, self.lookup, res, lemma,
            aulete=entry, aulete_mode=self._aulete_mode, aulete_loading=loading,
        )
        self.set_entry(html)
        attested = [f for f in forms if freq.get(f)]
        form = res.form
        if res.via == "busca sem acentos":  # coracao -> trechos de "coração"
            form = lemma.lower()
        self.quotes.set_queries(form, lemma, attested, res.query)
        row = self.db.headword_position(lemma)
        if 0 <= row < self.model.rowCount() and self.model.heads[row][0] == lemma.lower():
            idx = self.model.index(row)
            self.list.scrollTo(idx, QAbstractItemView.PositionAtCenter)
            self.list.setCurrentIndex(idx)
        self._set_title(lemma)

    def search_defs(self, query: str, push: bool = True) -> None:
        if push:
            self._push("d", query)
        self._aulete_token += 1
        self._aulete_entry = None
        self._cur_res = None
        self._cur_lemma = None
        keys = self.db.search_definitions(query)
        self.set_entry(render.definitions_html(query, keys))
        self._set_title(f"“{query}” nas definições")

    def about(self) -> None:
        cached = self.aulete.cached_count()
        cache_info = (
            f" Cache offline atual: <b>{render.fmt_n(cached)}</b> verbete(s)"
            + (f" em <code>{render.e(str(self.aulete.cache_path))}</code>." if self.aulete.cache_path else ".")
        )
        QMessageBox.about(
            self, "Fontes e licenças",
            f"<h3>Abonário {__version__}</h3><p>Consulta primária no <b>Dicionário Caldas Aulete</b> "
            "(aulete.com.br, priorizando o Verbete Original) com cache local persistente, e "
            "lematização, abonações e fallback de definições inteiramente offline. Fontes locais:</p><ul>"
            "<li><b>Dicionário Aberto</b> (Novo Diccionário da Língua Portuguesa, Cândido de Figueiredo, 1913; "
            "edição digital de Alberto Simões e colaboradores) — CC BY-SA 2.5 PT.</li>"
            "<li><b>Wikcionário</b> (pt.wiktionary.org), extração kaikki.org — CC BY-SA 4.0.</li>"
            "<li><b>Wiktionary</b> (en.wiktionary.org), flexões e grafias antigas, extração kaikki.org — CC BY-SA 4.0.</li>"
            "<li><b>Lista de lematização do português</b>, Michal Měchura — ODbL.</li>"
            "<li><b>Projeto Gutenberg</b> — livros em domínio público.</li>"
            "<li><b>Wikisource em português</b> — textos em domínio público; transcrições CC BY-SA.</li></ul>"
            "<p>Os verbetes consultados no Caldas Aulete ficam salvos localmente no seu computador "
            f"para acesso offline entre sessões.{cache_info}</p>"
            "<p>O Abonário é software livre, sob a GNU GPL versão 3. Código-fonte: "
            "https://github.com/k-claudio/abonario</p>")
