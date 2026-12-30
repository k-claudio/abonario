"""Servidor local do Abonário para celular.

Monta as páginas com o motor do programa do Windows (app/core) e o render.py, sem alterá-los.
No celular roda só dentro do aparelho (127.0.0.1), e a WebView do app mostra as páginas.
No PC serve para testar as páginas no navegador:

    python -m abonario_movel.servidor --db CAMINHO\\abonario.db [--aulete-cache CAMINHO] [--porta 8765]

O servidor não guarda estado entre pedidos: cada página e cada pedido das telas (trechos, contagem,
contexto, Aulete) traz o que precisa no endereço.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import platform
import sys
import threading
import time
import traceback
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app import __version__
from app.core.aulete import AuleteClient, AuleteEntry
from app.core.db import Database, Sentence, find_db
from app.core.lookup import Lookup, LookupResult, Reading
from app.core.textnorm import WORD_RE, fold, normalize_token
from app.ui import render, themes

from . import paginas
from .copiar import copias

PAGINA = 20      # trechos por vez ("carregar mais")
SUGESTOES = 12   # verbetes sugeridos ao digitar


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def aulete_candidates(res: LookupResult, lemma: str | None) -> list[str]:
    """Mesma regra de MainWindow._aulete_candidates: o lema e, se diferente, a forma pesquisada."""
    if lemma:
        cands = [lemma]
        if res.form and res.form != lemma.lower():
            cands.append(res.form)
        return cands
    cands = [res.query.strip()] if res.query.strip() else []
    if res.form and res.form not in cands:
        cands.append(res.form)
    return cands


def lemma_result(ab: "Abonario", lemma: str) -> LookupResult:
    """Mesma montagem de MainWindow.open_lemma."""
    res = LookupResult(query=lemma, form=lemma.lower(),
                       main=[Reading(lemma, [], ab.db.is_headword(lemma))], exact_terms=[lemma.lower()])
    _, others = ab.lookup._readings(lemma.lower())
    res.also = [r for r in others if r.lemma != lemma]
    return res


class Preferencias:
    """Tema e tamanho da letra, guardados num arquivo JSON (sem arquivo: só na memória)."""

    def __init__(self, caminho: Path | None = None) -> None:
        self.caminho = Path(caminho) if caminho else None
        self.tema, self.zoom = "claro", 0
        self._trava = threading.Lock()  # toques rápidos em A+/A− chegam ao mesmo tempo: grava um por vez
        if self.caminho and self.caminho.exists():
            try:
                d = json.loads(self.caminho.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                d = {}
            self.definir(d.get("tema"), d.get("zoom"), salvar=False)

    def definir(self, tema: str | None = None, zoom=None, salvar: bool = True) -> None:
        with self._trava:
            if tema in themes.THEMES:
                self.tema = tema
            if zoom is not None:
                try:
                    self.zoom = max(paginas.ZOOM_MIN, min(paginas.ZOOM_MAX, int(zoom)))
                except (TypeError, ValueError):
                    pass
            if salvar and self.caminho:
                tmp = self.caminho.with_name(self.caminho.name + ".tmp")
                tmp.write_text(json.dumps({"tema": self.tema, "zoom": self.zoom}), encoding="utf-8")
                tmp.replace(self.caminho)


@dataclass
class Consulta:
    q: str
    l: str
    res: LookupResult
    lema: str | None
    coringa: bool
    cands: list[str]


class Abonario:
    """O dicionário no aparelho: banco, busca, Aulete, preferências e o registro de erros."""

    def __init__(self, db_path: Path, aulete_cache: Path | None = None, registro: Path | None = None,
                 info: dict | None = None, edicao: str = "Abonário", prefs: Preferencias | None = None,
                 aulete=None) -> None:
        t0 = time.monotonic()
        db_path = Path(db_path)
        self.db = Database(db_path)
        self.lookup = Lookup(self.db)
        self.aulete = aulete if aulete is not None else AuleteClient(cache_path=aulete_cache)
        self.registro = Path(registro) if registro else None
        self.edicao = edicao
        self.leve = "leve" in edicao.lower()
        self.prefs = prefs if prefs is not None else Preferencias()
        self._trava = threading.Lock()
        self.stats = dict(self.db.stats)
        # o Windows conta os trechos pelo maior id; na versão leve os ids têm buracos, então soma as obras
        self.stats["trechos"] = self.db.conn.execute("SELECT coalesce(sum(nsent), 0) FROM works").fetchone()[0]
        self.info = dict(info or {})
        self.info["edição"] = f"{edicao} {__version__}"
        self.info["banco"] = f"{db_path} ({db_path.stat().st_size / 2**20:.0f} MB)"
        self.info["abrir o banco"] = f"{time.monotonic() - t0:.1f} s"
        self.info["trechos"] = render.fmt_n(self.stats["trechos"])
        self.info["cache do Aulete"] = f"{aulete_cache} ({render.fmt_n(self.aulete.cached_count())} verbetes)"
        self.info["certificados (SSL_CERT_FILE)"] = os.environ.get("SSL_CERT_FILE", "(padrão)")
        self.info["Python"] = f"{platform.python_version()} ({sys.platform})"

    def anotar_erro(self, texto: str) -> None:
        if self.registro is None:
            return
        with self._trava:
            try:
                with open(self.registro, "a", encoding="utf-8") as f:
                    f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{texto}\n")
            except OSError:
                pass

    # -- páginas ----------------------------------------------------------------------------
    def _pagina(self, titulo: str, corpo: str, q: str = "", estado: dict | None = None,
                abonacoes: bool = False) -> str:
        return paginas.pagina(titulo, corpo, q=q, tema=self.prefs.tema, zoom=self.prefs.zoom,
                              estado=estado, abonacoes=abonacoes, edicao=self.edicao)

    def pagina_inicio(self) -> str:
        corpo = paginas.inicio(self.edicao, self.stats, self.aulete.cached_count(), self.leve)
        return self._pagina(self.edicao, corpo)

    def pagina_sobre(self) -> str:
        corpo = paginas.sobre(self.edicao, __version__, self.aulete.cached_count(), self.leve)
        return self._pagina("Fontes e licenças", corpo)

    def pagina_registro(self) -> str:
        texto = ""
        if self.registro is not None and self.registro.exists():
            texto = self.registro.read_text(encoding="utf-8", errors="replace")[-20000:]
        return self._pagina("Registro", paginas.registro(texto, self.info))

    def pagina_erro(self, tb: str) -> str:
        corpo = ("<h1>Erro</h1><p>Algo deu errado nesta página. O texto abaixo também ficou no "
                 f"<a href='/registro'>registro</a>.</p><pre>{html.escape(tb)}</pre>")
        try:
            return self._pagina("Erro", corpo)
        except Exception:  # noqa: BLE001  nem a página de erro deu: HTML mínimo
            return f"<!DOCTYPE html><meta charset='utf-8'>{corpo}"

    def pagina_definicoes(self, d: str) -> str:
        corpo = render.definitions_html(d, self.db.search_definitions(d))
        return self._pagina(f"“{d}” nas definições", corpo, q=d)

    # -- verbete ------------------------------------------------------------------------------
    def consulta(self, q: str = "", l: str = "") -> Consulta:
        if l:
            res = lemma_result(self, l)
            return Consulta(q, l, res, l, False, aulete_candidates(res, l))
        res = self.lookup.resolve(q)
        if res.wildcard:
            return Consulta(q, l, res, None, True, [])
        lema = res.main[0].lemma if res.found else None
        return Consulta(q, l, res, lema, False, aulete_candidates(res, lema))

    @staticmethod
    def _abon(forma: str, lema: str, formas: list[str], query: str) -> dict:
        """Abonações do verbete, como QuotesPanel.set_queries: forma, lema, formas atestadas, aba."""
        multi = len(WORD_RE.findall(lema)) > 1  # expressão: não há "outras formas"
        return {
            "forma": forma, "lema": lema, "formas": [] if multi else formas,
            "proper": bool(lema[:1].isupper() or query[:1].isupper()),
            "aba": "forma" if (not lema or multi or forma != lema.lower()) else "todas",
            "multi": multi, "multi_forma": len(WORD_RE.findall(forma)) > 1,
        }

    def montar(self, c: Consulta, entry: AuleteEntry | None, modo: str,
               carregando: bool) -> tuple[str, str, dict | None]:
        """(título, HTML do verbete, abonações), como navigate/open_lemma/show_entry do Windows."""
        res = c.res
        if c.coringa:
            return c.q, render.not_found_html(res), None
        if c.lema:
            corpo, forms, freq = render.entry_html(self.db, self.lookup, res, c.lema, aulete=entry,
                                                   aulete_mode=modo, aulete_loading=carregando)
            forma = c.lema.lower() if res.via == "busca sem acentos" else res.form
            return c.lema, corpo, self._abon(forma, c.lema, [f for f in forms if freq.get(f)], res.query)
        corpo = render.not_found_html(res, aulete=entry, aulete_mode=modo, aulete_loading=carregando)
        if entry is not None and entry.found:
            hw = entry.headword or res.query
            if hw.lower() != res.form:
                return hw, corpo, self._abon(hw.lower(), hw, [hw.lower()], res.query)
            return hw, corpo, self._abon(res.form, "", [], res.query)
        return c.q or c.l, corpo, self._abon(res.form, "", [], res.query)

    def pagina_verbete(self, q: str = "", l: str = "", modo: str = "original") -> str:
        """Verbete com o Aulete salvo; se não estiver salvo, a página pede o Aulete depois (/aulete)."""
        c = self.consulta(q, l)
        entry = self.aulete.get_cached_candidates(c.cands) if c.cands else None
        carregando = bool(c.cands) and entry is None
        titulo, corpo, abon = self.montar(c, entry, modo, carregando)
        estado = {"q": q, "l": l, "modo": modo, "aulete": "pendente" if carregando else "",
                  "copias": copias(corpo, bool(entry and entry.found)), "abon": abon,
                  "palavras": not c.coringa}
        return self._pagina(titulo, corpo, q=q or l, estado=estado, abonacoes=not c.coringa)

    def aulete_json(self, q: str = "", l: str = "", modo: str = "original", forcar: bool = False) -> dict:
        """Verbete remontado com a consulta ao Aulete (e "atualizar", com forcar)."""
        c = self.consulta(q, l)
        entry, aviso = None, ""
        t0 = time.monotonic()
        if c.cands:
            if forcar:
                antes = self.aulete.get_cached_candidates(c.cands)
                entry = self.aulete.lookup_candidates(c.cands, force_refresh=True)
                if entry.error and antes is not None and antes.found:
                    entry, aviso = antes, "Sem conexão para atualizar; exibindo cópia salva offline."
                elif entry.found:
                    aviso = "Verbete atualizado a partir de aulete.com.br."
            else:
                entry = self.aulete.lookup_candidates(c.cands)
        self.info["Aulete na última consulta"] = self._origem(entry, time.monotonic() - t0)
        titulo, corpo, abon = self.montar(c, entry, modo, False)
        return {"html": corpo, "titulo": titulo, "abon": abon, "aviso": aviso,
                "copias": copias(corpo, bool(entry and entry.found))}

    @staticmethod
    def _origem(entry: AuleteEntry | None, dt: float) -> str:
        if entry is None:
            return "sem consulta"
        if entry.error:
            return f"erro: {entry.error} ({dt:.1f} s)"
        lugar = "do cache" if entry.from_cache else "do site"
        return f"{'achou' if entry.found else 'não achou'} {lugar} ({dt:.1f} s)"

    # -- sugestões ao digitar -------------------------------------------------------------------
    def sugestoes(self, prefixo: str) -> list[list[str]]:
        """[chave, lema] dos verbetes que começam assim (sem acentos), na ordem da lista do Windows."""
        t = prefixo.strip()
        if not t or any(ch in t for ch in "*?"):
            return []
        f = fold(t)
        rows = self.db.conn.execute(
            "SELECT key, lemma FROM headwords WHERE fold >= ? AND fold < ? ORDER BY fold, key LIMIT ?",
            (f, f + "\uffff", SUGESTOES)).fetchall()
        return [list(r) for r in rows]

    # -- abonações ------------------------------------------------------------------------------
    def _termos(self, p: dict) -> tuple[list[str], list[str] | None]:
        """(termos, palavras da expressão ou None), como QuotesPanel._set_exact e reload."""
        if p.get("aba") == "todas":
            lema = p.get("lema", "")
            formas = p.get("formas", "").split()
            if p.get("amb") == "1" and formas:
                amb = self.db.lemma_count(formas)
                formas = [f for f in formas if amb.get(f, 0) <= 1 or f == lema.lower()]
            return [t for t in dict.fromkeys(formas) if t], None
        forma = p.get("forma", "")
        palavras = [normalize_token(w) for w in WORD_RE.findall(forma)] if forma else []
        return palavras, (palavras if len(palavras) > 1 else None)

    @staticmethod
    def _vazio(p: dict, frase: list[str] | None) -> str:
        if frase:
            return "A expressão não aparece, nessa sequência, nos textos."
        if p.get("aba") == "todas":
            return "Sem trechos para as formas deste lema."
        return "Nenhum trecho encontrado nos textos."

    def trechos(self, p: dict) -> dict:
        """Próxima página de trechos (QuotesList.load_more)."""
        termos, frase = self._termos(p)
        vazio = self._vazio(p, frase)
        if not termos:
            return {"html": "", "quantos": 0, "depois": 0, "mais": False, "vazio": vazio}
        termset, tf = set(termos), self.db.terms_for
        if frase:  # expressão: todas as palavras, depois confere a sequência exata
            op, aceita = "AND", (lambda t: render.contains_phrase(t, frase, tf))
        elif p.get("proper") != "1":  # pula trechos em que a palavra só aparece como nome próprio
            op, aceita = "OR", (lambda t: render.has_common_match(t, termset, tf))
        else:
            op, aceita = "OR", None
        pais = p.get("pais", "") if p.get("pais") in ("BR", "PT") else ""
        novos, ultimo = self.db.sentences(list(dict.fromkeys(termos)), _int(p.get("depois")), PAGINA,
                                          pais, p.get("autor", "").strip(), aceita, op)
        corpo = "".join(render.quote_html(s, termset, tf, frase) for s in novos)
        return {"html": corpo, "quantos": len(novos), "depois": ultimo, "mais": len(novos) == PAGINA,
                "vazio": vazio}

    def contagem(self, p: dict) -> dict:
        """Total de trechos da aba (sem os filtros, como no Windows)."""
        termos, frase = self._termos(p)
        if not termos:
            return {"n": 0}
        if frase:
            n = self.db.count_filtered(list(dict.fromkeys(frase)),
                                       lambda t: render.contains_phrase(t, frase, self.db.terms_for))
        else:
            n = self.db.count_sentences(list(dict.fromkeys(termos)))
        return {"n": n}

    def _sentenca(self, sid: int) -> Sentence | None:
        r = self.db.conn.execute("SELECT id, work_id, rk, text FROM sentences WHERE id=?", (sid,)).fetchone()
        w = self.db.works.get(r[1]) if r else None
        return Sentence(r[0], r[2], w, r[3]) if w else None

    def contexto(self, p: dict) -> dict:
        """Trechos vizinhos da mesma obra, com as palavras destacadas (ContextDialog)."""
        s = self._sentenca(_int(p.get("id")))
        if s is None:
            return {"html": "<p class='muted'>Trecho não encontrado.</p>"}
        termos, frase = self._termos(p)
        termset, tf = set(termos), self.db.terms_for
        partes = []
        for sid, texto in self.db.context(s.id, 4):
            corpo = render.highlight_phrase(texto, frase, tf) if frase else render.highlight(texto, termset, tf)
            partes.append(f"<p><b>{corpo}</b></p>" if sid == s.id else f'<p class="muted">{corpo}</p>')
        partes.append(f'<p class="qcit">— {render.e(s.work.citation())}</p>')
        return {"html": "".join(partes)}

    def texto_trecho(self, sid: int) -> str:
        s = self._sentenca(sid)
        return f"{s.text}\n— {s.work.citation()}" if s else ""


class Pedido(BaseHTTPRequestHandler):
    server_version = "Abonario"

    def log_message(self, fmt, *args):  # noqa: D401  sem poluir a saída
        pass

    def _enviar(self, codigo: int, corpo: str, tipo: str = "text/html; charset=utf-8") -> None:
        dados = corpo.encode("utf-8")
        try:
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(dados)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # a tela desistiu do pedido (trocou de página)

    def _json(self, obj, codigo: int = 200) -> None:
        self._enviar(codigo, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        ab: Abonario = self.server.abonario
        url = urlparse(self.path)
        p = {k: v[0] for k, v in parse_qs(url.query).items()}
        rota = url.path
        try:
            if rota == "/":
                q, l, d = (p.get(k, "").strip() for k in ("q", "l", "d"))
                if d:
                    self._enviar(200, ab.pagina_definicoes(d))
                elif q or l:
                    self._enviar(200, ab.pagina_verbete(q, l, p.get("modo", "original")))
                else:
                    self._enviar(200, ab.pagina_inicio())
            elif rota == "/aulete":
                self._json(ab.aulete_json(p.get("q", "").strip(), p.get("l", "").strip(),
                                          p.get("modo", "original"), p.get("forcar") == "1"))
            elif rota == "/sugestoes":
                self._json({"itens": ab.sugestoes(p.get("q", ""))})
            elif rota == "/trechos":
                self._json(ab.trechos(p))
            elif rota == "/contagem":
                self._json(ab.contagem(p))
            elif rota == "/contexto":
                self._json(ab.contexto(p))
            elif rota == "/trecho":
                self._enviar(200, ab.texto_trecho(_int(p.get("id"))), "text/plain; charset=utf-8")
            elif rota == "/pref":
                ab.prefs.definir(p.get("tema"), p.get("zoom"))
                self._json({"css": paginas.estilo(ab.prefs.tema), "tema": ab.prefs.tema, "zoom": ab.prefs.zoom})
            elif rota == "/sobre":
                self._enviar(200, ab.pagina_sobre())
            elif rota == "/registro":
                self._enviar(200, ab.pagina_registro())
            else:
                self._enviar(404, "não encontrado", "text/plain; charset=utf-8")
        except Exception:  # noqa: BLE001  qualquer erro vai para a tela e para o registro
            tb = traceback.format_exc()
            ab.anotar_erro(f"{self.path}\n{tb}")
            if rota in ("/", "/sobre", "/registro"):
                self._enviar(500, ab.pagina_erro(tb))
            else:
                self._json({"erro": "algo deu errado; o detalhe ficou no Registro", "detalhe": tb}, 500)


def iniciar(ab: Abonario, porta: int = 0, segundo_plano: bool = True) -> tuple[ThreadingHTTPServer, str]:
    """Liga o servidor em 127.0.0.1 (porta 0 = qualquer porta livre) e devolve (servidor, endereço)."""
    srv = ThreadingHTTPServer(("127.0.0.1", porta), Pedido)
    srv.daemon_threads = True
    srv.abonario = ab
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if segundo_plano:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, url


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Servidor de teste do Abonário para celular")
    ap.add_argument("--db", type=Path, default=None, help="abonario.db (padrão: o da instalação)")
    ap.add_argument("--aulete-cache", type=Path, default=None,
                    help="cache do Aulete (padrão: nenhum, só consulta ao site)")
    ap.add_argument("--porta", type=int, default=8765)
    ap.add_argument("--edicao", default="Abonário", help='nome mostrado (ex.: "Abonário Leve")')
    ap.add_argument("--prefs", type=Path, default=None, help="arquivo de preferências (padrão: só na memória)")
    a = ap.parse_args(argv)
    db = a.db or find_db()
    if db is None:
        raise SystemExit("abonario.db não encontrado; use --db")
    ab = Abonario(db, a.aulete_cache, info={"aparelho": "PC (teste)"}, edicao=a.edicao,
                  prefs=Preferencias(a.prefs))
    srv, url = iniciar(ab, a.porta, segundo_plano=False)
    print(f"{a.edicao} (teste) em {url}  (Ctrl+C para parar)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
