"""Abonário para Android, versão normal: abre o app com o banco da pasta dados/."""
from pathlib import Path

from abonario_movel.app import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parent / "dados").main_loop()
