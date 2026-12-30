#!/bin/sh
# Põe o Abonário no menu de aplicativos deste usuário. Não pede senha de administrador.
#
#   ./instalar.sh             cria o atalho no menu
#   ./instalar.sh --remover   tira o atalho do menu
#
# Nada é copiado: o atalho aponta para esta pasta. Se ela mudar de lugar, rode de novo.
set -eu

pasta=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
menu="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
atalho="$menu/Abonario.desktop"

case "${1:-}" in
    "") ;;
    --remover)
        rm -f -- "$atalho"
        echo "Atalho removido do menu. O programa continua em: $pasta"
        exit 0 ;;
    *)
        echo "Uso: ./instalar.sh [--remover]" >&2
        exit 2 ;;
esac

if [ ! -f "$pasta/Abonario" ] || [ ! -f "$pasta/abonario.db" ]; then
    echo "Não achei o programa nesta pasta. Rode o instalar.sh de dentro da pasta extraída." >&2
    exit 1
fi

# estes sinais têm significado próprio no arquivo de atalho
case "$pasta" in
    *[\"\`\$\\%]*)
        echo "O caminho da pasta tem um destes sinais, que o atalho não aceita: \" \` \$ \\ %" >&2
        echo "Mude o nome da pasta e rode de novo: $pasta" >&2
        exit 1 ;;
esac

chmod +x "$pasta/Abonario"
mkdir -p "$menu"
cat > "$atalho" <<FIM
[Desktop Entry]
Type=Application
Version=1.0
Name=Abonário
GenericName=Dicionário
Comment=Dicionário da língua portuguesa com abonações
Exec="$pasta/Abonario"
Icon=$pasta/_internal/app/ui/abonario.png
Terminal=false
Categories=Office;Dictionary;
Keywords=dicionário;português;verbete;definição;abonação;Aulete;
StartupWMClass=Abonario
FIM

echo "Pronto: procure por Abonário no menu de aplicativos."
echo "O programa fica em: $pasta"
