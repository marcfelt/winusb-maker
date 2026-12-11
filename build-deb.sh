#!/usr/bin/env bash
set -euo pipefail

APP_NAME="winusb-maker"
APP_VERSION="2.5.0"
ARCH="all"
PKG_DIR="build/${APP_NAME}_${APP_VERSION}_${ARCH}"
OUT_DEB="${APP_NAME}_${APP_VERSION}_${ARCH}.deb"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ ! -f "winusb_maker.py" ]]; then
    echo "Erro: winusb_maker.py não encontrado em $SCRIPT_DIR"
    exit 1
fi

echo "==> Limpando diretório de build anterior..."
rm -rf build "$OUT_DEB"

echo "==> Criando hierarquia FHS do pacote Debian..."
mkdir -p \
    "$PKG_DIR/DEBIAN" \
    "$PKG_DIR/usr/bin" \
    "$PKG_DIR/usr/share/$APP_NAME" \
    "$PKG_DIR/usr/share/applications" \
    "$PKG_DIR/usr/share/nemo/actions" \
    "$PKG_DIR/usr/share/icons/hicolor/256x256/apps" \
    "$PKG_DIR/usr/share/icons/hicolor/scalable/apps" \
    "$PKG_DIR/usr/share/doc/$APP_NAME"

echo "==> Copiando arquivos da aplicação..."
install -m 0755 winusb_maker.py "$PKG_DIR/usr/share/$APP_NAME/winusb_maker.py"
install -m 0644 winusb-maker.nemo_action "$PKG_DIR/usr/share/nemo/actions/winusb-maker.nemo_action"

if [[ -f "winusb-maker.png" ]]; then
    install -m 0644 winusb-maker.png "$PKG_DIR/usr/share/$APP_NAME/winusb-maker.png"
    install -m 0644 winusb-maker.png "$PKG_DIR/usr/share/icons/hicolor/256x256/apps/winusb-maker.png"
fi

if [[ -f "winusb-maker.svg" ]]; then
    install -m 0644 winusb-maker.svg "$PKG_DIR/usr/share/icons/hicolor/scalable/apps/winusb-maker.svg"
fi

if [[ -f "README.md" ]]; then
    install -m 0644 README.md "$PKG_DIR/usr/share/doc/$APP_NAME/README.md"
fi

echo "==> Gerando executável /usr/bin/$APP_NAME..."
cat > "$PKG_DIR/usr/bin/$APP_NAME" << 'EOF'
#!/usr/bin/env bash
exec python3 /usr/share/winusb-maker/winusb_maker.py "$@"
EOF
chmod 0755 "$PKG_DIR/usr/bin/$APP_NAME"

echo "==> Gerando lançador desktop..."
cat > "$PKG_DIR/usr/share/applications/$APP_NAME.desktop" << 'EOF'
[Desktop Entry]
Version=1.0
Type=Application
Name=WinUSB Maker
GenericName=Criador de Pendrive Bootável Windows
Comment=Crie pendrives bootáveis do Windows 10, 11 e Server em partição única
Exec=winusb-maker %f
Icon=winusb-maker
Terminal=false
Categories=System;Utility;
MimeType=application/x-cd-image;application/x-iso9660-image;
Keywords=windows;usb;boot;iso;uefi;gpt;mbr;
StartupWMClass=WinUSB Maker
EOF
chmod 0644 "$PKG_DIR/usr/share/applications/$APP_NAME.desktop"

INSTALLED_SIZE=$(du -sk "$PKG_DIR/usr" | awk '{print $1}')

echo "==> Gerando DEBIAN/control..."
cat > "$PKG_DIR/DEBIAN/control" << EOF
Package: $APP_NAME
Version: $APP_VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Installed-Size: $INSTALLED_SIZE
Depends: python3 (>= 3.8), python3-tk, parted, dosfstools, ntfs-3g, wimtools, exfatprogs, gdisk, zenity, pkexec | policykit-1
Maintainer: Marcelo Feltrin <contato@mfeltrin.com.br>
Homepage: https://github.com/marcfelt/winusb-maker
Description: Criador de pendrive bootável do Windows em partição única
 Aplicativo desktop para Linux Mint e derivados Ubuntu/Debian focado na
 criação de pendrives bootáveis do Windows 10, 11 e Server em partição
 única (GPT/MBR, FAT32/NTFS), com split automático de install.wim > 4 GB,
 bypass opcional de requisitos do Windows 11 / Conta Microsoft, injeção de
 drivers Intel RST/VMD e ferramenta rápida de limpeza do pendrive.
EOF

echo "==> Gerando scripts pós-instalação e pós-remoção..."
cat > "$PKG_DIR/DEBIAN/postinst" << 'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "$PKG_DIR/DEBIAN/postinst"

cat > "$PKG_DIR/DEBIAN/postrm" << 'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "$PKG_DIR/DEBIAN/postrm"

echo "==> Empacotando $OUT_DEB..."
dpkg-deb --build --root-owner-group "$PKG_DIR" "$OUT_DEB"

echo ""
echo "✔ Pacote gerado com sucesso: $SCRIPT_DIR/$OUT_DEB"
echo "  Para testar a instalação: sudo apt install ./$OUT_DEB"
