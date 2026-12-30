"""Testes do servidor do celular: rotas e regras, com o banco real e um Aulete falso (sem internet)."""
import json
import re
import urllib.error
import urllib.request
from dataclasses import replace
from urllib.parse import urlencode

import pytest

from app.core.aulete import AuleteEntry
from app.core.lookup import LookupResult
from app.core.textnorm import fold
from app.ui import render, themes
from abonario_movel import paginas
from abonario_movel.servidor import PAGINA, Abonario, Preferencias, aulete_candidates, iniciar

CABER = AuleteEntry(query="caber", headword="caber", url="https://aulete.com.br/caber",
                    original_html="<p>Ter espaço suficiente para entrar.</p>",
                    updated_html="<p>Poder ser contido em algo.</p>")


class AuleteFalso:
    """Imita o AuleteClient: 'salvos' é o cache; 'site' responde às consultas; offline simula falta de rede."""

    def __init__(self, salvos: dict, site: dict) -> None:
        self.salvos, self.site, self.offline, self.pedidos = salvos, site, False, []

    def get_cached_candidates(self, cands):
        for c in cands:
            if c in self.salvos:
                return replace(self.salvos[c], from_cache=True)
        return None

    def lookup_candidates(self, cands, force_refresh=False):
        self.pedidos.append((tuple(cands), force_refresh))
        if force_refresh and self.offline:
            return AuleteEntry(query=cands[0], error="sem conexão")
        for c in cands:
            if c in self.site:
                return self.site[c]
        return AuleteEntry(query=cands[0])

    def cached_count(self):
        return len(self.salvos)


@pytest.fixture(scope="module")
def servico(banco, tmp_path_factory):
    pasta = tmp_path_factory.mktemp("servidor")
    aul = AuleteFalso({"caber": CABER}, {"caber": CABER})
    ab = Abonario(banco, None, registro=pasta / "registro.txt", edicao="Abonário Leve",
                  prefs=Preferencias(pasta / "prefs.json"), aulete=aul)
    srv, url = iniciar(ab)
    yield ab, url, aul
    srv.shutdown()
    srv.server_close()


_abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # sem proxy para o 127.0.0.1


def pegar(url: str, caminho: str, **p):
    alvo = url.rstrip("/") + caminho + ("?" + urlencode(p) if p else "")
    try:
        with _abrir(alvo, timeout=120) as r:
            return r.status, r.headers.get_content_type(), r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get_content_type(), e.read().decode("utf-8")


def pegar_json(url: str, caminho: str, **p):
    status, tipo, corpo = pegar(url, caminho, **p)
    assert tipo == "application/json", corpo[:300]
    return status, json.loads(corpo)


def estado(pagina: str) -> dict:
    m = re.search(r'<script id="estado" type="application/json">(.*?)</script>', pagina, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


def ids(html: str) -> list[int]:
    return [int(i) for i in re.findall(r'href="ctx:(\d+)"', html)]


def params(abon: dict, aba: str, **extra) -> dict:
    """Os mesmos parâmetros que Abon.params manda (paginas.JS)."""
    p = {"aba": aba, "proper": 1 if abon["proper"] else ""}
    if aba == "forma":
        p["forma"] = abon["forma"]
    else:
        p["lema"], p["formas"] = abon["lema"], " ".join(abon["formas"])
    p.update(extra)
    return {k: v for k, v in p.items() if v not in ("", None)}


# -- regras isoladas ------------------------------------------------------------------------

def test_candidatos_do_aulete():
    assert aulete_candidates(LookupResult(query="coubesse", form="coubesse"), "caber") == ["caber", "coubesse"]
    assert aulete_candidates(LookupResult(query="caber", form="caber"), "caber") == ["caber"]
    assert aulete_candidates(LookupResult(query=" Xyz ", form="xyz"), None) == ["Xyz", "xyz"]
    assert aulete_candidates(LookupResult(query="", form=""), None) == []


def test_preferencias(tmp_path):
    arq = tmp_path / "prefs.json"
    p = Preferencias(arq)
    assert (p.tema, p.zoom) == ("claro", 0)
    p.definir("sepia", 99)
    assert (p.tema, p.zoom) == ("sepia", paginas.ZOOM_MAX)
    assert json.loads(arq.read_text(encoding="utf-8")) == {"tema": "sepia", "zoom": paginas.ZOOM_MAX}
    p.definir("roxo", "abc")  # valores inválidos não mudam nada
    assert (p.tema, p.zoom) == ("sepia", paginas.ZOOM_MAX)
    p.definir(None, -99)
    assert vars(Preferencias(arq))["zoom"] == paginas.ZOOM_MIN
    arq.write_text("{quebrado", encoding="utf-8")
    assert (Preferencias(arq).tema, Preferencias(arq).zoom) == ("claro", 0)
    sem_arquivo = Preferencias(None)
    sem_arquivo.definir("escuro", 2)
    assert (sem_arquivo.tema, sem_arquivo.zoom) == ("escuro", 2)


def test_preferencias_gravacoes_simultaneas(tmp_path):
    """Toques rápidos em A+/A− chegam ao servidor ao mesmo tempo: nenhuma gravação pode falhar."""
    import threading

    arq = tmp_path / "prefs.json"
    p, erros = Preferencias(arq), []

    def grava(i):
        try:
            for _ in range(30):
                p.definir("escuro" if i % 2 else "sepia", i % 5)
        except Exception as exc:  # noqa: BLE001
            erros.append(exc)

    linhas = [threading.Thread(target=grava, args=(i,)) for i in range(8)]
    for t in linhas:
        t.start()
    for t in linhas:
        t.join()
    assert erros == []
    d = json.loads(arq.read_text(encoding="utf-8"))
    assert d["tema"] in ("escuro", "sepia") and 0 <= d["zoom"] <= 4


# -- páginas ------------------------------------------------------------------------------------

def test_paginas_fixas(servico):
    ab, url, _ = servico
    for caminho in ("/", "/sobre", "/registro"):
        status, tipo, corpo = pegar(url, caminho)
        assert status == 200 and tipo == "text/html" and "<h1>" in corpo, caminho
    _, _, inicio = pegar(url, "/")
    assert "Versão leve" in inicio
    assert render.fmt_n(ab.stats["trechos"]) in inicio
    soma = ab.db.conn.execute("SELECT coalesce(sum(nsent), 0) FROM works").fetchone()[0]
    assert ab.stats["trechos"] == soma > 0


def test_verbete_com_aulete_salvo(servico):
    _, url, _ = servico
    status, _, corpo = pegar(url, "/", q="caber")
    e = estado(corpo)
    assert status == 200 and e["aulete"] == ""  # veio do cache: nada pendente
    assert "Ter espaço suficiente para entrar." in corpo
    titulos = [s["titulo"] for s in e["copias"]["secoes"]]
    assert titulos and titulos[0].startswith("Caldas Aulete")
    assert e["copias"]["palavra"].startswith("caber")
    assert "Ter espaço suficiente para entrar." in e["copias"]["secoes"][0]["texto"]
    assert e["abon"]["lema"] == "caber" and e["abon"]["aba"] == "todas"
    assert 'id="abon"' in corpo


def test_verbete_sem_aulete_salvo_fica_pendente(servico):
    _, url, aul = servico
    _, _, corpo = pegar(url, "/", q="casa")
    e = estado(corpo)
    assert e["aulete"] == "pendente" and e["abon"]["lema"] == "casa"
    status, r = pegar_json(url, "/aulete", q="casa")
    assert status == 200 and set(r) == {"html", "titulo", "abon", "aviso", "copias"}
    assert aul.pedidos[-1] == (("casa",), False)
    assert r["abon"] == e["abon"] and "<h1>" in r["html"]


def test_aulete_original_e_atualizado(servico):
    _, url, _ = servico
    _, e = pegar_json(url, "/aulete", q="coubesse", modo="updated")
    assert "Poder ser contido em algo." in e["html"]
    _, e = pegar_json(url, "/aulete", q="coubesse", modo="original")
    assert "Ter espaço suficiente para entrar." in e["html"]
    assert e["abon"]["forma"] == "coubesse" and e["abon"]["aba"] == "forma"


def test_atualizar_aulete_com_e_sem_conexao(servico):
    _, url, aul = servico
    aul.offline = True
    try:
        _, r = pegar_json(url, "/aulete", q="caber", forcar=1)
    finally:
        aul.offline = False
    assert r["aviso"] == "Sem conexão para atualizar; exibindo cópia salva offline."
    assert "Ter espaço suficiente para entrar." in r["html"]
    _, r = pegar_json(url, "/aulete", q="caber", forcar=1)
    assert r["aviso"] == "Verbete atualizado a partir de aulete.com.br."
    assert aul.pedidos[-1] == (("caber",), True)


def test_nome_proprio_e_coringa(servico):
    _, url, _ = servico
    e = estado(pegar(url, "/", l="Lisboa")[2])
    assert e["abon"]["proper"] is True and e["abon"]["lema"] == "Lisboa"
    status, _, corpo = pegar(url, "/", q="*ção")
    assert status == 200 and estado(corpo)["abon"] is None and 'id="abon"' not in corpo


def test_definicoes_e_sugestoes(servico):
    _, url, _ = servico
    status, _, corpo = pegar(url, "/", d="saudade")
    assert status == 200 and "saudade" in corpo
    _, r = pegar_json(url, "/sugestoes", q="cab")
    assert 1 <= len(r["itens"]) <= 12
    assert all(fold(chave).startswith("cab") for chave, _ in r["itens"])
    assert pegar_json(url, "/sugestoes", q="ca*")[1]["itens"] == []
    assert pegar_json(url, "/sugestoes", q="  ")[1]["itens"] == []


def test_busca_com_html_nao_vira_codigo(servico):
    _, url, _ = servico
    q = '<script>alert(1)</script>"'
    _, _, corpo = pegar(url, "/", q=q)
    assert "<script>alert(1)</script>" not in corpo
    assert estado(corpo)["q"] == q


# -- abonações ----------------------------------------------------------------------------------

def test_abonacoes_abas_e_contagem(servico):
    ab, url, _ = servico
    a = estado(pegar(url, "/", q="coubesse")[2])["abon"]
    assert a["forma"] == "coubesse" and a["lema"] == "caber" and "coubesse" in a["formas"]
    _, f = pegar_json(url, "/trechos", **params(a, "forma"))
    _, t = pegar_json(url, "/trechos", **params(a, "todas"))
    _, nf = pegar_json(url, "/contagem", **params(a, "forma"))
    _, nt = pegar_json(url, "/contagem", **params(a, "todas"))
    assert 0 < f["quantos"] <= PAGINA and len(ids(f["html"])) == f["quantos"]
    assert f["mais"] == (f["quantos"] == PAGINA)
    assert nf["n"] >= f["quantos"] and nt["n"] >= nf["n"]
    assert nf["n"] == ab.db.count_sentences(["coubesse"])
    assert t["quantos"] > 0


def test_carregar_mais_nao_repete(servico):
    _, url, _ = servico
    a = estado(pegar(url, "/", q="casa")[2])["abon"]
    _, p1 = pegar_json(url, "/trechos", **params(a, "forma"))
    _, p2 = pegar_json(url, "/trechos", **params(a, "forma", depois=p1["depois"]))
    assert p1["quantos"] == p2["quantos"] == PAGINA
    assert not set(ids(p1["html"])) & set(ids(p2["html"]))
    assert p2["depois"] > p1["depois"]


def test_expressao(servico):
    ab, url, _ = servico
    a = {"forma": "de repente", "lema": "", "formas": [], "proper": False}
    _, r = pegar_json(url, "/trechos", **params(a, "forma"))
    assert r["quantos"] > 0
    for i in ids(r["html"]):
        assert render.contains_phrase(ab._sentenca(i).text, ["de", "repente"], ab.db.terms_for)
    a["forma"] = "xyzwq abcdeq"
    _, r = pegar_json(url, "/trechos", **params(a, "forma"))
    assert r["quantos"] == 0 and r["vazio"] == "A expressão não aparece, nessa sequência, nos textos."


def test_filtros(servico):
    ab, url, _ = servico
    a = estado(pegar(url, "/", q="casa")[2])["abon"]
    for pais in ("BR", "PT"):
        _, r = pegar_json(url, "/trechos", **params(a, "forma", pais=pais))
        assert r["quantos"] > 0
        assert all(ab._sentenca(i).work.country == pais for i in ids(r["html"]))
    _, xx = pegar_json(url, "/trechos", **params(a, "forma", pais="XX"))
    _, todos = pegar_json(url, "/trechos", **params(a, "forma"))
    assert ids(xx["html"]) == ids(todos["html"])  # país desconhecido = sem filtro
    _, r = pegar_json(url, "/trechos", **params(a, "forma", autor="Machado"))
    assert r["quantos"] > 0
    assert all("machado" in ab._sentenca(i).work.author.lower() for i in ids(r["html"]))
    c = estado(pegar(url, "/", q="casar")[2])["abon"]
    _, com = pegar_json(url, "/contagem", **params(c, "todas", amb=1))
    _, sem = pegar_json(url, "/contagem", **params(c, "todas"))
    assert com["n"] <= sem["n"]


def test_contexto_e_copiar_trecho(servico):
    ab, url, _ = servico
    a = estado(pegar(url, "/", q="caber")[2])["abon"]
    _, r = pegar_json(url, "/trechos", **params(a, "todas"))
    i = ids(r["html"])[0]
    _, c = pegar_json(url, "/contexto", **params(a, "todas", id=i))
    assert "<b>" in c["html"] and 'class="qcit"' in c["html"]
    status, tipo, texto = pegar(url, "/trecho", id=i)
    s = ab._sentenca(i)
    assert status == 200 and tipo == "text/plain" and texto == f"{s.text}\n— {s.work.citation()}"
    assert "não encontrado" in pegar_json(url, "/contexto", id=0)[1]["html"]


# -- preferências, erros e rotas desconhecidas ----------------------------------------------------

def test_preferencias_pela_tela(servico):
    ab, url, _ = servico
    try:
        _, r = pegar_json(url, "/pref", tema="escuro", zoom=2)
        assert (r["tema"], r["zoom"]) == ("escuro", 2)
        assert themes.THEMES["escuro"]["css"]["text"] in r["css"]
        assert json.loads(ab.prefs.caminho.read_text(encoding="utf-8")) == {"tema": "escuro", "zoom": 2}
        _, _, corpo = pegar(url, "/")
        assert f'style="font-size:{paginas.tamanho_letra(2)}px"' in corpo
        assert '"tema": "escuro"' in corpo
    finally:
        pegar_json(url, "/pref", tema="claro", zoom=0)


def test_erros_vao_para_a_tela_e_o_registro(servico, monkeypatch):
    ab, url, _ = servico

    def falha(*a, **k):
        raise RuntimeError("falha de teste")

    monkeypatch.setattr(ab, "trechos", falha)
    monkeypatch.setattr(ab, "pagina_sobre", falha)
    status, r = pegar_json(url, "/trechos", aba="forma", forma="casa")
    assert status == 500 and "Registro" in r["erro"] and "falha de teste" in r["detalhe"]
    status, tipo, corpo = pegar(url, "/sobre")
    assert status == 500 and tipo == "text/html" and "falha de teste" in corpo
    assert "falha de teste" in ab.registro.read_text(encoding="utf-8")
    assert "falha de teste" in pegar(url, "/registro")[2]


def test_rota_desconhecida(servico):
    _, url, _ = servico
    assert pegar(url, "/nada")[0] == 404
