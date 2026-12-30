"""Gera os ícones do Abonário para Android em movel/icons/, com o desenho do ícone do Windows.

O desenho é o de build/make_icon.py (copiado, sem alterá-lo), com as cores como parâmetro:
a versão normal usa as do Windows e a leve, as mesmas invertidas. Os nomes seguem o que o Briefcase
procura ({icon}-{variante}-{tamanho}.png):

- square 48–192: quadrado arredondado (como no Windows), ícone dos Androids antigos;
- round 48–192: o mesmo num círculo;
- adaptive 108–432: só a letra e as aspas, fundo transparente, dentro da área que o Android
  nunca corta; o fundo do ícone é a cor splash_background_color do pyproject.toml;
- square 320–1280: a tela de abertura (letra e aspas no meio da mesma cor de fundo).

    .venv\\Scripts\\python.exe movel\\gerar_icones.py
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath

PASTA = Path(__file__).resolve().parent / "icons"
# (fundo, letra, aspas); o fundo vai também em splash_background_color, no pyproject.toml.
# A normal tem as cores do Windows; a leve, as mesmas invertidas (as aspas escurecidas para
# aparecerem sobre o creme).
VERSOES = {
    "abonario": ("#8a3b12", "#fbf3e4", "#f2c879"),
    "abonario-leve": ("#fbf3e4", "#8a3b12", "#c08a2a"),
}

PEQUENOS = (48, 72, 96, 144, 192)
ABERTURA = (320, 480, 640, 960, 1280)
ADAPTATIVOS = (108, 162, 216, 324, 432)
# fração do quadro ocupada pelo desenho: adaptativo (área segura de 66 de 108) e abertura
ESCALA = {"adaptive": 0.62, "abertura": 0.42, "round": 0.92}


def _letras(p: QPainter, ox: float, oy: float, s: float, letra: str, aspas: str) -> None:
    """O "A" e as aspas de make_icon.draw, num quadro de lado s a partir de (ox, oy)."""
    r = QRectF(ox + s * 0.04, oy + s * 0.04, s * 0.92, s * 0.92)
    p.setPen(QColor(letra))
    f = QFont("Georgia")
    f.setBold(True)
    f.setPixelSize(max(1, int(s * 0.66)))
    p.setFont(f)
    p.drawText(r.adjusted(0, -s * 0.04, 0, 0), Qt.AlignCenter, "A")
    p.setPen(QColor(aspas))
    f2 = QFont("Georgia")
    f2.setPixelSize(max(1, int(s * 0.2)))
    p.setFont(f2)
    p.drawText(r.adjusted(s * 0.52, s * 0.52, 0, 0), Qt.AlignCenter, "“”")


def desenhar(tamanho: int, cores: tuple[str, str, str], forma: str) -> QImage:
    """cores: (fundo, letra, aspas); forma: square, round, adaptive ou abertura."""
    fundo, letra, aspas = cores
    img = QImage(tamanho, tamanho, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    s = float(tamanho)
    if forma == "square":
        caminho = QPainterPath()
        caminho.addRoundedRect(QRectF(s * 0.04, s * 0.04, s * 0.92, s * 0.92), s * 0.18, s * 0.18)
        p.fillPath(caminho, QColor(fundo))
        _letras(p, 0, 0, s, letra, aspas)
    else:
        if forma == "round":
            caminho = QPainterPath()
            caminho.addEllipse(QRectF(s * 0.02, s * 0.02, s * 0.96, s * 0.96))
            p.fillPath(caminho, QColor(fundo))
        b = s * ESCALA[forma]
        _letras(p, (s - b) / 2, (s - b) / 2, b, letra, aspas)
    p.end()
    return img


def gerar(pasta: Path = PASTA) -> list[Path]:
    pasta.mkdir(parents=True, exist_ok=True)
    feitos = []
    for nome, cores in VERSOES.items():
        pedidos = ([("square", n, "square") for n in PEQUENOS] + [("round", n, "round") for n in PEQUENOS]
                   + [("square", n, "abertura") for n in ABERTURA]
                   + [("adaptive", n, "adaptive") for n in ADAPTATIVOS])
        for variante, n, forma in pedidos:
            destino = pasta / f"{nome}-{variante}-{n}.png"
            if not desenhar(n, cores, forma).save(str(destino)):
                raise OSError(f"não consegui gravar {destino}")
            feitos.append(destino)
    return feitos


if __name__ == "__main__":
    app = QGuiApplication([])
    feitos = gerar()
    print(f"{len(feitos)} ícones gerados em {PASTA}")
