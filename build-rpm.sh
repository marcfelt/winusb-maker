#!/usr/bin/env bash
set -euo pipefail

APP_NAME="winusb-maker"
APP_VERSION="2.5.0"
RELEASE="1"
ARCH="noarch"
OUT_RPM="${APP_NAME}-${APP_VERSION}-${RELEASE}.${ARCH}.rpm"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ ! -f "winusb_maker.py" ]]; then
    echo "Erro: winusb_maker.py não encontrado em $SCRIPT_DIR"
    exit 1
fi

if ! command -v rpmbuild >/dev/null 2>&1; then
    echo "Erro: 'rpmbuild' não instalado. Instale com: sudo apt install rpm"
    exit 1
fi

RPM_TOP="$SCRIPT_DIR/build/rpmbuild"
rm -rf "$RPM_TOP" "$OUT_RPM"
mkdir -p "$RPM_TOP"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}

SRC_STAGE="$RPM_TOP/SOURCES/${APP_NAME}-${APP_VERSION}"
mkdir -p "$SRC_STAGE"

cp -f winusb_maker.py "$SRC_STAGE/"
cp -f winusb-maker.nemo_action "$SRC_STAGE/"
[[ -f "winusb-maker.png" ]] && cp -f winusb-maker.png "$SRC_STAGE/"
[[ -f "winusb-maker.svg" ]] && cp -f winusb-maker.svg "$SRC_STAGE/"
[[ -f "README.md" ]] && cp -f README.md "$SRC_STAGE/"

tar -czf "$RPM_TOP/SOURCES/${APP_NAME}-${APP_VERSION}.tar.gz" -C "$RPM_TOP/SOURCES" "${APP_NAME}-${APP_VERSION}"

cat > "$RPM_TOP/SPECS/${APP_NAME}.spec" << EOF
Name:           $APP_NAME
Version:        $APP_VERSION
Release:        $RELEASE%{?dist}
Summary:        Criador de pendrive bootável do Windows em partição única
License:        MIT
URL:            https://github.com/marcfelt/winusb-maker
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch

Requires:       python3 >= 3.8
Requires:       python3-tkinter
Requires:       parted
Requires:       dosfstools
Requires:       ntfs-3g
Requires:       wimlib-utils
Requires:       exfatprogs
Requires:       gdisk
Requires:       zenity
Requires:       polkit

%description
Aplicativo desktop para Linux focado na criação de pendrives bootáveis do
Windows 10, 11 e Server em partição única (GPT/MBR, FAT32/NTFS), com split
automático de install.wim > 4 GB, bypass opcional de requisitos do Windows 11
e Conta Microsoft, injeção de drivers Intel RST/VMD e limpeza rápida de USB.

%prep
%setup -q

%install
mkdir -p %{buildroot}%{_bindir}
mkdir -p %{buildroot}%{_datadir}/%{name}
mkdir -p %{buildroot}%{_datadir}/applications
mkdir -p %{buildroot}%{_datadir}/nemo/actions
mkdir -p %{buildroot}%{_datadir}/icons/hicolor/256x256/apps
mkdir -p %{buildroot}%{_datadir}/icons/hicolor/scalable/apps

install -m 0755 winusb_maker.py %{buildroot}%{_datadir}/%{name}/winusb_maker.py
install -m 0644 winusb-maker.nemo_action %{buildroot}%{_datadir}/nemo/actions/winusb-maker.nemo_action

if [ -f winusb-maker.png ]; then
    install -m 0644 winusb-maker.png %{buildroot}%{_datadir}/%{name}/winusb-maker.png
    install -m 0644 winusb-maker.png %{buildroot}%{_datadir}/icons/hicolor/256x256/apps/winusb-maker.png
fi

if [ -f winusb-maker.svg ]; then
    install -m 0644 winusb-maker.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/winusb-maker.svg
fi

cat > %{buildroot}%{_bindir}/%{name} << 'WRAPPER'
#!/usr/bin/env bash
exec python3 /usr/share/winusb-maker/winusb_maker.py "\$@"
WRAPPER
chmod 0755 %{buildroot}%{_bindir}/%{name}

cat > %{buildroot}%{_datadir}/applications/%{name}.desktop << 'DESKTOP'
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
DESKTOP
chmod 0644 %{buildroot}%{_datadir}/applications/%{name}.desktop

%files
%doc README.md
%{_bindir}/%{name}
%{_datadir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/nemo/actions/%{name}.nemo_action
%{_datadir}/icons/hicolor/256x256/apps/%{name}.png
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg

%post
/usr/bin/update-desktop-database -q %{_datadir}/applications 2>/dev/null || :
/usr/bin/gtk-update-icon-cache -q -t -f %{_datadir}/icons/hicolor 2>/dev/null || :

%postun
/usr/bin/update-desktop-database -q %{_datadir}/applications 2>/dev/null || :
/usr/bin/gtk-update-icon-cache -q -t -f %{_datadir}/icons/hicolor 2>/dev/null || :
EOF

echo "==> Compilando pacote RPM..."
rpmbuild --define "_topdir $RPM_TOP" -bb "$RPM_TOP/SPECS/${APP_NAME}.spec"

GENERATED_RPM=$(find "$RPM_TOP/RPMS" -name "*.rpm" | head -n 1)
cp -f "$GENERATED_RPM" "$SCRIPT_DIR/$OUT_RPM"

echo ""
echo "✔ Pacote RPM gerado com sucesso: $SCRIPT_DIR/$OUT_RPM"
