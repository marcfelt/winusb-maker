#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/Apps/winusb-maker"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor"
NEMO_ACTION_DIR="$HOME/.local/share/nemo/actions"

if [[ "${1:-}" == "--uninstall" ]]; then
    echo "==> Removendo instalação local do WinUSB Maker..."
    rm -f "$BIN_DIR/winusb-maker"
    rm -f "$DESKTOP_DIR/winusb-maker.desktop"
    rm -f "$ICON_DIR/256x256/apps/winusb-maker.png"
    rm -f "$ICON_DIR/scalable/apps/winusb-maker.svg"
    rm -f "$NEMO_ACTION_DIR/winusb-maker.nemo_action"
    update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
    echo "✔ WinUSB Maker removido do perfil do usuário."
    exit 0
fi

echo "==> Verificando dependências do sistema..."
MISSING_PKGS=()
for cmd_pkg in \
    "python3:python3" \
    "parted:parted" \
    "mkfs.vfat:dosfstools" \
    "mkfs.ntfs:ntfs-3g" \
    "wimlib-imagex:wimtools" \
    "mkfs.exfat:exfatprogs" "sgdisk:gdisk" \
    "zenity:zenity" \
    "pkexec:pkexec"; do
    cmd="${cmd_pkg%%:*}"
    pkg="${cmd_pkg##*:}"
    if ! command -v "$cmd" >/dev/null 2>&1; then
        MISSING_PKGS+=("$pkg")
    fi
done

if ! python3 -c "import tkinter" >/dev/null 2>&1; then
    MISSING_PKGS+=("python3-tk")
fi

if [[ ${#MISSING_PKGS[@]} -gt 0 ]]; then
    echo "Instalando pacotes ausentes: ${MISSING_PKGS[*]}"
    sudo apt update
    sudo apt install -y "${MISSING_PKGS[@]}"
fi

echo "==> Instalando WinUSB Maker em $APP_DIR..."
mkdir -p "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR/256x256/apps" "$ICON_DIR/scalable/apps" "$NEMO_ACTION_DIR"

if [[ "$SCRIPT_DIR" != "$APP_DIR" ]]; then
    cp -f "$SCRIPT_DIR/winusb_maker.py" "$APP_DIR/winusb_maker.py"
    [[ -f "$SCRIPT_DIR/winusb-maker.png" ]] && cp -f "$SCRIPT_DIR/winusb-maker.png" "$APP_DIR/winusb-maker.png"
    [[ -f "$SCRIPT_DIR/winusb-maker.svg" ]] && cp -f "$SCRIPT_DIR/winusb-maker.svg" "$APP_DIR/winusb-maker.svg"
    [[ -f "$SCRIPT_DIR/winusb-maker.nemo_action" ]] && cp -f "$SCRIPT_DIR/winusb-maker.nemo_action" "$APP_DIR/winusb-maker.nemo_action"
fi

chmod +x "$APP_DIR/winusb_maker.py"

cat > "$BIN_DIR/winusb-maker" << EOF
#!/usr/bin/env bash
exec python3 "$APP_DIR/winusb_maker.py" "\$@"
EOF
chmod +x "$BIN_DIR/winusb-maker"

[[ -f "$APP_DIR/winusb-maker.png" ]] && cp -f "$APP_DIR/winusb-maker.png" "$ICON_DIR/256x256/apps/winusb-maker.png"
[[ -f "$APP_DIR/winusb-maker.svg" ]] && cp -f "$APP_DIR/winusb-maker.svg" "$ICON_DIR/scalable/apps/winusb-maker.svg"

cat > "$DESKTOP_DIR/winusb-maker.desktop" << EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=WinUSB Maker
GenericName=Criador de Pendrive Bootável Windows
Comment=Crie pendrives bootáveis do Windows 10, 11 e Server em partição única
Exec=$BIN_DIR/winusb-maker %f
Icon=winusb-maker
Terminal=false
Categories=System;Utility;
MimeType=application/x-cd-image;application/x-iso9660-image;
StartupWMClass=WinUSB Maker
EOF

if [[ -f "$APP_DIR/winusb-maker.nemo_action" ]]; then
    cp -f "$APP_DIR/winusb-maker.nemo_action" "$NEMO_ACTION_DIR/winusb-maker.nemo_action"
fi

update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
gtk-update-icon-cache -f -t "$ICON_DIR" 2>/dev/null || true

echo "✔ Instalação concluída! Você já pode abrir o WinUSB Maker pelo menu ou clicar com o botão direito em uma ISO no Nemo."
