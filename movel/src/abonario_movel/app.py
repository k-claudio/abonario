"""Abonário para Android: prepara os dados, liga o servidor local e mostra as páginas numa WebView."""
from __future__ import annotations

import html
import os
import shutil
import threading
import time
import traceback
from pathlib import Path

import toga
from toga.style import Pack

PREPARANDO = """<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="font-family: sans-serif; padding: 24px; color: #5a2d0c">
<h2>Preparando o dicionário…</h2><p>Na primeira vez isso pode levar um pouco.</p></body></html>"""


def listar(pasta: Path) -> str:
    """Arquivos de uma pasta com o tamanho (para o diagnóstico de erros)."""
    try:
        return ", ".join(f"{p.name} ({p.stat().st_size / 2**20:.0f} MB)" for p in sorted(pasta.iterdir()))
    except OSError as exc:
        return f"(não deu para listar: {exc})"


class AbonarioMovel(toga.App):
    def __init__(self, dados_apk: Path, **kwargs) -> None:
        self.dados_apk = Path(dados_apk)  # pasta "dados" que veio dentro do .apk
        super().__init__(**kwargs)

    def startup(self) -> None:
        self.web = toga.WebView(style=Pack(flex=1))
        self.main_window = toga.MainWindow(title=self.formal_name)
        self.main_window.content = self.web
        self.web.set_content("about:blank", PREPARANDO)
        self.main_window.show()
        self._ligar_voltar()
        threading.Thread(target=self._preparar, daemon=True).start()

    # -- dados e servidor (fora da linha da tela) --------------------------------------
    def _preparar(self) -> None:
        registro = None
        try:
            t0 = time.monotonic()
            dados = Path(self.paths.data)
            dados.mkdir(parents=True, exist_ok=True)
            registro = dados / "registro.txt"
            try:  # certificados para o https do Aulete
                import certifi
                os.environ.setdefault("SSL_CERT_FILE", certifi.where())
            except ImportError:
                pass
            banco = self.dados_apk / "abonario.db"
            if not banco.exists():
                raise FileNotFoundError(f"banco não encontrado em {banco}; na pasta: {listar(self.dados_apk)}")
            # o cache do Aulete precisa ser gravável e sobreviver às atualizações do app: vai para a
            # pasta de dados na primeira vez; depois cresce com as consultas feitas no celular
            cache = dados / "aulete_cache.db"
            origem = self.dados_apk / "aulete_cache.db"
            if not cache.exists() and origem.exists():
                tmp = dados / "aulete_cache.db.copiando"
                shutil.copyfile(origem, tmp)
                tmp.replace(cache)
            t1 = time.monotonic()
            from .servidor import Abonario, Preferencias, iniciar
            ab = Abonario(banco, cache, registro=registro, edicao=self.formal_name,
                          prefs=Preferencias(dados / "preferencias.json"), info={
                              "aparelho": "Android",
                              "preparo dos dados": f"{t1 - t0:.1f} s",
                              "pasta do app": f"{self.dados_apk}: {listar(self.dados_apk)}",
                              "pasta de dados": str(dados),
                          })
            _, url = iniciar(ab)
            self.loop.call_soon_threadsafe(self._abrir, url)
        except Exception:  # noqa: BLE001  mostra o erro na tela para o usuário copiar
            tb = traceback.format_exc()
            if registro is not None:
                try:
                    with open(registro, "a", encoding="utf-8") as f:
                        f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} (ao abrir)\n{tb}\n")
                except OSError:
                    pass
            self.loop.call_soon_threadsafe(self._mostrar_erro, tb)

    def _abrir(self, url: str) -> None:
        self.web.url = url

    def _mostrar_erro(self, tb: str) -> None:
        self.web.set_content("about:blank", (
            "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'></head>"
            "<body style='font-family: sans-serif; padding: 16px'>"
            f"<h2>O {html.escape(self.formal_name)} não conseguiu abrir</h2>"
            "<p>Toque no texto abaixo, selecione tudo, copie e mande para quem está fazendo o app.</p>"
            f"<textarea readonly style='width:100%; height:70vh; font-size:12px'>{html.escape(tb)}</textarea>"
            "</body></html>"))

    # -- botão voltar do Android: volta à página anterior; na primeira página, fecha ----
    def _ligar_voltar(self) -> None:
        impl = getattr(self, "_impl", None)
        if impl is None or not hasattr(impl, "back_callback"):
            return  # fora do Android
        try:
            nativo = self.web._impl.native

            def voltar() -> None:
                if nativo.canGoBack():
                    nativo.goBack()
                else:
                    impl.back_callback.setEnabled(False)
                    impl.native.getOnBackPressedDispatcher().onBackPressed()
                    impl.back_callback.setEnabled(True)

            impl.android_handleOnBackPressed = voltar
            impl.back_callback.setEnabled(True)
        except Exception:  # noqa: BLE001  sem o atalho, o voltar padrão fecha o app
            pass


def main(dados_apk: Path) -> AbonarioMovel:
    return AbonarioMovel(dados_apk)
