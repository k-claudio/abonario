"""Aparência e funcionamento das telas do Abonário no celular (HTML, CSS e JavaScript).

As páginas são montadas pelo servidor local (servidor.py) e mostradas na WebView do app; no PC
abrem também no Firefox, para testar. As cores dos temas vêm de app/ui/themes.py, como no Windows.
"""
from __future__ import annotations

import html
import json

from app.ui import render, themes

from .copiar import NAO_CLICAVEIS, SECOES_SEM_PALAVRAS

ZOOM_MIN, ZOOM_MAX = -3, 6
LETRA = 17  # tamanho da letra (px) no zoom 0; cada passo de A−/A+ muda 10%


def tamanho_letra(zoom: int) -> float:
    return round(LETRA * 1.1 ** zoom, 1)


def cores(tema: str) -> dict[str, str]:
    t = themes.THEMES.get(tema) or themes.THEMES["claro"]
    k, pal = t["css"], t["palette"] or {}
    return {"fundo": pal.get("base", "#ffffff"), "texto": k["text"], "borda": k["rule"],
            "painel": k["panel"], "link": k["link"], "apagado": k["muted"]}


CSS_MOVEL = """
[hidden] { display: none !important; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; padding: 0 14px 40px; line-height: 1.45; background: var(--fundo); color: var(--texto);
       touch-action: manipulation; overflow-wrap: break-word; }
body.com-ctx { overflow: hidden; }
a { -webkit-tap-highlight-color: transparent; }
.topo { position: sticky; top: 0; z-index: 5; background: var(--fundo); padding: 8px 0 6px; }
.busca { display: flex; gap: 6px; margin: 0; }
.busca input { flex: 1; min-width: 0; }
input, select, button { font: inherit; font-size: 0.95rem; color: var(--texto); }
.busca input, .filtros input, select { padding: 8px 10px; border: 1px solid var(--borda); border-radius: 8px;
                                       background: var(--fundo); }
button { padding: 8px 12px; border: 1px solid var(--borda); border-radius: 8px; background: var(--painel); }
button:disabled { opacity: .5; }
#sugestoes { list-style: none; margin: 4px 0 0; padding: 0; border: 1px solid var(--borda); border-radius: 8px;
             background: var(--fundo); max-height: 55vh; overflow-y: auto; }
#sugestoes li { padding: 10px 12px; border-top: 1px solid var(--borda); }
#sugestoes li:first-child { border-top: 0; }
#sugestoes li.defs { color: var(--apagado); font-style: italic; }
#painel-aa { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }
#painel-aa .grupo { display: flex; gap: 6px; }
#painel-aa button.ativo { border-color: var(--link); box-shadow: inset 0 0 0 1px var(--link); }
h1 { font-size: 1.6em; margin: 8px 0 2px; }
h2 { font-size: 1.2em; }
h3 { font-size: 1.05em; }
table { font-size: .85em; display: block; overflow-x: auto; }
.icone-copiar { display: inline-block; margin-left: 6px; padding: 2px 6px; color: var(--apagado);
                vertical-align: middle; line-height: 0; }
.icone-copiar svg { width: 15px; height: 15px; fill: none; stroke: currentColor; stroke-width: 1.2; }
.icone-copiar .frente { fill: var(--fundo); }
#abon { scroll-margin-top: 64px; margin-top: 18px; }
.abas { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 8px; }
.abas button { flex: 1 1 auto; font-size: .85rem; }
.abas button.ativa { background: var(--fundo); border-color: var(--link); color: var(--link); font-weight: bold; }
.filtros { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 10px; font-size: .85rem; }
.filtros select, .filtros input { font-size: .85rem; padding: 6px 8px; }
.filtros input[type=search] { flex: 1 1 8em; min-width: 0; }
.mais { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin: 6px 0;
        font-size: .85rem; }
#ctx { position: fixed; top: 0; left: 0; right: 0; bottom: 0; z-index: 20; background: var(--fundo);
       overflow-y: auto; padding: 0 14px 40px; }
.ctx-barra { position: sticky; top: 0; display: flex; justify-content: flex-end; gap: 8px; padding: 10px 0;
             background: var(--fundo); }
footer { font-size: .75rem; margin-top: 32px; }
textarea { width: 100%; height: 55vh; font-size: 12px; box-sizing: border-box; }
pre { white-space: pre-wrap; font-size: 12px; }
.aviso { position: fixed; left: 12px; right: 12px; bottom: 16px; padding: 10px 12px; border-radius: 8px;
         background: #3b3a36; color: #fff; font-size: .9rem; z-index: 30; box-shadow: 0 2px 8px rgba(0,0,0,.3); }
"""


def estilo(tema: str) -> str:
    """CSS completo da página no tema: o do Windows (themes.css) e o do celular."""
    t = themes.THEMES.get(tema) or themes.THEMES["claro"]
    raiz = ":root { " + " ".join(f"--{k}: {v};" for k, v in cores(tema).items()) + " }"
    return raiz + themes.css(t) + CSS_MOVEL


JS = r"""
(() => {
'use strict';
const $ = (s, r) => (r || document).querySelector(s);
const CFG = JSON.parse($('#cfg').textContent);
const EST = JSON.parse($('#estado').textContent || '{}');
const NAO = new Set(CFG.nao);
const PAL = /\p{L}+(?:['’]\p{L}+|-\p{L}+)*/gu;

const qs = (o) => Object.keys(o).filter((k) => o[k] !== '' && o[k] != null && o[k] !== false)
  .map((k) => encodeURIComponent(k) + '=' + encodeURIComponent(o[k] === true ? 1 : o[k])).join('&');
const ir = (url) => { location.href = url; };
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const fmt = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.');

function aviso(t, ms) {
  const d = document.createElement('div');
  d.className = 'aviso'; d.setAttribute('role', 'status'); d.textContent = t;
  document.body.appendChild(d);
  setTimeout(() => d.remove(), ms || 3500);
}

async function json(url) {
  const r = await fetch(url);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.erro || ('erro ' + r.status));
  return d;
}

// -- área de transferência --------------------------------------------------------------
function copiaAntiga(t) {
  const ta = document.createElement('textarea');
  ta.value = t; ta.setAttribute('readonly', ''); ta.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
  document.body.appendChild(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}
function copiar(texto, msg) {
  const outro = () => aviso(copiaAntiga(texto) ? msg : 'Não foi possível copiar.');
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(texto).then(() => aviso(msg), outro);
  else outro();
}
async function copiarTrecho(id) {
  try {
    const r = await fetch('/trecho?' + qs({id}));
    copiar(await r.text(), 'Trecho copiado com a referência.');
  } catch (e) { aviso('Não foi possível copiar: ' + e.message); }
}

// -- busca e sugestões --------------------------------------------------------------------
const busca = $('#busca'), q = $('#q'), lista = $('#sugestoes');
let timer = 0, pedido = 0;
function fecharSug() { lista.hidden = true; lista.innerHTML = ''; }
function abrirSug(t, itens) {
  lista.innerHTML = '';
  for (const [, lema] of itens) {
    const li = document.createElement('li'); li.textContent = lema; li.dataset.l = lema; lista.appendChild(li);
  }
  const d = document.createElement('li');
  d.className = 'defs'; d.textContent = '“' + t + '” nas definições'; d.dataset.d = t; lista.appendChild(d);
  lista.hidden = false;
}
q.addEventListener('input', () => {
  clearTimeout(timer);
  const t = q.value.trim();
  if (!t || /[*?]/.test(t)) { fecharSug(); return; }
  timer = setTimeout(async () => {
    const n = ++pedido;
    try {
      const r = await json('/sugestoes?' + qs({q: t}));
      if (n === pedido && q.value.trim() === t) abrirSug(t, r.itens);
    } catch (e) { /* sem sugestões */ }
  }, 120);
});
q.addEventListener('keydown', (e) => { if (e.key === 'Escape') fecharSug(); });
lista.addEventListener('mousedown', (e) => e.preventDefault());
lista.addEventListener('click', (e) => {
  const li = e.target.closest('li');
  if (!li) return;
  fecharSug();
  ir('/?' + (li.dataset.d ? qs({d: li.dataset.d}) : qs({l: li.dataset.l})));
});
busca.addEventListener('submit', (e) => { if (!q.value.trim()) e.preventDefault(); fecharSug(); });

// -- letra e tema --------------------------------------------------------------------------
const aa = $('#aa'), painel = $('#painel-aa');
let zoom = CFG.zoom;
function marcarTema() {
  painel.querySelectorAll('[data-tema]').forEach((b) => b.classList.toggle('ativo', b.dataset.tema === CFG.tema));
}
let filaPref = Promise.resolve();
function salvarPref(p) {  // um pedido por vez, na ordem dos toques (A+ A+ não pode gravar o 1 depois do 2)
  const r = filaPref.then(() => json('/pref?' + qs(p)));
  filaPref = r.catch(() => null);
  return r.catch(() => { aviso('Não foi possível guardar a preferência.'); return null; });
}
aa.addEventListener('click', () => {
  painel.hidden = !painel.hidden; aa.setAttribute('aria-expanded', String(!painel.hidden)); fecharSug();
});
painel.addEventListener('click', async (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.zoom) {
    zoom = Math.max(CFG.zoom_min, Math.min(CFG.zoom_max, zoom + Number(b.dataset.zoom)));
    document.documentElement.style.fontSize = (CFG.letra * Math.pow(1.1, zoom)).toFixed(1) + 'px';
    salvarPref({zoom});
  } else if (b.dataset.tema) {
    const r = await salvarPref({tema: b.dataset.tema});
    if (r && r.css) { $('#tema').textContent = r.css; CFG.tema = b.dataset.tema; marcarTema(); }
  }
});

// -- links das páginas ---------------------------------------------------------------------
document.addEventListener('click', (e) => {
  if (!e.target.closest('.topo')) { fecharSug(); painel.hidden = true; }
  const a = e.target.closest('a');
  if (!a) return;
  const m = /^([a-z]+):(.*)$/s.exec(a.getAttribute('href') || '');
  if (!m) return;  // links do próprio app (/sobre, /registro...)
  e.preventDefault();
  let v = m[2];
  try { v = decodeURIComponent(v); } catch (err) { /* fica como está */ }
  if (m[1] === 'w') ir('/?' + qs({q: v}));
  else if (m[1] === 'l') ir('/?' + qs({l: v}));
  else if (m[1] === 'f') Abon.mostrarForma(v);
  else if (m[1] === 'aulete') Verbete.aulete(v);
  else if (m[1] === 'ctx') Abon.contexto(v);
  else if (m[1] === 'cp') copiarTrecho(v);
  else if (m[1] === 'copiar') Verbete.copiar(v);
  // http e outros: nada, como no Windows
});

// -- verbete: ícones de copiar, Aulete e toque duplo ---------------------------------------
const V = $('#verbete');
const SVG = '<svg viewBox="0 0 14 14" aria-hidden="true"><rect x="4.5" y="1.5" width="8" height="8.5" rx="1.5"/>' +
            '<rect class="frente" x="1.5" y="4.5" width="8" height="8.5" rx="1.5"/></svg>';
function icone(qual, dica) {
  const a = document.createElement('a');
  a.href = 'copiar:' + qual; a.className = 'icone-copiar'; a.title = dica; a.setAttribute('aria-label', dica);
  a.innerHTML = SVG;
  return a;
}
const Verbete = {
  montarCopias() {
    V.querySelectorAll('.icone-copiar').forEach((a) => a.remove());
    const c = EST.copias;
    if (!c || !c.secoes.length) return;
    const h2s = V.querySelectorAll('h2');
    c.secoes.forEach((s, i) => {
      if (h2s[s.h2]) h2s[s.h2].appendChild(icone(String(i), 'Copiar a definição (' + s.titulo + ')'));
    });
    const h1 = V.querySelector('h1');
    if (h1) h1.appendChild(icone('todas', 'Copiar as definições de todas as fontes'));
  },
  copiar(qual) {
    const c = EST.copias;
    if (!c) return;
    const secs = qual === 'todas' ? c.secoes : [c.secoes[Number(qual)]].filter(Boolean);
    if (!secs.length) return;
    let t = secs.map((s) => s.texto).join('\n\n');
    if (c.palavra) t = c.palavra + '\n' + t;
    copiar(t, (qual === 'todas' ? 'Definições copiadas' : 'Definição copiada') +
              ' (' + secs.map((s) => s.titulo).join(', ') + ').');
  },
  async carregarAulete(extra) {
    try {
      const r = await json('/aulete?' + qs(Object.assign({q: EST.q, l: EST.l, modo: EST.modo}, extra || {})));
      this.trocar(r);
      if (r.aviso) aviso(r.aviso);
    } catch (e) { aviso('Não foi possível consultar o Aulete (' + e.message + ').'); }
  },
  trocar(r) {
    const y = window.scrollY;
    V.innerHTML = r.html;
    EST.copias = r.copias;
    this.montarCopias();
    if (r.titulo) document.title = r.titulo + ' — ' + CFG.edicao;
    if (JSON.stringify(r.abon) !== JSON.stringify(EST.abon)) { EST.abon = r.abon; Abon.iniciar(r.abon); }
    window.scrollTo(0, y);
  },
  aulete(v) {
    if (v === 'refresh') { aviso('Consultando aulete.com.br…', 2000); this.carregarAulete({forcar: 1}); }
    else { EST.modo = v === 'updated' ? 'updated' : 'original'; this.carregarAulete(); }
  },
};

function pontoNoTexto(x, y) {
  if (document.caretPositionFromPoint) {
    const p = document.caretPositionFromPoint(x, y);
    return p && {no: p.offsetNode, i: p.offset};
  }
  if (document.caretRangeFromPoint) {
    const r = document.caretRangeFromPoint(x, y);
    return r && {no: r.startContainer, i: r.startOffset};
  }
  return null;
}
// palavra das definições no ponto tocado; nada em títulos, tabelas, links, antes da 1ª seção,
// na conjugação e nas formas encontradas, nem artigos e preposições (as regras do Windows)
function palavraTocada(x, y) {
  const p = pontoNoTexto(x, y);
  if (!p || !p.no || p.no.nodeType !== 3) return null;
  const el = p.no.parentElement;
  if (!el || !V.contains(el) || el.closest('a, h1, h2, h3, h4, h5, h6, table')) return null;
  let topo = el;
  while (topo && topo.parentElement !== V) topo = topo.parentElement;
  let s = topo;
  while (s && s.tagName !== 'H2') { if (s.tagName === 'H1') return null; s = s.previousElementSibling; }
  if (!s) return null;
  const tit = s.textContent.trim();
  if (CFG.sem_palavras.some((x2) => tit.startsWith(x2))) return null;
  const t = p.no.textContent;
  PAL.lastIndex = 0;
  let m;
  while ((m = PAL.exec(t))) {
    const a = m.index, b = a + m[0].length;
    if (a <= p.i && p.i <= b) {
      const n = m[0].toLowerCase().replace(/[’ʼ`´]/g, "'").replace(/^[-']+|[-']+$/g, '');
      return NAO.has(n) ? null : m[0];
    }
    if (a > p.i) break;
  }
  return null;
}
let toque = null;
V.addEventListener('click', (e) => {
  if (!EST.palavras || e.target.closest('a')) { toque = null; return; }
  const ant = toque, agora = Date.now();
  toque = {t: agora, x: e.clientX, y: e.clientY};
  if (!ant || agora - ant.t > 450 || Math.abs(e.clientX - ant.x) > 24 || Math.abs(e.clientY - ant.y) > 24) return;
  toque = null;
  const w = palavraTocada(e.clientX, e.clientY);
  if (!w) return;
  const sel = window.getSelection();
  if (sel) sel.removeAllRanges();
  ir('/?' + qs({q: w}));
});

// -- abonações ------------------------------------------------------------------------------
const A = $('#abon');
const Abon = {
  cfg: null, aba: 'forma', listas: {},
  nova() { return {html: '', n: 0, depois: 0, mais: false, total: null, carregou: false, vazio: '', ocupado: false}; },
  todasAtiva() { return !!(this.cfg && this.cfg.lema && !this.cfg.multi); },
  iniciar(cfg) {
    if (!A) return;
    this.cfg = cfg;
    A.hidden = !cfg;
    if (!cfg) return;
    this.aba = cfg.aba === 'todas' && this.todasAtiva() ? 'todas' : 'forma';
    this.recarregar();
  },
  recarregar() {
    this.listas = {forma: this.nova(), todas: this.nova()};
    this.carregar(this.aba);
    this.contar('forma');
    if (this.todasAtiva()) this.contar('todas');
    this.rotulos(); this.mostrar();
  },
  params(aba) {
    const c = this.cfg;
    const p = {aba, proper: c.proper ? 1 : '', pais: $('#f-pais').value, autor: $('#f-autor').value.trim()};
    if (aba === 'forma') p.forma = c.forma;
    else { p.lema = c.lema; p.formas = c.formas.join(' '); p.amb = $('#f-amb').checked ? 1 : ''; }
    return p;
  },
  async carregar(aba) {
    const L = this.listas[aba];
    if (L.ocupado) return;
    L.ocupado = true;
    if (aba === this.aba) this.info();
    try {
      const r = await json('/trechos?' + qs(Object.assign(this.params(aba), {depois: L.depois})));
      if (this.listas[aba] !== L) return;  // a lista recomeçou enquanto carregava
      L.html += r.html; L.n += r.quantos; L.depois = r.depois; L.mais = r.mais; L.vazio = r.vazio || '';
    } catch (e) {
      if (this.listas[aba] !== L) return;
      L.vazio = 'Erro ao carregar os trechos (' + e.message + ').';
    }
    L.carregou = true; L.ocupado = false;
    if (aba === this.aba) this.mostrar();
  },
  async contar(aba) {
    const L = this.listas[aba];
    try {
      const r = await json('/contagem?' + qs(this.params(aba)));
      if (this.listas[aba] === L) { L.total = r.n; this.rotulos(); if (aba === this.aba) this.info(); }
    } catch (e) { /* fica sem total */ }
  },
  rotulos() {
    const c = this.cfg, n = (L) => (L.total == null ? '' : ' (' + fmt(L.total) + ')');
    const b0 = A.querySelector('[data-aba="forma"]'), b1 = A.querySelector('[data-aba="todas"]');
    const nome = c.multi_forma ? 'Esta expressão' : 'Esta forma';
    b0.textContent = c.forma ? nome + ': ' + c.forma + n(this.listas.forma) : nome;
    b1.textContent = this.todasAtiva() ? 'Todas as formas de ' + c.lema + n(this.listas.todas) : 'Todas as formas';
    b1.disabled = !this.todasAtiva();
  },
  mostrar() {
    const L = this.listas[this.aba];
    $('#trechos').innerHTML = L.html ||
      '<p class="muted">' + esc(L.carregou ? (L.vazio || 'Nenhum trecho encontrado nos textos.') : 'Carregando…') + '</p>';
    A.querySelectorAll('.abas button').forEach((b) => b.classList.toggle('ativa', b.dataset.aba === this.aba));
    $('#f-amb').parentElement.hidden = this.aba !== 'todas';
    this.info();
  },
  info() {
    const L = this.listas[this.aba];
    $('#t-info').textContent = L.carregou ? fmt(L.n) + ' de ' + (L.total == null ? '…' : fmt(L.total)) + ' trechos' : '';
    const b = $('#t-mais');
    b.hidden = !L.mais; b.disabled = L.ocupado;
    b.textContent = L.ocupado ? 'Carregando…' : 'Carregar mais trechos';
  },
  trocarAba(aba) {
    if (aba === 'todas' && !this.todasAtiva()) return;
    this.aba = aba;
    const L = this.listas[aba];
    if (!L.carregou && !L.ocupado) this.carregar(aba);
    this.mostrar();
  },
  mostrarForma(v) {
    if (!this.cfg) return;
    this.cfg.forma = v;
    this.cfg.multi_forma = (v.match(PAL) || []).length > 1;
    this.listas.forma = this.nova();
    this.aba = 'forma';
    this.carregar('forma'); this.contar('forma'); this.rotulos(); this.mostrar();
    A.scrollIntoView({behavior: 'smooth', block: 'start'});
  },
  async contexto(id) {
    if (!this.cfg) return;
    try {
      const r = await json('/contexto?' + qs(Object.assign(this.params(this.aba), {id})));
      abrirCtx(r.html, id);
    } catch (e) { aviso('Não foi possível abrir o contexto (' + e.message + ').'); }
  },
};
if (A) {
  A.querySelector('.abas').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (b) Abon.trocarAba(b.dataset.aba);
  });
  for (const id of ['#f-pais', '#f-autor', '#f-amb']) $(id).addEventListener('change', () => Abon.recarregar());
  $('#f-autor').addEventListener('keydown', (e) => { if (e.key === 'Enter') e.target.blur(); });
  $('#t-mais').addEventListener('click', () => Abon.carregar(Abon.aba));
}

// -- contexto: janela por cima da página; o botão voltar fecha ------------------------------
const CTX = $('#ctx');
let ctxId = null;
function abrirCtx(html, id) {
  $('#ctx-corpo').innerHTML = html;
  ctxId = id; CTX.hidden = false; document.body.classList.add('com-ctx');
  history.pushState({ctx: id}, '');
  const b = $('#ctx-corpo b');
  if (b) b.scrollIntoView({block: 'center'});
}
function fecharCtx() { CTX.hidden = true; document.body.classList.remove('com-ctx'); ctxId = null; }
$('#ctx-fechar').addEventListener('click', () => history.back());
$('#ctx-copiar').addEventListener('click', () => { if (ctxId) copiarTrecho(ctxId); });
window.addEventListener('popstate', () => { if (!CTX.hidden) fecharCtx(); });

// -- registro de erros ----------------------------------------------------------------------
const reg = $('#copiar-registro');
if (reg) reg.addEventListener('click', () => copiar($('#registro').value, 'Registro copiado.'));

marcarTema();
Verbete.montarCopias();
if (EST.abon) Abon.iniciar(EST.abon);
if (EST.aulete === 'pendente') Verbete.carregarAulete();
})();
"""

ABONACOES = """
<section id="abon" hidden>
<h2>Abonações</h2>
<div class="abas"><button type="button" data-aba="forma">Esta forma</button><button type="button" data-aba="todas">Todas as formas</button></div>
<div class="filtros">
<select id="f-pais" aria-label="País dos autores"><option value="">Brasil e Portugal</option><option value="BR">Só autores brasileiros</option><option value="PT">Só autores portugueses</option></select>
<input id="f-autor" type="search" placeholder="filtrar por autor" autocomplete="off" autocapitalize="off" enterkeyhint="done" aria-label="Filtrar por autor">
<label><input type="checkbox" id="f-amb"> excluir formas ambíguas</label>
</div>
<div id="trechos"></div>
<div class="mais"><span id="t-info" class="muted"></span><button type="button" id="t-mais" hidden>Carregar mais trechos</button></div>
</section>
"""


def _json(obj) -> str:
    """JSON para dentro de <script> (sem fechar a tag por engano)."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def pagina(titulo: str, corpo: str, *, q: str = "", tema: str = "claro", zoom: int = 0,
           estado: dict | None = None, abonacoes: bool = False, edicao: str = "Abonário") -> str:
    """Página completa: busca no topo, o corpo, o painel de abonações (se houver) e o rodapé."""
    cfg = {"nao": sorted(NAO_CLICAVEIS), "sem_palavras": list(SECOES_SEM_PALAVRAS), "tema": tema,
           "zoom": zoom, "zoom_min": ZOOM_MIN, "zoom_max": ZOOM_MAX, "letra": LETRA, "edicao": edicao}
    temas = "".join(f'<button type="button" data-tema="{k}">{render.e(t["label"])}</button>'
                    for k, t in themes.THEMES.items())
    return (
        f'<!DOCTYPE html><html lang="pt-BR" style="font-size:{tamanho_letra(zoom)}px"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{render.e(titulo)} — {render.e(edicao)}</title>"
        f'<style id="tema">{estilo(tema)}</style></head><body>'
        '<header class="topo">'
        '<form class="busca" id="busca" action="/" method="get" autocomplete="off" role="search">'
        f'<input id="q" type="search" name="q" value="{html.escape(q, quote=True)}" placeholder="Palavra ou forma"'
        ' autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="search" aria-label="Pesquisar">'
        '<button type="submit">Buscar</button>'
        '<button type="button" id="aa" aria-label="Tamanho da letra e tema" aria-expanded="false">Aa</button>'
        '</form><ul id="sugestoes" hidden></ul>'
        '<div id="painel-aa" hidden><span class="grupo">'
        '<button type="button" data-zoom="-1" aria-label="Letra menor">A−</button>'
        '<button type="button" data-zoom="1" aria-label="Letra maior">A+</button></span>'
        f'<span class="grupo">{temas}</span></div>'
        "</header>"
        f'<main><article id="verbete">{corpo}</article>{ABONACOES if abonacoes else ""}</main>'
        '<footer class="muted"><a href="/">Início</a> · <a href="/sobre">Fontes e licenças</a> · '
        '<a href="/registro">Registro e diagnóstico</a></footer>'
        '<div id="ctx" hidden role="dialog" aria-modal="true" aria-label="Contexto"><div class="ctx-barra">'
        '<button type="button" id="ctx-copiar">Copiar trecho</button>'
        '<button type="button" id="ctx-fechar">Fechar</button></div><div id="ctx-corpo"></div></div>'
        f'<script id="cfg" type="application/json">{_json(cfg)}</script>'
        f'<script id="estado" type="application/json">{_json(estado or {})}</script>'
        f"<script>{JS}</script></body></html>"
    )


# -- textos das páginas fixas -----------------------------------------------------------------

def inicio(edicao: str, stats: dict, cache_n: int, leve: bool) -> str:
    cache = f" · {render.fmt_n(cache_n)} verbetes do Aulete salvos offline" if cache_n else ""
    nota = ("<p class='muted'>Versão leve: cerca de 30% das abonações, com obras inteiras de autores "
            "clássicos brasileiros e portugueses (sem traduções). O dicionário é o mesmo da versão completa.</p>"
            if leve else "")
    return (
        f"<h1>{render.e(edicao)}</h1>"
        "<p>Dicionário da língua portuguesa com consulta primária no Caldas Aulete "
        "(<i>aulete.com.br</i>, priorizando o <b>Verbete Original</b>) e abonações de escritores "
        "brasileiros e portugueses.</p>"
        "<h2>Como usar</h2><ul>"
        "<li>Digite qualquer palavra ou <b>forma flexionada</b>: <a href='w:fizéramos'>fizéramos</a>, "
        "<a href='w:coubesse'>coubesse</a>, <a href='w:meninas'>meninas</a>, "
        "<a href='w:dir-lhe-ia'>dir-lhe-ia</a>. Ao digitar, aparecem sugestões de verbetes; a última "
        "opção busca o texto <b>nas definições</b>.</li>"
        "<li><b>Acesso offline:</b> os verbetes do Aulete já consultados ficam salvos no aparelho e abrem "
        "sem internet (toque em <i>atualizar</i> para recarregar quando estiver online).</li>"
        "<li>Também reconhece grafias antigas: <a href='w:pharmacia'>pharmacia</a>, "
        "<a href='w:elle'>elle</a>, <a href='w:hontem'>hontem</a>; e palavras sem acento: "
        "<a href='w:coracao'>coracao</a>. Use <b>*</b> como coringa: <a href='w:*ção'>*ção</a>.</li>"
        "<li><b>Toque duas vezes</b> numa palavra das definições para abri-la (artigos e preposições "
        "ficam de fora). O botão <b>voltar</b> do Android volta à palavra anterior.</li>"
        "<li><b>Abonações:</b> a primeira aba mostra os trechos com a forma pesquisada; a segunda, com todas "
        "as formas do lema. Toque numa forma da conjugação para ver só os trechos dela.</li>"
        "<li><b>Copiar:</b> o ícone ao lado do nome de cada fonte copia a palavra e a definição dela; o que "
        "fica ao lado da palavra copia a palavra e as definições de todas as fontes.</li>"
        "<li><b>Aa</b>, ao lado de Buscar: tamanho da letra e tema (claro, sépia ou escuro).</li></ul>"
        f"{nota}"
        f"<p class='muted'>Base local: {render.fmt_n(stats['verbetes'])} verbetes · "
        f"{render.fmt_n(stats['formas'])} formas · {render.fmt_n(stats['trechos'])} trechos de "
        f"{render.fmt_n(stats['obras'])} obras{cache}.</p>"
    )


def sobre(edicao: str, versao: str, cache_n: int, leve: bool) -> str:
    nota = (" Esta versão leve traz cerca de 30% das abonações, com obras inteiras de autores clássicos."
            if leve else "")
    return (
        f"<h1>{render.e(edicao)} {render.e(versao)}</h1>"
        "<p>Consulta primária no <b>Dicionário Caldas Aulete</b> (aulete.com.br, priorizando o Verbete "
        "Original) com cache local persistente, e lematização, abonações e fallback de definições "
        f"inteiramente offline.{nota} Fontes locais:</p><ul>"
        "<li><b>Dicionário Aberto</b> (Novo Diccionário da Língua Portuguesa, Cândido de Figueiredo, 1913; "
        "edição digital de Alberto Simões e colaboradores) — CC BY-SA 2.5 PT.</li>"
        "<li><b>Wikcionário</b> (pt.wiktionary.org), extração kaikki.org — CC BY-SA 4.0.</li>"
        "<li><b>Wiktionary</b> (en.wiktionary.org), flexões e grafias antigas, extração kaikki.org — "
        "CC BY-SA 4.0.</li>"
        "<li><b>Lista de lematização do português</b>, Michal Měchura — ODbL.</li>"
        "<li><b>Projeto Gutenberg</b> — livros em domínio público.</li>"
        "<li><b>Wikisource em português</b> — textos em domínio público; transcrições CC BY-SA.</li></ul>"
        "<p>Os verbetes consultados no Caldas Aulete ficam salvos neste aparelho para acesso offline. "
        f"Cache offline atual: <b>{render.fmt_n(cache_n)}</b> verbete(s).</p>"
        "<p>O Abonário é software livre, sob a GNU GPL versão 3. Código-fonte: "
        "https://github.com/k-claudio/abonario</p>"
    )


def registro(texto: str, diagnostico: dict) -> str:
    linhas = "".join(f"<li><b>{render.e(k)}:</b> {render.e(str(v))}</li>" for k, v in diagnostico.items())
    erros = (f"<p><button type='button' id='copiar-registro'>Copiar</button></p>"
             f"<textarea id='registro' readonly>{render.e(texto)}</textarea>"
             if texto else "<p class='muted'>Nenhum erro registrado.</p>")
    return f"<h1>Registro de erros</h1>{erros}<h2>Diagnóstico</h2><ul>{linhas}</ul>"
