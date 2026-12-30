#!/bin/bash
# Confere o pacote pronto num Linux limpo (roda no GitHub, dentro de um contêiner; ver linux.yml).
#
#   conferir.sh Abonario-Linux.tar.gz pasta_das_fotos
#
# Precisa de: Xvfb, openbox, xdotool, xprop, ImageMagick, desktop-file-validate, weston.
set -euo pipefail

pacote=$(realpath "$1")
mkdir -p "$2"
fotos=$(realpath "$2")
export LANG=C.UTF-8 LC_ALL=C.UTF-8
export HOME; HOME=$(mktemp -d)
unset XDG_DATA_HOME XDG_CONFIG_HOME XDG_CACHE_HOME WAYLAND_DISPLAY
export XDG_RUNTIME_DIR="$HOME/run"; mkdir -m 700 "$XDG_RUNTIME_DIR"

abertos=()
encerrar() { for p in "${abertos[@]}"; do kill "$p" 2>/dev/null || true; done; }
trap encerrar EXIT
falhas=0
ok()    { echo "ok     $*"; }
falha() { echo "FALHA  $*"; falhas=$((falhas + 1)); }
foto()  { if command -v magick >/dev/null; then magick import -window root "$1"; else import -window root "$1"; fi; }

echo "=== $(. /etc/os-release; echo "$PRETTY_NAME"), $(ldd --version | sed -n 1p)"

# 1. extrair numa pasta com espaço no nome
mkdir "$HOME/Meus Programas"
tar -xzf "$pacote" -C "$HOME/Meus Programas"
pasta="$HOME/Meus Programas/Abonario"
ls -la "$pasta"
du -sh "$pasta"

# 2. bibliotecas que faltam
faltam=$(find "$pasta" -type f \( -name '*.so' -o -name '*.so.*' -o -name Abonario \) -print0 |
         LD_LIBRARY_PATH="$pasta/_internal:$pasta/_internal/PySide6/Qt/lib" xargs -0 -n1 ldd 2>/dev/null |
         grep 'not found' | sort | uniq -c || true)
if [ -z "$faltam" ]; then ok "nenhuma biblioteca falta"; else echo "aviso: bibliotecas não encontradas:"; echo "$faltam"; fi

# 3. atalho do menu
"$pasta/instalar.sh"
atalho="$HOME/.local/share/applications/Abonario.desktop"
if desktop-file-validate "$atalho"; then ok "atalho válido"; else falha "atalho inválido"; fi
[ -f "$(sed -n 's/^Icon=//p' "$atalho")" ] && ok "ícone do atalho existe" || falha "ícone do atalho não existe"

# 4. tela X11 sem monitor
Xvfb :99 -screen 0 1366x900x24 >/dev/null 2>&1 & abertos+=($!)
export DISPLAY=:99
sleep 2
openbox >/dev/null 2>&1 & abertos+=($!)
sleep 1

# 4a. pesquisas automáticas, com uma foto da janela para cada uma
if timeout 120 "$pasta/Abonario" --smoke "fizéramos;coubesse;pharmacia;*ção" --screenshot "$fotos/x11"; then
    ok "pesquisas automáticas no X11"
else
    falha "pesquisas automáticas no X11 (código $?)"
fi

# 4b. uso normal: abrir pelo atalho, digitar uma palavra e apertar Enter
sh -c "exec $(sed -n 's/^Exec=//p' "$atalho")" >"$fotos/saida.txt" 2>&1 & programa=$!; abertos+=("$programa")
if janela=$(timeout 60 xdotool search --sync --onlyvisible --name 'portuguesa' | sed -n 1p) && [ -n "$janela" ]; then
    ok "abriu pelo atalho"
    xprop -id "$janela" WM_CLASS
    timeout 10 xdotool windowactivate --sync "$janela" || true
    sleep 2
    foto "$fotos/uso-1-abertura.png"
    xdotool type --delay 80 "saudade"
    xdotool key Return
    sleep 5
    foto "$fotos/uso-2-saudade.png"
    kill -0 "$programa" 2>/dev/null && ok "continua aberto depois da pesquisa" || falha "fechou sozinho"
else
    falha "a janela não apareceu"
fi
kill "$programa" 2>/dev/null || true
wait "$programa" 2>/dev/null || true
echo "--- mensagens do programa:"; cat "$fotos/saida.txt"

# 5. Wayland
if command -v weston >/dev/null; then
    for tipo in headless-backend.so headless; do  # nome antigo e nome novo da mesma opção
        weston --backend=$tipo --socket=wayland-teste >"$fotos/weston.txt" 2>&1 & abertos+=($!)
        sleep 3
        [ -S "$XDG_RUNTIME_DIR/wayland-teste" ] && break
    done
    if env -u DISPLAY WAYLAND_DISPLAY=wayland-teste QT_QPA_PLATFORM=wayland \
           timeout 120 "$pasta/Abonario" --smoke "caibo" --screenshot "$fotos/wayland"; then
        ok "pesquisa automática no Wayland"
    else
        falha "pesquisa automática no Wayland (código $?)"
    fi
fi

# 6. tirar o atalho
"$pasta/instalar.sh" --remover
[ ! -e "$atalho" ] && ok "atalho removido" || falha "o atalho continua no menu"

ls -la "$fotos"
echo "=== falhas: $falhas"
[ "$falhas" -eq 0 ]
