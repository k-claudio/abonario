"""Texto dos ícones de copiar e regras do toque duplo, portados do programa do Windows.

No Windows (app/ui/main_window.py) o texto copiado sai do documento do Qt (section_text e
copy_definition); aqui sai do HTML do verbete, com as mesmas regras:
- cada fonte com definição (Caldas Aulete, Dicionário Aberto, Wikcionário) tem o seu texto, do título
  h2 até o próximo h1/h2;
- itens de lista levam o número (ou "•"); blocos recuados (exemplos), 3 espaços;
- ficam fora as tabelas, as linhas com links "aulete:" (controles do Aulete) e a linha
  "Verbetes locais próximos";
- o texto copiado é a palavra (h1) e as definições, sem o nome da fonte, com uma linha em branco
  entre fontes diferentes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

from app.ui import themes

FONTES = ("Caldas Aulete", "Dicionário Aberto", "Wikcionário")  # títulos h2 das fontes de definição
SUGESTOES = "Verbetes locais próximos"  # linha que not_found_html põe depois do Aulete
SECOES_SEM_PALAVRAS = ("Conjugação", "Formas encontradas")  # seções sem toque duplo

# artigos, preposições e as contrações delas: o toque duplo não abre (igual ao Windows)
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

_BLOCOS = {
    "p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "dd", "dt", "dl", "ul", "ol",
    "table", "tr", "td", "th", "tbody", "thead", "tfoot", "caption", "pre", "center", "section",
    "article", "header", "footer", "hr", "address", "figure", "figcaption", "form", "nav", "aside", "main",
}
_VAZIOS = {"br", "img", "hr", "meta", "link", "input", "wbr", "col", "area", "base", "embed", "param",
           "source", "track"}
_ESCONDIDOS = {"script", "style", "head", "title"}
_ESPACOS = re.compile(r"[ \t\n\r\f]+")
_RECUO_ESTILO = re.compile(r"(?:margin-left|padding-left)\s*:\s*([0-9.]+)", re.I)
# classes que o CSS dos temas recua à esquerda (no Windows, viram recuo do bloco no Qt)
_CLASSES_RECUADAS = frozenset(re.findall(r"\.([\w-]+)\s*\{[^}]*margin-left", themes.css(themes.THEMES["claro"])))


@dataclass
class Bloco:
    texto: str
    nivel: int = 0            # 1 para h1, 2 para h2...
    item: str | None = None   # marcador do item de lista ("1.", "a.", "" para lista sem número)
    recuo: bool = False
    tabela: bool = False
    aulete: bool = False      # tem link "aulete:" (controles do Aulete)


def _marcador(tipo: str, n: int) -> str:
    if tipo == "ul":
        return ""
    if tipo in ("a", "A"):
        letras = ""
        while n > 0:
            n, r = divmod(n - 1, 26)
            letras = chr(ord("a") + r) + letras
        return (letras if tipo == "a" else letras.upper()) + "."
    if tipo in ("i", "I"):
        romano = _romano(n)
        return (romano.lower() if tipo == "i" else romano) + "."
    return f"{n}."


def _romano(n: int) -> str:
    out = ""
    for valor, letra in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                         (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= valor:
            out += letra
            n -= valor
    return out


class _Leitor(HTMLParser):
    """Separa o HTML em blocos, mais ou menos como o Qt faz ao montar o documento."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocos: list[Bloco] = []
        self.pilha: list[dict] = []   # elementos abertos
        self.listas: list[dict] = []  # listas abertas: tipo e contador
        self.texto: list[str] = []
        self.aulete = False
        self.escondido = 0
        self.item_pendente: str | None = None  # marcador do <li> que ainda não ganhou texto

    # -- estado do bloco atual --------------------------------------------------------
    def _dentro(self, tag: str) -> bool:
        return any(e["tag"] == tag for e in self.pilha)

    def _nivel(self) -> int:
        for e in reversed(self.pilha):
            if e["tag"] in ("h1", "h2", "h3", "h4", "h5", "h6"):
                return int(e["tag"][1])
        return 0

    def _recuo(self) -> bool:
        return any(e["recuo"] for e in self.pilha)

    def _fechar_bloco(self) -> None:
        bruto = "".join(self.texto)
        linhas = [ln.strip(" ") for ln in bruto.split("\n")]
        texto = "\n".join(linhas).strip()
        if texto:
            self.blocos.append(Bloco(texto, self._nivel(), self.item_pendente, self._recuo(),
                                     self._dentro("table"), self.aulete))
            self.item_pendente = None
        self.texto = []
        self.aulete = False

    # -- HTMLParser ---------------------------------------------------------------------
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in _ESCONDIDOS:
            self.escondido += 1
            return
        if tag == "br":
            self.texto.append("\n")
            return
        if tag == "a" and (a.get("href") or "").startswith("aulete:"):
            self.aulete = True
        if tag in _BLOCOS:
            self._fechar_bloco()
        if tag in _VAZIOS:
            return
        classes = set((a.get("class") or "").split())
        m = _RECUO_ESTILO.search(a.get("style") or "")
        recuo = (tag in ("blockquote", "dd") or bool(classes & _CLASSES_RECUADAS)
                 or (m is not None and float(m.group(1)) > 0))
        self.pilha.append({"tag": tag, "recuo": recuo and tag not in ("ul", "ol", "li")})
        if tag in ("ul", "ol"):
            tipo = "ul" if tag == "ul" else (a.get("type") or "1")
            try:
                inicio = int(a.get("start") or 1)
            except ValueError:
                inicio = 1
            self.listas.append({"tipo": tipo, "n": inicio - 1})
        elif tag == "li":
            lista = self.listas[-1] if self.listas else {"tipo": "ul", "n": 0}
            lista["n"] += 1
            self.item_pendente = _marcador(lista["tipo"], lista["n"])

    def handle_endtag(self, tag):
        if tag in _ESCONDIDOS:
            self.escondido = max(0, self.escondido - 1)
            return
        if tag in _VAZIOS:
            return
        if tag in _BLOCOS:
            self._fechar_bloco()
        for i in range(len(self.pilha) - 1, -1, -1):  # fecha até o elemento (HTML mal fechado)
            if self.pilha[i]["tag"] == tag:
                del self.pilha[i:]
                break
        if tag in ("ul", "ol") and self.listas:
            self.listas.pop()
        if tag == "li":
            self.item_pendente = None

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self.escondido:
            return
        texto = _ESPACOS.sub(" ", data)
        if self.texto and self.texto[-1].endswith((" ", "\n")) and texto.startswith(" "):
            texto = texto[1:]
        if texto:
            self.texto.append(texto)

    def close(self):
        super().close()
        self._fechar_bloco()


def blocos(html: str) -> list[Bloco]:
    leitor = _Leitor()
    leitor.feed(html or "")
    leitor.close()
    return leitor.blocos


def _texto_da_secao(bs: list[Bloco]) -> str:
    """Mesmas regras de section_text (main_window.py)."""
    linhas = []
    for b in bs:
        if b.tabela or b.aulete:
            continue
        texto = b.texto.strip()
        if not texto or texto.startswith(SUGESTOES):
            continue
        if b.item is not None:
            texto = f"{b.item or '•'} {texto}"
        elif b.recuo:
            texto = "   " + texto.replace("\n", "\n   ")
        linhas.append(texto)
    return "\n".join(linhas)


def copias(html: str, aulete_ok: bool) -> dict:
    """O que os ícones de copiar do verbete copiam.

    {"palavra": texto do h1, "secoes": [{"h2": nº do título h2 na página (0, 1...), "titulo": nome da
    fonte, "texto": definição}]}. O Aulete só entra com definição (aulete_ok), como no Windows."""
    bs = blocos(html)
    palavra = next((b.texto for b in bs if b.nivel == 1), "")
    secoes = []
    n_h2 = -1
    for i, b in enumerate(bs):
        if b.nivel != 2:
            continue
        n_h2 += 1
        titulo = b.texto
        if not titulo.startswith(FONTES) or (titulo.startswith("Caldas Aulete") and not aulete_ok):
            continue
        fim = next((j for j in range(i + 1, len(bs)) if bs[j].nivel in (1, 2)), len(bs))
        texto = _texto_da_secao(bs[i + 1:fim])
        if texto:
            secoes.append({"h2": n_h2, "titulo": titulo.split(" (")[0], "texto": texto})
    return {"palavra": palavra, "secoes": secoes}


def texto_copiado(c: dict, qual: str = "todas") -> str:
    """Texto que vai para a área de transferência: a palavra e a definição de uma fonte
    (índice em c["secoes"]) ou de todas, como copy_definition do Windows."""
    secoes = c["secoes"] if qual == "todas" else [c["secoes"][int(qual)]]
    texto = "\n\n".join(s["texto"] for s in secoes)
    return f"{c['palavra']}\n{texto}" if c["palavra"] else texto
