# Abonário

Dicionário da língua portuguesa para Windows, Linux e Android com busca primária no **Caldas Aulete**
([aulete.com.br](https://aulete.com.br), priorizando o **Verbete Original**), além de base
offline com abonações de escritores brasileiros e portugueses e lematização de qualquer forma
flexionada.

## Baixar

As versões prontas estão em [Releases](https://github.com/k-claudio/abonario/releases).

### Windows 10/11 (64 bits)

- **`Instalar-Abonario.exe`** (recomendado): abra e siga o assistente. Instala só para o seu usuário,
  sem senha de administrador, cria os atalhos e pode ser desinstalado em *Configurações → Aplicativos*.
- **`Abonario-portatil.zip`**: não instala nada. Clique com o botão direito em **Extrair tudo** e abra o
  `Abonario.exe` **dentro da pasta extraída** (ele não funciona se for tirado da pasta).

Se o Windows mostrar "O Windows protegeu o computador", clique em **Mais informações → Executar assim mesmo**
(o aviso aparece porque o programa não tem assinatura digital paga).

### Linux (64 bits, Intel ou AMD)

- **`Abonario-Linux.tar.gz`**: extraia no lugar onde o programa vai ficar, abra um terminal na pasta
  `Abonario` e digite `./instalar.sh`. Isso põe o Abonário no menu de aplicativos, sem senha de
  administrador. Para tirar o atalho, digite `./instalar.sh --remover`; para abrir sem criá-lo, `./Abonario`.

Funciona no Ubuntu 22.04, Linux Mint 21, Debian 12, Fedora 36 e versões mais novas.

### Android 7 ou mais novo

- **`Abonario-Android.apk`**: o Abonário, com todas as abonações.
- **`Abonario-Leve-Android.apk`**: o Abonário Leve, com o mesmo dicionário e cerca de 30% das abonações,
  em obras inteiras de autores clássicos brasileiros e portugueses, sem traduções.

Baixe o `.apk` no celular e abra o arquivo; o Android pede para permitir a instalação de apps de fora da loja.
Os dois apps podem ficar instalados juntos.

## Uso

Abra **Abonário** pelo Menu Iniciar ou pela Área de Trabalho (Windows), pelo menu de aplicativos (Linux)
ou pelo ícone do app (Android) e digite uma palavra ou forma:
`fizéramos`, `coubesse`, `meninas`, `dir-lhe-ia`, `pharmacia`, `coracao`, `*ção`.

- O verbete realiza consulta primária no **Caldas Aulete** (`aulete.com.br`), dando
  prioridade ao **Verbete Original** (com alternância para o *Verbete Atualizado* / *Verbete Novo*
  quando disponível e fallback para as fontes locais se estiver offline ou não encontrado).
  Cada verbete encontrado no Aulete é salvo automaticamente em cache local persistente
  (`aulete_cache.db` em `%LOCALAPPDATA%\Abonario\`, ou ao lado de `abonario.db` no modo
  portátil; sobrescrevível por `ABONARIO_AULETE_CACHE`), tornando-o acessível **100% offline**
  nas próximas sessões — use o link **atualizar** para recarregar quando estiver online.
  Mostra ainda a análise da forma (ex.: "1ª pessoa do plural do pretérito mais-que-perfeito do
  indicativo de **fazer**"), as definições do Dicionário Aberto e do Wikcionário, a conjugação
  e todas as formas encontradas nos textos.
- O painel de abonações tem duas abas: trechos com a forma pesquisada e trechos com
  todas as formas do lema. Filtros: Brasil/Portugal, autor, excluir formas ambíguas.
  "contexto" mostra as frases vizinhas; "copiar" copia o trecho com a referência.
- Um duplo clique numa palavra das definições abre o verbete dela numa aba nova. No Android não há abas:
  toque duas vezes na palavra para abri-la e use o botão voltar para retornar à anterior.
- O ícone ao lado do nome de cada fonte copia a palavra e a definição daquela fonte; o que fica ao lado da
  palavra copia as definições de todas as fontes.

## Reconstruir os dados (requer internet só nesta etapa)

```
py -3.12 -m venv .venv
.venv\Scripts\pip install PySide6-Essentials pyinstaller mwparserfromhell pytest
cd build
..\.venv\Scripts\python fetch.py            # baixa as fontes para cache/
..\.venv\Scripts\python build_lexicon.py    # formas -> lemas, grafias antigas
..\.venv\Scripts\python build_corpus.py     # Wikisource + Gutenberg -> trechos e índice
..\.venv\Scripts\python build_dictionary.py # Dicionário Aberto + Wikcionário
..\.venv\Scripts\python build_aulete.py     # pré-carrega aulete_cache.db (opcional e retomável)
..\.venv\Scripts\python finalize.py         # VACUUM e relatório
cd ..
.venv\Scripts\python -m pytest -q
.venv\Scripts\pyinstaller --workpath cache\pyinstaller abonario.spec
powershell -ExecutionPolicy Bypass -File build\install.ps1
.venv\Scripts\python build\make_portable.py    # Abonario-portatil.zip
.venv\Scripts\python build\make_installer.py   # Instalar-Abonario.exe (requer o Inno Setup 6 ou 7)
```

O `build_aulete.py` é opcional e retomável (usa `--workers 6` e `--delay 0` por padrão com HTTP keep-alive e gravação em lote; aceita também `--dry-run`, `--limit N`, `--source both` e `--vacuum` para compactar no final). O `install.ps1` **move** `data\abonario.db` (e `data\aulete_cache.db`, se existir) para a pasta instalada (`%LOCALAPPDATA%\Programs\Abonario`), e `make_portable.py` / `make_installer.py` incluem o `aulete_cache.db` automaticamente quando ele está presente nessa pasta. Os testes encontram o banco lá automaticamente.
Para liberar espaço depois de instalar, podem ser apagadas as pastas `cache\` (fontes baixadas,
~300 MB) e `.venv\`; elas só são necessárias para reconstruir os dados.

### Versões para Linux e Android

- **Linux**: o GitHub Actions monta o pacote a cada envio ao ramo `linux`, com os bancos já publicados no
  release, e o confere no Ubuntu, no Debian e no Fedora
  ([`.github/workflows/linux.yml`](.github/workflows/linux.yml)).
- **Android**: os apps são gerados com o [Briefcase](https://briefcase.readthedocs.io), a partir da pasta
  `movel/`. Antes, ponha `abonario.db` e `aulete_cache.db` em `src/abonario/dados/` (ou
  `src/abonario_leve/dados/`); o banco da versão leve é feito por `gerar_leve.py`.

  ```
  briefcase create android -a abonario    # ou abonario_leve
  briefcase build android -a abonario
  ```

## Estrutura

- `app/core/aulete.py`: cliente HTTP com cache LRU e persistência em SQLite (`aulete_cache.db`), decodificador híbrido UTF-8/cp1252 e parser/sanitizador do `aulete.com.br` (prioridade ao Verbete Original).
- `app/core/textnorm.py`: tokenização, pronomes átonos (fazê-lo, dir-lhe-ia, separal-os) e
  modernização da grafia antiga (mettido → metido, quasi → quase). É usado na construção do índice.
- `app/core/lookup.py`: resolve a busca (forma → lema, grafia antiga, sem acento, coringas).
- `app/core/db.py`: consultas somente leitura ao `abonario.db` (SQLite + FTS5).
- `app/ui/`: interface Qt Widgets (sem navegador embutido).
- `build/`: scripts de construção dos dados (incluindo `build_aulete.py` para pré-carregar `aulete_cache.db`), instalação e empacotamento.
- `build/linux/`: receita do pacote para Linux, atalho do menu (`instalar.sh`) e conferência (`conferir.sh`).
- `movel/`: apps para Android. Um servidor local dentro do app monta as páginas com o mesmo `app/core/` e com
  `render.py` e `themes.py`, de `app/ui/`.

## Licença

O código do Abonário é software livre, distribuído sob a **GNU General Public License v3.0**
(arquivo [LICENSE](LICENSE)). Os dados embutidos no programa seguem as licenças de suas fontes,
listadas abaixo.

## Fontes e licenças

- Caldas Aulete Digital (`aulete.com.br`) — consultado sob demanda e salvo em cache local persistente para acesso offline (não embutido na base distribuída)
- Dicionário Aberto (Cândido de Figueiredo, 1913; ed. digital de Alberto Simões) — CC BY-SA 2.5 PT
- Wikcionário (pt) e Wiktionary (en), extrações de kaikki.org — CC BY-SA 4.0
- Lista de lematização do português, Michal Měchura — ODbL
- Projeto Gutenberg e Wikisource em português — textos em domínio público
