#!/usr/bin/env python3
"""
WinUSB Maker v2.5.0
Interface clone fiel do balenaEtcher com validação pós-gravação (BOOTX64.EFI + BCD),
detecção automática de versão da ISO (Win 10/11/Server e install.wim/install.esd),
split local rápido, injeção automática de drivers Intel RST/VMD, limpeza rápida
de pendrive para uso comum, conversão instantânea GPT <-> MBR sem regravar a ISO,
I/O USB fluido sem bloqueio de pré-alocação e persistência de preferências.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, ttk

APP_VERSION = "2.5.0"
CONFIG_DIR = os.path.expanduser("~/.config/winusb-maker")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
DRIVERS_DIR = os.path.join(CONFIG_DIR, "drivers")

THEME = {
    "bg_main": "#2b303a",
    "bg_surface": "#353b48",
    "bg_input": "#404756",
    "bg_log": "#1e2229",
    "fg_text": "#ffffff",
    "fg_muted": "#9aa3b2",
    "fg_log": "#d8dee9",
    "accent": "#2297de",
    "accent_hover": "#1b82c2",
    "primary_btn": "#2ec27e",
    "primary_hover": "#26a269",
    "connector_off": "#464e5e",
    "connector_on": "#2297de",
    "border": "#464e5e",
}


def load_config() -> dict:
    try:
        if os.path.isfile(CONFIG_FILE):
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    return {}


def save_config(data: dict) -> None:
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def count_driver_infs(drivers_dir: str = DRIVERS_DIR) -> int:
    """Conta quantos arquivos .inf existem na pasta de drivers do usuário."""
    try:
        os.makedirs(drivers_dir, exist_ok=True)
        total = 0
        for _, _, files in os.walk(drivers_dir):
            for f in files:
                if f.lower().endswith(".inf"):
                    total += 1
        return total
    except Exception:
        return 0


def detect_windows_edition(iso_path: str) -> str:
    """Identifica rapidamente a versão do Windows pelo nome ou cabeçalho da ISO."""
    fname = os.path.basename(iso_path).lower()
    if any(k in fname for k in ("win11", "windows11", "windows_11", "w11")):
        return "Windows 11"
    if any(k in fname for k in ("win10", "windows10", "windows_10", "w10")):
        return "Windows 10"
    if "server" in fname:
        return "Windows Server"

    try:
        with open(iso_path, "rb") as f:
            f.seek(32768)
            pvd = f.read(2048).decode("ascii", errors="ignore").upper()
            if "WIN11" in pvd or "WINDOWS 11" in pvd:
                return "Windows 11"
            if "WIN10" in pvd or "WINDOWS 10" in pvd:
                return "Windows 10"
            if "SERVER" in pvd:
                return "Windows Server"
    except Exception:
        pass
    return "Windows ISO"


def build_autounattend(
    bypass_ms_account: bool,
    bypass_w11_hw: bool,
    inject_drivers: bool = False,
) -> str:
    cmds = []
    order = 1

    if bypass_w11_hw:
        for key in ["BypassTPMCheck", "BypassSecureBootCheck", "BypassRAMCheck", "BypassCPUCheck"]:
            cmds.append(
                f"""                <RunSynchronousCommand wcm:action="add">
                    <Order>{order}</Order>
                    <Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v {key} /t REG_DWORD /d 1 /f</Path>
                </RunSynchronousCommand>"""
            )
            order += 1

    if bypass_ms_account:
        cmds.append(
            f"""                <RunSynchronousCommand wcm:action="add">
                    <Order>{order}</Order>
                    <Path>reg add HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\OOBE /v BypassNRO /t REG_DWORD /d 1 /f</Path>
                </RunSynchronousCommand>"""
        )
        order += 1

    winpe_components = []
    if cmds:
        joined_cmds = "\n".join(cmds)
        winpe_components.append(
            f"""        <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
            <UserData>
                <AcceptEula>true</AcceptEula>
            </UserData>
            <RunSynchronous>
{joined_cmds}
            </RunSynchronous>
        </component>"""
        )

    if inject_drivers:
        winpe_components.append(
            """        <component name="Microsoft-Windows-PnpCustomizationsWinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
            <DriverPaths>
                <PathAndCredentials wcm:action="add" wcm:keyValue="1">
                    <Path>%configsetroot%\\$WinPEDriver$</Path>
                </PathAndCredentials>
            </DriverPaths>
        </component>"""
        )

    winpe_block = ""
    if winpe_components:
        joined_winpe = "\n".join(winpe_components)
        winpe_block = f"""    <settings pass="windowsPE">
{joined_winpe}
    </settings>"""

    oobe_block = ""
    if bypass_ms_account:
        oobe_block = """    <settings pass="oobeSystem">
        <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
            <OOBE>
                <HideEULAPage>true</HideEULAPage>
                <HideOnlineAccountScreens>true</HideOnlineAccountScreens>
                <HideWirelessSetupInOOBE>false</HideWirelessSetupInOOBE>
                <ProtectYourPC>3</ProtectYourPC>
            </OOBE>
        </component>
    </settings>"""

    return f"""<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend">
{winpe_block}
{oobe_block}
</unattend>
"""


WORKER_SCRIPT = r"""#!/usr/bin/env python3
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

CANCELLED = False


def handle_sigterm(signum, frame):
    global CANCELLED
    CANCELLED = True


signal.signal(signal.SIGTERM, handle_sigterm)
signal.signal(signal.SIGINT, handle_sigterm)


def run(cmd, check=True):
    print(f"[CMD] {' '.join(cmd)}", flush=True)
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"Falha ao executar {' '.join(cmd)}:\n{res.stdout}")
    return res.stdout


def unmount_device_partitions(dev: str):
    '''Desmonta todas as partições montadas do dispositivo alvo.'''
    lsblk = run(["lsblk", "-ln", "-o", "NAME", dev], check=False).splitlines()
    for part in lsblk:
        p = f"/dev/{part.strip()}"
        if p != dev:
            run(["umount", "-f", p], check=False)


def install_mbr_bootloader(dev: str, p1: str, fs_mode: str, mnt_usb: str):
    '''Grava o setor de boot Legacy BIOS (ms-sys ou GRUB chainloader para bootmgr).'''
    if shutil.which("ms-sys"):
        print("PROGRESS:80:Gravando setor de boot Windows (ms-sys)...:---", flush=True)
        run(["ms-sys", "-7", dev], check=False)
        run(["ms-sys", "-n", p1], check=False)
    elif shutil.which("grub-install"):
        print("PROGRESS:80:Gravando bootloader Legacy BIOS (GRUB)...:---", flush=True)
        run([
            "grub-install",
            "--target=i386-pc",
            f"--boot-directory={os.path.join(mnt_usb, 'boot')}",
            "--force",
            dev,
        ], check=False)
        grub_cfg_dir = os.path.join(mnt_usb, "boot", "grub")
        os.makedirs(grub_cfg_dir, exist_ok=True)
        mod = "fat" if fs_mode in ("vfat", "fat32") else "ntfs"
        with open(os.path.join(grub_cfg_dir, "grub.cfg"), "w") as gf:
            gf.write(
                f'insmod {mod}\n'
                'insmod search_label\n'
                'search --no-floppy --label WINDOWS --set=root\n'
                'ntldr /bootmgr\n'
                'boot\n'
            )


def convert_partition_table():
    '''Converte a tabela de partição (GPT <-> MBR) preservando os dados da partição 1.'''
    dev = sys.argv[2]
    target_scheme = sys.argv[3].lower()  # "mbr" ou "gpt"

    if not dev.startswith("/dev/") or len(dev) < 8:
        raise RuntimeError(f"Dispositivo inválido: {dev}")

    if not shutil.which("sgdisk"):
        raise RuntimeError(
            "O utilitário 'sgdisk' (pacote gdisk) não está instalado.\n"
            "Instale com: sudo apt install gdisk"
        )

    part_sep = "p" if dev[-1].isdigit() else ""
    p1 = f"{dev}{part_sep}1"

    if not os.path.exists(p1):
        raise RuntimeError(f"Partição {p1} não encontrada no dispositivo {dev}.")

    # Garante que existe apenas 1 partição no disco
    parts = [
        line.strip()
        for line in run(["lsblk", "-ln", "-o", "NAME,TYPE", dev], check=True).splitlines()
        if line.strip().endswith("part")
    ]
    if len(parts) != 1:
        raise RuntimeError(
            f"A conversão rápida exige exatamente 1 partição no pendrive (encontradas: {len(parts)}).\n"
            "Use a gravação completa para recriar o layout do zero."
        )

    fs_type = run(["blkid", "-o", "value", "-s", "TYPE", p1], check=False).strip().lower()
    if fs_type not in ("vfat", "ntfs"):
        raise RuntimeError(
            f"Sistema de arquivos não suportado para conversão ({fs_type or 'desconhecido'}).\n"
            "Apenas partições FAT32 ou NTFS do Windows podem ser convertidas."
        )

    print("PROGRESS:15:Desmontando partição do pendrive...:---", flush=True)
    unmount_device_partitions(dev)

    if target_scheme == "mbr":
        print("PROGRESS:40:Convertendo tabela GPT -> MBR sem apagar dados...:---", flush=True)
        # Converte partição 1 para MBR e remove cabeçalhos GPT secundários
        run(["sgdisk", "-m", "1", dev])
        # Ajusta tipo MBR: 0x0C (FAT32 LBA) ou 0x07 (NTFS)
        mbr_type = "0c" if fs_type == "vfat" else "07"
        run(["sfdisk", "--part-type", dev, "1", mbr_type], check=False)
        run(["parted", "-s", dev, "set", "1", "boot", "on"])
        run(["partprobe", dev], check=False)
        time.sleep(2)

        tmp_mnt = tempfile.mkdtemp(prefix="winusb_conv_")
        try:
            print("PROGRESS:65:Configurando bootloader Legacy BIOS (MBR)...:---", flush=True)
            if fs_type == "ntfs":
                res_ntfs3 = subprocess.run(["mount", "-t", "ntfs3", "-o", "noatime", p1, tmp_mnt], capture_output=True)
                if res_ntfs3.returncode != 0:
                    run(["mount", "-o", "noatime,big_writes", p1, tmp_mnt])
            else:
                run(["mount", "-o", "noatime", p1, tmp_mnt])

            if not os.path.isfile(os.path.join(tmp_mnt, "bootmgr")):
                raise RuntimeError("Arquivo 'bootmgr' não encontrado na raiz do pendrive para boot MBR.")

            install_mbr_bootloader(dev, p1, fs_type, tmp_mnt)
            run(["sync"])
        finally:
            run(["umount", "-f", tmp_mnt], check=False)
            shutil.rmtree(tmp_mnt, ignore_errors=True)

    elif target_scheme == "gpt":
        print("PROGRESS:40:Convertendo tabela MBR -> GPT sem apagar dados...:---", flush=True)
        run(["sgdisk", "-g", dev])
        if fs_type == "vfat":
            run(["sgdisk", "-t", "1:ef00", dev])
            run(["parted", "-s", dev, "set", "1", "esp", "on"])
            run(["parted", "-s", dev, "set", "1", "boot", "on"])
        else:
            run(["sgdisk", "-t", "1:0700", dev])
            run(["parted", "-s", dev, "set", "1", "msftdata", "on"])

        run(["partprobe", dev], check=False)
        time.sleep(2)

        tmp_mnt = tempfile.mkdtemp(prefix="winusb_conv_")
        try:
            print("PROGRESS:75:Validando arquivos de boot UEFI (BOOTX64.EFI + BCD)...:---", flush=True)
            if fs_type == "ntfs":
                res_ntfs3 = subprocess.run(["mount", "-t", "ntfs3", "-o", "noatime", p1, tmp_mnt], capture_output=True)
                if res_ntfs3.returncode != 0:
                    run(["mount", "-o", "noatime,big_writes", p1, tmp_mnt])
            else:
                run(["mount", "-o", "noatime", p1, tmp_mnt])

            efi_file = os.path.join(tmp_mnt, "EFI", "BOOT", "BOOTX64.EFI")
            bcd_file = os.path.join(tmp_mnt, "EFI", "Microsoft", "Boot", "BCD")
            if not os.path.isfile(efi_file) or not os.path.isfile(bcd_file):
                raise RuntimeError(
                    "Arquivos UEFI (BOOTX64.EFI ou BCD) ausentes neste pendrive.\n"
                    "Grave a ISO novamente em modo GPT."
                )
            run(["sync"])
        finally:
            run(["umount", "-f", tmp_mnt], check=False)
            shutil.rmtree(tmp_mnt, ignore_errors=True)
    else:
        raise RuntimeError(f"Esquema de destino inválido: {target_scheme}")

    print(f"PROGRESS:100:Tabela convertida para {target_scheme.upper()} sem perda de dados!:Concluído", flush=True)


def format_clean_usb():
    '''Limpa assinaturas de boot e formata o pendrive para uso comum (exFAT ou NTFS).'''
    dev = sys.argv[2]
    clean_fs = sys.argv[3].lower()

    if not dev.startswith("/dev/") or len(dev) < 8:
        raise RuntimeError(f"Dispositivo inválido: {dev}")

    if clean_fs == "exfat" and not shutil.which("mkfs.exfat"):
        raise RuntimeError(
            "O utilitário 'mkfs.exfat' não está instalado no sistema.\n"
            "Instale com: sudo apt install exfatprogs\n"
            "Ou selecione o formato NTFS na janela anterior."
        )

    print("PROGRESS:15:Desmontando partições existentes...:---", flush=True)
    unmount_device_partitions(dev)

    print("PROGRESS:35:Removendo assinaturas de boot e particionamento...:---", flush=True)
    run(["wipefs", "-a", dev])
    run(["parted", "-s", dev, "mklabel", "gpt"])

    if clean_fs == "exfat":
        run(["parted", "-s", dev, "mkpart", "PENDRIVE", "1MiB", "100%"])
    else:
        run(["parted", "-s", dev, "mkpart", "PENDRIVE", "ntfs", "1MiB", "100%"])
    run(["parted", "-s", dev, "set", "1", "msftdata", "on"])

    run(["partprobe", dev], check=False)
    time.sleep(2)

    part_sep = "p" if dev[-1].isdigit() else ""
    p1 = f"{dev}{part_sep}1"

    print(f"PROGRESS:70:Formatando partição limpa em {clean_fs.upper()}...:---", flush=True)
    if clean_fs == "exfat":
        run(["mkfs.exfat", "-n", "PENDRIVE", p1])
    else:
        run(["mkfs.ntfs", "-f", "-L", "PENDRIVE", p1])

    print("PROGRESS:92:Sincronizando tabelas no dispositivo (sync)...:---", flush=True)
    run(["sync"])
    print(f"PROGRESS:100:Pendrive limpo e formatado em {clean_fs.upper()} com sucesso!:Concluído", flush=True)


def find_image_file(base_dir: str):
    '''Localiza install.wim ou install.esd dentro de sources/.'''
    sources_dir = os.path.join(base_dir, "sources")
    if not os.path.isdir(sources_dir):
        return None, None
    for f in os.listdir(sources_dir):
        low = f.lower()
        if low in ("install.wim", "install.esd"):
            return os.path.join(sources_dir, f), os.path.join("sources", f)
    return None, None


def ensure_uefi_bootloader(mnt_iso: str, mnt_usb: str):
    '''Garante EFI/BOOT/BOOTX64.EFI e a estrutura completa EFI/Microsoft/Boot/BCD.'''
    efi_boot_dir = os.path.join(mnt_usb, "EFI", "BOOT")
    efi_ms_boot_dir = os.path.join(mnt_usb, "EFI", "Microsoft", "Boot")
    os.makedirs(efi_boot_dir, exist_ok=True)
    os.makedirs(efi_ms_boot_dir, exist_ok=True)

    for root, _, files in os.walk(mnt_iso):
        rel_root = os.path.relpath(root, mnt_iso).replace("\\", "/")
        low_root = rel_root.lower()

        if low_root.startswith("efi/microsoft/boot"):
            sub = rel_root[len("efi/microsoft/boot"):].lstrip("/")
            dst_dir = os.path.join(efi_ms_boot_dir, sub) if sub else efi_ms_boot_dir
            os.makedirs(dst_dir, exist_ok=True)
            for f in files:
                dst_name = "BCD" if f.lower() == "bcd" else f
                dst_fp = os.path.join(dst_dir, dst_name)
                if not os.path.exists(dst_fp):
                    shutil.copy2(os.path.join(root, f), dst_fp)

        elif low_root == "boot":
            dst_dir = os.path.join(mnt_usb, "boot")
            os.makedirs(dst_dir, exist_ok=True)
            for f in files:
                dst_name = "BCD" if f.lower() == "bcd" else f
                dst_fp = os.path.join(dst_dir, dst_name)
                if not os.path.exists(dst_fp):
                    shutil.copy2(os.path.join(root, f), dst_fp)

    target_bcd = os.path.join(efi_ms_boot_dir, "BCD")
    if not os.path.isfile(target_bcd):
        for candidate in (
            os.path.join(mnt_usb, "boot", "BCD"),
            os.path.join(mnt_usb, "boot", "bcd"),
        ):
            if os.path.isfile(candidate):
                shutil.copy2(candidate, target_bcd)
                print("[UEFI] Arquivo BCD restaurado em EFI/Microsoft/Boot/BCD", flush=True)
                break

    target_efi = os.path.join(efi_boot_dir, "BOOTX64.EFI")
    if os.path.isfile(target_efi) and os.path.getsize(target_efi) > 100000:
        return

    for root, _, files in os.walk(mnt_iso):
        for f in files:
            if f.lower() in ("bootx64.efi", "bootmgfw.efi"):
                shutil.copy2(os.path.join(root, f), target_efi)
                print(f"[UEFI] Bootloader copiado de {f} -> EFI/BOOT/BOOTX64.EFI", flush=True)
                return

    boot_wim = os.path.join(mnt_iso, "sources", "boot.wim")
    if os.path.isfile(boot_wim) and shutil.which("wimlib-imagex"):
        print("[UEFI] Extraindo bootmgfw.efi de boot.wim...", flush=True)
        run([
            "wimlib-imagex",
            "extract",
            boot_wim,
            "1",
            "/Windows/Boot/EFI/bootmgfw.efi",
            f"--dest-dir={efi_boot_dir}",
            "--no-acls",
        ], check=False)
        extracted = os.path.join(efi_boot_dir, "bootmgfw.efi")
        if os.path.isfile(extracted):
            os.replace(extracted, target_efi)
            print("[UEFI] Bootloader UEFI extraído e configurado com sucesso!", flush=True)


def validate_written_files(mnt_iso: str, mnt_usb: str, was_split: bool, inject_drivers: bool):
    '''Valida integridade básica de boot (BOOTX64.EFI + BCD) e tamanhos dos arquivos gravados.'''
    efi_file = os.path.join(mnt_usb, "EFI", "BOOT", "BOOTX64.EFI")
    if not os.path.isfile(efi_file) or os.path.getsize(efi_file) < 100000:
        raise RuntimeError("Falha na validação: bootloader UEFI (EFI/BOOT/BOOTX64.EFI) ausente ou inválido.")

    bcd_file = os.path.join(mnt_usb, "EFI", "Microsoft", "Boot", "BCD")
    if not os.path.isfile(bcd_file) or os.path.getsize(bcd_file) < 16384:
        raise RuntimeError("Falha na validação: banco de boot EFI/Microsoft/Boot/BCD ausente ou inválido.")

    boot_wim_iso = os.path.join(mnt_iso, "sources", "boot.wim")
    boot_wim_usb = os.path.join(mnt_usb, "sources", "boot.wim")
    if os.path.isfile(boot_wim_iso):
        if not os.path.isfile(boot_wim_usb) or os.path.getsize(boot_wim_iso) != os.path.getsize(boot_wim_usb):
            raise RuntimeError("Falha na validação: arquivo sources/boot.wim corrompido ou incompleto.")

    if was_split:
        swm1 = os.path.join(mnt_usb, "sources", "install.swm")
        if not os.path.isfile(swm1) or os.path.getsize(swm1) < 1024 * 1024:
            raise RuntimeError("Falha na validação: arquivos divididos install.swm não encontrados.")
    else:
        img_iso, img_rel = find_image_file(mnt_iso)
        if img_iso and img_rel:
            img_usb = os.path.join(mnt_usb, img_rel)
            if not os.path.isfile(img_usb) or os.path.getsize(img_iso) != os.path.getsize(img_usb):
                raise RuntimeError(f"Falha na validação: {img_rel} com tamanho divergente no pendrive.")

    if inject_drivers:
        drv_dir = os.path.join(mnt_usb, "$WinPEDriver$")
        if not os.path.isdir(drv_dir):
            raise RuntimeError("Falha na validação: pasta $WinPEDriver$ dos drivers não encontrada no pendrive.")

    print("[VALIDAÇÃO] Bootloader UEFI, BCD e imagens de instalação verificados com sucesso!", flush=True)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--format-clean":
        format_clean_usb()
        return

    if len(sys.argv) > 1 and sys.argv[1] == "--convert-pttable":
        convert_partition_table()
        return

    iso_path = sys.argv[1]
    dev = sys.argv[2]
    part_scheme = sys.argv[3].lower()
    fs_mode = sys.argv[4].lower()
    use_unattend = sys.argv[5] == "1"
    unattend_src = sys.argv[6] if len(sys.argv) > 6 else ""
    inject_drivers = (sys.argv[7] == "1") if len(sys.argv) > 7 else False
    drivers_src_dir = sys.argv[8] if len(sys.argv) > 8 else ""

    if not dev.startswith("/dev/") or len(dev) < 8:
        raise RuntimeError(f"Dispositivo inválido: {dev}")

    print("PROGRESS:4:Desmontando partições existentes...:---", flush=True)
    unmount_device_partitions(dev)

    if CANCELLED:
        raise InterruptedError("Operação cancelada pelo usuário.")

    print(f"PROGRESS:8:Criando partição única ({part_scheme.upper()} / {fs_mode.upper()})...:---", flush=True)
    run(["wipefs", "-a", dev])

    if part_scheme == "gpt":
        run(["parted", "-s", dev, "mklabel", "gpt"])
        if fs_mode == "fat32":
            run(["parted", "-s", dev, "mkpart", "WINDOWS", "fat32", "1MiB", "100%"])
            run(["parted", "-s", dev, "set", "1", "esp", "on"])
            run(["parted", "-s", dev, "set", "1", "boot", "on"])
        else:
            run(["parted", "-s", dev, "mkpart", "WINDOWS", "ntfs", "1MiB", "100%"])
            run(["parted", "-s", dev, "set", "1", "msftdata", "on"])
    else:
        run(["parted", "-s", dev, "mklabel", "msdos"])
        if fs_mode == "fat32":
            run(["parted", "-s", dev, "mkpart", "primary", "fat32", "1MiB", "100%"])
        else:
            run(["parted", "-s", dev, "mkpart", "primary", "ntfs", "1MiB", "100%"])
        run(["parted", "-s", dev, "set", "1", "boot", "on"])

    run(["partprobe", dev], check=False)
    time.sleep(2)

    part_sep = "p" if dev[-1].isdigit() else ""
    p1 = f"{dev}{part_sep}1"

    print(f"PROGRESS:14:Formatando partição única em {fs_mode.upper()}...:---", flush=True)
    if fs_mode == "fat32":
        run(["mkfs.vfat", "-F", "32", "-n", "WINDOWS", p1])
    else:
        run(["mkfs.ntfs", "-f", "-L", "WINDOWS", p1])

    tmp_base = tempfile.mkdtemp(prefix="winusb_")
    mnt_iso = os.path.join(tmp_base, "iso")
    mnt_usb = os.path.join(tmp_base, "usb")
    os.makedirs(mnt_iso)
    os.makedirs(mnt_usb)

    try:
        if CANCELLED:
            raise InterruptedError("Operação cancelada pelo usuário.")

        print("PROGRESS:18:Montando imagem ISO e pendrive...:---", flush=True)
        run(["mount", "-o", "loop,ro", iso_path, mnt_iso])
        if fs_mode == "ntfs":
            res_ntfs3 = subprocess.run(["mount", "-t", "ntfs3", "-o", "noatime", p1, mnt_usb], capture_output=True)
            if res_ntfs3.returncode != 0:
                run(["mount", "-o", "noatime,big_writes", p1, mnt_usb])
        else:
            run(["mount", "-o", "noatime", p1, mnt_usb])

        if use_unattend and unattend_src and os.path.exists(unattend_src):
            print("PROGRESS:20:Gravando configurações autônomas (autounattend.xml)...:---", flush=True)
            shutil.copy2(unattend_src, os.path.join(mnt_usb, "autounattend.xml"))

        img_src, img_rel = find_image_file(mnt_iso)
        is_wim = bool(img_src and img_src.lower().endswith(".wim"))
        over_4gb = bool(img_src and os.path.getsize(img_src) > (4 * 1024 * 1024 * 1024 - 1024))

        if fs_mode == "fat32" and over_4gb and not is_wim:
            raise RuntimeError(
                "Esta ISO usa install.esd com mais de 4 GB (não divisível em FAT32).\n"
                "Altere o formato para NTFS para gravar esta imagem."
            )

        need_split = fs_mode == "fat32" and is_wim and over_4gb

        if need_split and not shutil.which("wimlib-imagex"):
            raise RuntimeError(
                "O arquivo install.wim tem mais de 4 GB e o pacote 'wimtools' não está instalado.\n"
                "Instale com: sudo apt install wimtools"
            )

        print("PROGRESS:22:Preparando lista de arquivos da ISO...:Calculando...", flush=True)
        total_bytes = 0
        file_list = []
        for root, _, files in os.walk(mnt_iso):
            for f in files:
                fp = os.path.join(root, f)
                rel = os.path.relpath(fp, mnt_iso)
                if need_split and img_rel and rel.lower() == img_rel.lower():
                    continue
                sz = os.path.getsize(fp)
                total_bytes += sz
                file_list.append((fp, rel, sz))

        if inject_drivers and drivers_src_dir and os.path.isdir(drivers_src_dir):
            drv_count = 0
            for root, _, files in os.walk(drivers_src_dir):
                for f in files:
                    fp = os.path.join(root, f)
                    rel_sub = os.path.relpath(fp, drivers_src_dir)
                    rel_dst = os.path.join("$WinPEDriver$", rel_sub)
                    sz = os.path.getsize(fp)
                    total_bytes += sz
                    file_list.append((fp, rel_dst, sz))
                    drv_count += 1
            print(f"[DRIVERS] {drv_count} arquivo(s) preparados para injeção em $WinPEDriver$", flush=True)

        if need_split:
            if CANCELLED:
                raise InterruptedError("Operação cancelada pelo usuário.")
            print("PROGRESS:24:Dividindo install.wim no disco local (rápido)...:Aguarde", flush=True)
            local_swm_dir = os.path.join(tmp_base, "swm")
            os.makedirs(local_swm_dir, exist_ok=True)
            local_swm = os.path.join(local_swm_dir, "install.swm")
            run(["wimlib-imagex", "split", img_src, local_swm, "3800"])
            for swm_name in sorted(os.listdir(local_swm_dir)):
                swm_fp = os.path.join(local_swm_dir, swm_name)
                swm_sz = os.path.getsize(swm_fp)
                total_bytes += swm_sz
                file_list.append((swm_fp, os.path.join("sources", swm_name), swm_sz))

        copied_bytes = 0
        start_copy = time.time()
        last_update = 0.0
        min_copy_pct = 25.0
        max_copy_pct = 90.0
        chunk_size = 1024 * 1024

        for src_fp, rel_fp, sz in file_list:
            if CANCELLED:
                raise InterruptedError("Operação cancelada pelo usuário.")
            dst_fp = os.path.join(mnt_usb, rel_fp)
            os.makedirs(os.path.dirname(dst_fp), exist_ok=True)
            with open(src_fp, "rb") as fsrc, open(dst_fp, "wb") as fdst:
                while True:
                    if CANCELLED:
                        raise InterruptedError("Operação cancelada pelo usuário.")
                    buf = fsrc.read(chunk_size)
                    if not buf:
                        break
                    fdst.write(buf)
                    copied_bytes += len(buf)
                    now = time.time()
                    if total_bytes > 0 and (now - last_update) >= 0.25:
                        last_update = now
                        ratio = min(1.0, copied_bytes / total_bytes)
                        pct_float = min_copy_pct + (ratio * (max_copy_pct - min_copy_pct))
                        pct_int = int(pct_float)
                        elapsed = max(0.1, now - start_copy)
                        speed_mb = (copied_bytes / (1024 * 1024)) / elapsed
                        rem_bytes = max(0, total_bytes - copied_bytes)
                        eta_sec = int(rem_bytes / max(1, (copied_bytes / elapsed)))
                        mins, secs = divmod(eta_sec, 60)
                        stats = f"{pct_float:.1f}% • {speed_mb:.1f} MB/s • {mins:02d}:{secs:02d}"
                        print(f"PROGRESS:{pct_int}:Flashing ({pct_float:.1f}%)...:{stats}", flush=True)

        was_split = os.path.isfile(os.path.join(mnt_usb, "sources", "install.swm"))

        print("PROGRESS:91:Configurando bootloader UEFI e BCD (EFI/Microsoft/Boot)...:91.0%", flush=True)
        ensure_uefi_bootloader(mnt_iso, mnt_usb)

        if part_scheme == "mbr":
            install_mbr_bootloader(dev, p1, fs_mode, mnt_usb)

        print("PROGRESS:93:Finalizando escrita na memória flash (sync)...:Aguarde", flush=True)
        run(["sync"])

        print("PROGRESS:96:Validating: Verificando integridade dos arquivos...:Validando", flush=True)
        validate_written_files(mnt_iso, mnt_usb, was_split, inject_drivers)

    finally:
        print("PROGRESS:98:Desmontando volumes com segurança...:Limpando", flush=True)
        run(["umount", "-f", mnt_iso], check=False)
        run(["umount", "-f", mnt_usb], check=False)
        shutil.rmtree(tmp_base, ignore_errors=True)

    print("PROGRESS:100:Pendrive bootável criado e validado com sucesso!:Concluído", flush=True)


if __name__ == "__main__":
    try:
        main()
    except InterruptedError as ie:
        print(f"CANCELLED:{ie}", flush=True)
        sys.exit(2)
    except Exception as e:
        print(f"ERROR:{e}", flush=True)
        sys.exit(1)
"""


def draw_rounded_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, **kwargs):
    points = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


class PillButton(tk.Canvas):
    """Botão arredondado estilo balenaEtcher sem cursor de mão."""

    def __init__(
        self,
        parent,
        text: str,
        command,
        width: int = 165,
        height: int = 38,
        bg_parent: str = THEME["bg_main"],
        fill_color: str = THEME["accent"],
        hover_color: str = THEME["accent_hover"],
        text_color: str = "#ffffff",
        font=("Sans", 9, "bold"),
    ):
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=bg_parent,
            highlightthickness=0,
            bd=0,
        )
        self.command = command
        self.text = text
        self.btn_w = width
        self.btn_h = height
        self.fill_color = fill_color
        self.hover_color = hover_color
        self.text_color = text_color
        self.font = font
        self.enabled = True
        self.hovered = False

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_click)
        self.redraw()

    def set_style(
        self,
        bg_parent: str = None,
        fill_color: str = None,
        hover_color: str = None,
        text_color: str = None,
        text: str = None,
        enabled: bool = None,
    ):
        if bg_parent is not None:
            self.configure(bg=bg_parent)
        if fill_color is not None:
            self.fill_color = fill_color
        if hover_color is not None:
            self.hover_color = hover_color
        if text_color is not None:
            self.text_color = text_color
        if text is not None:
            self.text = text
        if enabled is not None:
            self.enabled = enabled
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.btn_w, self.btn_h
        r = h // 2
        col = self.hover_color if (self.hovered and self.enabled) else self.fill_color

        self.create_oval(1, 1, h - 1, h - 1, fill=col, outline="")
        self.create_oval(w - h + 1, 1, w - 1, h - 1, fill=col, outline="")
        self.create_rectangle(r, 1, w - r, h - 1, fill=col, outline="")
        self.create_text(
            w // 2,
            h // 2,
            text=self.text,
            fill=self.text_color,
            font=self.font,
        )

    def _on_enter(self, event):
        self.hovered = True
        self.redraw()

    def _on_leave(self, event):
        self.hovered = False
        self.redraw()

    def _on_click(self, event):
        if self.enabled and callable(self.command):
            self.command()


class ModernSelect(tk.Canvas):
    """Seletor dropdown moderno arredondado sem bordas quadradas do Tk."""

    def __init__(self, parent, variable: tk.StringVar, options: list, width: int = 120, height: int = 30):
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=THEME["bg_main"],
            highlightthickness=0,
            bd=0,
        )
        self.variable = variable
        self.options = options
        self.box_w = width
        self.box_h = height
        self.hovered = False
        self.enabled = True
        self.popup = None

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._toggle_menu)
        self.variable.trace_add("write", lambda *_: self.redraw())
        self.redraw()

    def set_enabled(self, enabled: bool):
        self.enabled = enabled
        if not enabled and self.popup:
            self._close_menu()
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.box_w, self.box_h
        fill = THEME["bg_input"] if (self.hovered and self.enabled) else THEME["bg_surface"]
        border = THEME["accent"] if (self.hovered and self.enabled) else THEME["border"]
        fg = THEME["fg_text"] if self.enabled else THEME["fg_muted"]

        draw_rounded_rect(self, 1, 1, w - 1, h - 1, r=10, fill=fill, outline=border, width=1)
        self.create_text(
            12,
            h // 2,
            text=self.variable.get(),
            fill=fg,
            font=("Sans", 8, "bold"),
            anchor="w",
        )
        self.create_text(
            w - 13,
            h // 2,
            text="▾",
            fill=THEME["fg_muted"],
            font=("Sans", 9),
        )

    def _on_enter(self, event):
        self.hovered = True
        self.redraw()

    def _on_leave(self, event):
        self.hovered = False
        self.redraw()

    def _toggle_menu(self, event):
        if not self.enabled:
            return
        if self.popup and self.popup.winfo_exists():
            self._close_menu()
            return

        self.popup = tk.Toplevel(self)
        self.popup.overrideredirect(True)
        self.popup.configure(bg=THEME["border"])

        inner = tk.Frame(self.popup, bg=THEME["bg_surface"], padx=3, pady=3)
        inner.pack(padx=1, pady=1)

        for opt in self.options:
            is_selected = opt == self.variable.get()
            lbl = tk.Label(
                inner,
                text=f"  {opt}",
                font=("Sans", 8, "bold" if is_selected else "normal"),
                bg=THEME["accent"] if is_selected else THEME["bg_surface"],
                fg="#ffffff" if is_selected else THEME["fg_text"],
                anchor="w",
                width=max(12, self.box_w // 7),
                pady=5,
            )
            lbl.pack(fill="x")
            lbl.bind(
                "<Enter>",
                lambda e, w=lbl, sel=is_selected: w.configure(
                    bg=THEME["accent"] if sel else THEME["bg_input"]
                ),
            )
            lbl.bind(
                "<Leave>",
                lambda e, w=lbl, sel=is_selected: w.configure(
                    bg=THEME["accent"] if sel else THEME["bg_surface"]
                ),
            )
            lbl.bind("<ButtonRelease-1>", lambda e, val=opt: self._select(val))

        self.update_idletasks()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.box_h + 3
        self.popup.geometry(f"+{x}+{y}")
        self.popup.bind("<FocusOut>", lambda e: self._close_menu())
        self.popup.focus_set()

    def _select(self, val):
        self.variable.set(val)
        self._close_menu()

    def _close_menu(self):
        if self.popup and self.popup.winfo_exists():
            self.popup.destroy()
        self.popup = None


class ModernCheckbox(tk.Canvas):
    """Checkbox moderno arredondado integrado ao tema escuro."""

    def __init__(self, parent, text: str, variable: tk.BooleanVar):
        self.text = text
        self.variable = variable
        self.enabled = True
        self.hovered = False

        w = max(210, len(text) * 6 + 34)
        h = 24
        super().__init__(
            parent,
            width=w,
            height=h,
            bg=THEME["bg_main"],
            highlightthickness=0,
            bd=0,
        )
        self.box_w = w
        self.box_h = h

        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._toggle)
        self.variable.trace_add("write", lambda *_: self.redraw())
        self.redraw()

    def set_text(self, new_text: str):
        self.text = new_text
        w = max(210, len(new_text) * 6 + 34)
        self.box_w = w
        self.configure(width=w)
        self.redraw()

    def set_enabled(self, enabled: bool):
        self.enabled = enabled
        self.redraw()

    def _set_hover(self, state: bool):
        self.hovered = state
        self.redraw()

    def _toggle(self, event):
        if self.enabled:
            self.variable.set(not self.variable.get())

    def redraw(self):
        self.delete("all")
        checked = self.variable.get()
        cy = self.box_h // 2

        if checked:
            box_fill = THEME["accent"] if self.enabled else THEME["bg_input"]
            box_outline = box_fill
        else:
            box_fill = THEME["bg_input"] if self.hovered and self.enabled else THEME["bg_surface"]
            box_outline = THEME["accent"] if (self.hovered and self.enabled) else THEME["border"]

        draw_rounded_rect(self, 2, cy - 8, 18, cy + 8, r=5, fill=box_fill, outline=box_outline, width=1)

        if checked:
            self.create_line(
                6, cy, 9, cy + 3, 14, cy - 3,
                fill="#ffffff" if self.enabled else THEME["fg_muted"],
                width=2,
                capstyle="round",
                joinstyle="round",
            )

        self.create_text(
            26,
            cy,
            text=self.text,
            fill=THEME["fg_text"] if self.enabled else THEME["fg_muted"],
            font=("Sans", 8),
            anchor="w",
        )


class CustomDialog(tk.Toplevel):
    """Modal moderno integrado ao tema do aplicativo."""

    KIND_STYLES = {
        "warning": ("⚠", "#f59e0b", "#d97706"),
        "danger": ("⚠", "#dc2626", "#b91c1c"),
        "info": ("ℹ", "#2297de", "#1b82c2"),
        "success": ("✔", "#2ec27e", "#26a269"),
        "error": ("✖", "#dc2626", "#b91c1c"),
    }

    def __init__(
        self,
        parent,
        title: str,
        headline: str,
        message: str,
        kind: str = "info",
        confirm_mode: bool = False,
        confirm_text: str = "Confirmar",
        cancel_text: str = "Cancelar",
    ):
        super().__init__(parent)
        self.result = False
        icon_char, accent_color, accent_hover = self.KIND_STYLES.get(
            kind, self.KIND_STYLES["info"]
        )

        self.title(title)
        self.configure(bg=THEME["bg_main"])
        self.resizable(False, False)
        self.transient(parent)

        top_strip = tk.Frame(self, bg=accent_color, height=4)
        top_strip.pack(fill="x")

        body = tk.Frame(self, bg=THEME["bg_main"], padx=22, pady=18)
        body.pack(fill="both", expand=True)

        header_row = tk.Frame(body, bg=THEME["bg_main"])
        header_row.pack(fill="x", pady=(0, 10))

        tk.Label(
            header_row,
            text=icon_char,
            font=("Sans", 13, "bold"),
            bg=accent_color,
            fg="white",
            width=2,
            pady=2,
        ).pack(side="left", padx=(0, 10))

        tk.Label(
            header_row,
            text=headline,
            font=("Sans", 11, "bold"),
            bg=THEME["bg_main"],
            fg=THEME["fg_text"],
            justify="left",
            wraplength=340,
        ).pack(side="left", fill="x")

        msg_box = tk.Frame(
            body,
            bg=THEME["bg_surface"],
            highlightbackground=THEME["border"],
            highlightthickness=1,
            padx=14,
            pady=12,
        )
        msg_box.pack(fill="x", pady=(0, 16))

        tk.Label(
            msg_box,
            text=message,
            font=("Sans", 9),
            bg=THEME["bg_surface"],
            fg=THEME["fg_text"],
            justify="left",
            wraplength=360,
        ).pack(anchor="w")

        btn_row = tk.Frame(body, bg=THEME["bg_main"])
        btn_row.pack(fill="x")

        if confirm_mode:
            btn_ok = PillButton(
                btn_row,
                text=confirm_text,
                command=self._on_ok,
                width=145,
                height=34,
                bg_parent=THEME["bg_main"],
                fill_color=accent_color,
                hover_color=accent_hover,
            )
            btn_ok.pack(side="right")

            btn_cancel = PillButton(
                btn_row,
                text=cancel_text,
                command=self._on_cancel,
                width=115,
                height=34,
                bg_parent=THEME["bg_main"],
                fill_color=THEME["bg_input"],
                hover_color=THEME["border"],
                text_color=THEME["fg_text"],
                font=("Sans", 9),
            )
            btn_cancel.pack(side="right", padx=(0, 10))
        else:
            btn_ok = PillButton(
                btn_row,
                text="OK",
                command=self._on_ok,
                width=110,
                height=34,
                bg_parent=THEME["bg_main"],
                fill_color=accent_color,
                hover_color=accent_hover,
            )
            btn_ok.pack(side="right")

        self.bind("<Return>", lambda e: self._on_ok())
        self.bind("<Escape>", lambda e: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self.update_idletasks()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        dw = self.winfo_reqwidth()
        dh = self.winfo_reqheight()
        x = px + max(0, (pw - dw) // 2)
        y = py + max(0, (ph - dh) // 2)
        self.geometry(f"+{x}+{y}")

        self.grab_set()
        self.wait_window()

    def _on_ok(self):
        self.result = True
        self.destroy()

    def _on_cancel(self):
        self.result = False
        self.destroy()


class TargetSelectDialog(tk.Toplevel):
    """Modal estilo balenaEtcher para selecionar, converter GPT/MBR ou limpar o pendrive USB."""

    def __init__(self, parent, devices: list, current_path: str, on_refresh):
        super().__init__(parent)
        self.selected_device = None
        self.clean_request = None
        self.convert_request = None
        self.devices = devices
        self.on_refresh = on_refresh
        self.radio_var = tk.StringVar(value=current_path)
        self.clean_fs_var = tk.StringVar(value="exFAT")

        self.title("Selecionar Destino")
        self.configure(bg=THEME["bg_main"])
        self.resizable(False, False)
        self.transient(parent)

        body = tk.Frame(self, bg=THEME["bg_main"], padx=22, pady=18)
        body.pack(fill="both", expand=True)

        top_row = tk.Frame(body, bg=THEME["bg_main"])
        top_row.pack(fill="x", pady=(0, 12))

        tk.Label(
            top_row,
            text="Selecione o dispositivo USB",
            font=("Sans", 11, "bold"),
            bg=THEME["bg_main"],
            fg=THEME["fg_text"],
        ).pack(side="left")

        btn_ref = PillButton(
            top_row,
            text="Atualizar",
            command=self._refresh_list,
            width=90,
            height=28,
            bg_parent=THEME["bg_main"],
            fill_color=THEME["bg_input"],
            hover_color=THEME["border"],
            text_color=THEME["fg_text"],
            font=("Sans", 8, "bold"),
        )
        btn_ref.pack(side="right")

        self.list_frame = tk.Frame(body, bg=THEME["bg_main"])
        self.list_frame.pack(fill="x", pady=(0, 16))
        self._render_items()

        footer = tk.Frame(body, bg=THEME["bg_main"])
        footer.pack(fill="x")

        # Ferramentas rápidas à esquerda: Limpar USB e Converter GPT <-> MBR
        tools_box = tk.Frame(footer, bg=THEME["bg_main"])
        tools_box.pack(side="left")

        self.clean_select = ModernSelect(
            tools_box,
            variable=self.clean_fs_var,
            options=["exFAT", "NTFS"],
            width=74,
            height=32,
        )
        self.clean_select.pack(side="left", padx=(0, 5))

        self.btn_clean = PillButton(
            tools_box,
            text="Limpar USB",
            command=self._trigger_clean,
            width=94,
            height=34,
            bg_parent=THEME["bg_main"],
            fill_color="#d97706",
            hover_color="#b45309",
            text_color="#ffffff",
            font=("Sans", 8, "bold"),
        )
        self.btn_clean.pack(side="left", padx=(0, 8))

        self.btn_convert = PillButton(
            tools_box,
            text="GPT ↔ MBR",
            command=self._trigger_convert,
            width=96,
            height=34,
            bg_parent=THEME["bg_main"],
            fill_color=THEME["bg_surface"],
            hover_color=THEME["bg_input"],
            text_color=THEME["fg_text"],
            font=("Sans", 8, "bold"),
        )
        self.btn_convert.pack(side="left")

        # Botões principais à direita
        btn_ok = PillButton(
            footer,
            text="Selecionar",
            command=self._confirm,
            width=105,
            height=34,
            bg_parent=THEME["bg_main"],
            fill_color=THEME["accent"],
            hover_color=THEME["accent_hover"],
        )
        btn_ok.pack(side="right")

        btn_cancel = PillButton(
            footer,
            text="Cancelar",
            command=self.destroy,
            width=88,
            height=34,
            bg_parent=THEME["bg_main"],
            fill_color=THEME["bg_input"],
            hover_color=THEME["border"],
            text_color=THEME["fg_text"],
            font=("Sans", 9),
        )
        btn_cancel.pack(side="right", padx=(0, 6))

        self._update_convert_button()

        self.bind("<Return>", lambda e: self._confirm())
        self.bind("<Escape>", lambda e: self.destroy())

        self.update_idletasks()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        dw = max(555, self.winfo_reqwidth())
        dh = self.winfo_reqheight()
        x = px + max(0, (pw - dw) // 2)
        y = py + max(0, (ph - dh) // 2)
        self.geometry(f"{dw}x{dh}+{x}+{y}")

        self.grab_set()
        self.wait_window()

    def _refresh_list(self):
        self.devices = self.on_refresh()
        if self.devices and not any(d["path"] == self.radio_var.get() for d in self.devices):
            self.radio_var.set(self.devices[0]["path"])
        self._render_items()
        self._update_convert_button()

    def _update_convert_button(self):
        dev = self._get_chosen_device()
        if not dev:
            self.btn_convert.set_style(text="GPT ↔ MBR", enabled=False)
            return
        pt = (dev.get("pttype") or "").lower()
        if pt == "gpt":
            self.btn_convert.set_style(text="GPT → MBR", enabled=True)
        elif pt in ("dos", "msdos", "mbr"):
            self.btn_convert.set_style(text="MBR → GPT", enabled=True)
        else:
            self.btn_convert.set_style(text="GPT ↔ MBR", enabled=False)

    def _render_items(self):
        for w in self.list_frame.winfo_children():
            w.destroy()

        if not self.devices:
            empty = tk.Frame(
                self.list_frame,
                bg=THEME["bg_surface"],
                highlightbackground=THEME["border"],
                highlightthickness=1,
                padx=16,
                pady=18,
            )
            empty.pack(fill="x")
            tk.Label(
                empty,
                text="Nenhum pendrive USB encontrado.\nConecte o dispositivo e clique em Atualizar.",
                font=("Sans", 9),
                bg=THEME["bg_surface"],
                fg=THEME["fg_muted"],
            ).pack()
            return

        if not self.radio_var.get():
            self.radio_var.set(self.devices[0]["path"])

        for dev in self.devices:
            row = tk.Frame(
                self.list_frame,
                bg=THEME["bg_surface"],
                highlightbackground=THEME["border"],
                highlightthickness=1,
                padx=12,
                pady=10,
            )
            row.pack(fill="x", pady=4)

            rb = tk.Radiobutton(
                row,
                text=f"  {dev['model']}  ({dev['size']})",
                variable=self.radio_var,
                value=dev["path"],
                command=self._update_convert_button,
                bg=THEME["bg_surface"],
                fg=THEME["fg_text"],
                selectcolor=THEME["bg_input"],
                activebackground=THEME["bg_surface"],
                activeforeground=THEME["fg_text"],
                font=("Sans", 9, "bold"),
            )
            rb.pack(side="left")

            pt_label = (dev.get("pttype") or "").upper()
            if pt_label == "DOS":
                pt_label = "MBR"
            badge_text = f"{dev['path']} • {pt_label}" if pt_label else dev["path"]

            tk.Label(
                row,
                text=badge_text,
                font=("Monospace", 8, "bold"),
                bg=THEME["bg_input"],
                fg=THEME["fg_muted"],
                padx=8,
                pady=2,
            ).pack(side="right")

    def _get_chosen_device(self):
        chosen = self.radio_var.get()
        for dev in self.devices:
            if dev["path"] == chosen:
                return dev
        return None

    def _trigger_clean(self):
        dev = self._get_chosen_device()
        if not dev:
            return
        self.clean_request = (dev, self.clean_fs_var.get().lower())
        self.destroy()

    def _trigger_convert(self):
        dev = self._get_chosen_device()
        if not dev:
            return
        pt = (dev.get("pttype") or "").lower()
        target_scheme = "mbr" if pt == "gpt" else "gpt"
        self.convert_request = (dev, target_scheme)
        self.destroy()

    def _confirm(self):
        self.selected_device = self._get_chosen_device()
        self.destroy()


class WinUSBMakerApp:
    FS_OPTIONS = {
        "FAT32 (UEFI Padrão)": "fat32",
        "NTFS": "ntfs",
    }

    def __init__(self, root, initial_iso: str = ""):
        self.root = root
        self.root.title("WinUSB Maker")
        self.root.configure(bg=THEME["bg_main"])
        self.root.resizable(False, False)

        os.makedirs(DRIVERS_DIR, exist_ok=True)
        self.config = load_config()
        saved_scheme = self.config.get("scheme", "GPT")
        if saved_scheme not in ("GPT", "MBR"):
            saved_scheme = "GPT"

        saved_fs = self.config.get("fs_display", "FAT32 (UEFI Padrão)")
        if saved_fs not in self.FS_OPTIONS:
            saved_fs = "FAT32 (UEFI Padrão)"

        self.iso_path = tk.StringVar()
        self.iso_title_var = tk.StringVar(value="Flash from file")
        self.iso_sub_var = tk.StringVar(value="Selecione uma ISO Windows")

        self.selected_dev = None
        self.usb_title_var = tk.StringVar(value="Select target")
        self.usb_sub_var = tk.StringVar(value="Nenhum USB selecionado")

        self.partition_scheme = tk.StringVar(value=saved_scheme)
        self.fs_display = tk.StringVar(value=saved_fs)
        self.bypass_ms_account = tk.BooleanVar(value=bool(self.config.get("bypass_ms", True)))
        self.bypass_win11_hw = tk.BooleanVar(value=bool(self.config.get("bypass_w11", True)))
        self.inject_drivers = tk.BooleanVar(value=bool(self.config.get("inject_drivers", False)))

        self.status_var = tk.StringVar(value="Preparando...")
        self.stats_var = tk.StringVar(value="0%")

        self.is_running = False
        self.cancel_requested = False
        self.worker_pid_file = None
        self.log_visible = False

        self.style = ttk.Style()
        self.style.theme_use("clam")
        self.style.configure(
            "Etcher.Horizontal.TProgressbar",
            troughcolor=THEME["bg_surface"],
            background=THEME["primary_btn"],
            bordercolor=THEME["bg_main"],
            lightcolor=THEME["primary_btn"],
            darkcolor=THEME["primary_hover"],
            thickness=18,
        )

        self.set_window_icon()
        self.build_ui()
        self.refresh_driver_label()
        self.bind_persistence()
        self.scan_usb_devices(auto_select=True)

        if initial_iso and os.path.isfile(initial_iso):
            self.load_iso_file(initial_iso)

        self.resize_window()

    def bind_persistence(self):
        self.partition_scheme.trace_add("write", lambda *_: self.save_preferences())
        self.fs_display.trace_add("write", lambda *_: self.save_preferences())
        self.bypass_ms_account.trace_add("write", lambda *_: self.save_preferences())
        self.bypass_win11_hw.trace_add("write", lambda *_: self.save_preferences())
        self.inject_drivers.trace_add("write", lambda *_: self.on_toggle_drivers())

    def on_toggle_drivers(self):
        if self.inject_drivers.get():
            inf_count = count_driver_infs(DRIVERS_DIR)
            if inf_count == 0:
                self.inject_drivers.set(False)
                self.show_alert(
                    "Nenhum Driver Encontrado",
                    "Pasta de drivers vazia",
                    f"Coloque os arquivos extraídos do driver (.inf, .sys, .cat) em:\n{DRIVERS_DIR}\n\n"
                    "Depois marque esta opção novamente para injetar no pendrive.",
                    kind="info",
                )
                return
        self.refresh_driver_label()
        self.save_preferences()

    def refresh_driver_label(self):
        inf_count = count_driver_infs(DRIVERS_DIR)
        if inf_count > 0:
            self.chk_inject_drivers.set_text(
                f"Injetar drivers de armazenamento (Intel RST/VMD • {inf_count} .inf)"
            )
        else:
            self.chk_inject_drivers.set_text(
                "Injetar drivers de armazenamento (Intel RST/VMD • 0 .inf)"
            )

    def save_preferences(self):
        self.config["scheme"] = self.partition_scheme.get()
        self.config["fs_display"] = self.fs_display.get()
        self.config["bypass_ms"] = self.bypass_ms_account.get()
        self.config["bypass_w11"] = self.bypass_win11_hw.get()
        self.config["inject_drivers"] = self.inject_drivers.get()
        save_config(self.config)

    def resize_window(self):
        self.root.update_idletasks()
        w = 740
        h = self.root.winfo_reqheight()
        self.root.geometry(f"{w}x{h}")

    def set_window_icon(self):
        icon_png = os.path.join(os.path.dirname(os.path.abspath(__file__)), "winusb-maker.png")
        if os.path.exists(icon_png):
            try:
                img = tk.PhotoImage(file=icon_png)
                self.root.iconphoto(True, img)
            except Exception:
                pass

    def show_alert(self, title, headline, message, kind="info"):
        CustomDialog(
            self.root,
            title=title,
            headline=headline,
            message=message,
            kind=kind,
            confirm_mode=False,
        )

    def show_confirm(self, title, headline, message, kind="warning", confirm_text="Confirmar", cancel_text="Cancelar") -> bool:
        dlg = CustomDialog(
            self.root,
            title=title,
            headline=headline,
            message=message,
            kind=kind,
            confirm_mode=True,
            confirm_text=confirm_text,
            cancel_text=cancel_text,
        )
        return dlg.result

    def toggle_log(self):
        self.log_visible = not self.log_visible
        if self.log_visible:
            self.btn_toggle_log.set_style(text="▾ Ocultar log")
            self.txt_log.pack(fill="x", pady=(8, 0))
        else:
            self.btn_toggle_log.set_style(text="▸ Log técnico")
            self.txt_log.pack_forget()
        self.resize_window()

    def draw_etcher_stage(self):
        c = self.stage_canvas
        c.delete("all")

        has_iso = bool(self.iso_path.get().strip() and os.path.isfile(self.iso_path.get().strip()))
        has_usb = self.selected_dev is not None
        ready = has_iso and has_usb

        x1, x2, x3 = 125, 350, 575
        cy = 52
        r = 34

        line1_col = THEME["connector_on"] if has_iso else THEME["connector_off"]
        line2_col = THEME["connector_on"] if ready else THEME["connector_off"]
        c.create_line(x1 + r + 12, cy, x2 - r - 12, cy, fill=line1_col, width=3)
        c.create_line(x2 + r + 12, cy, x3 - r - 12, cy, fill=line2_col, width=3)

        c1_bg = THEME["accent"] if has_iso else THEME["bg_surface"]
        c1_fg = "#ffffff" if has_iso else THEME["fg_muted"]
        c.create_oval(x1 - r, cy - r, x1 + r, cy + r, fill=c1_bg, outline=THEME["border"], width=1)
        c.create_polygon(
            x1 - 11, cy - 15,
            x1 + 4, cy - 15,
            x1 + 12, cy - 7,
            x1 + 12, cy + 15,
            x1 - 11, cy + 15,
            fill="", outline=c1_fg, width=2,
        )
        c.create_text(x1, cy + 3, text="ISO", fill=c1_fg, font=("Sans", 7, "bold"))

        c2_bg = THEME["accent"] if has_usb else THEME["bg_surface"]
        c2_fg = "#ffffff" if has_usb else THEME["fg_muted"]
        c.create_oval(x2 - r, cy - r, x2 + r, cy + r, fill=c2_bg, outline=THEME["border"], width=1)
        c.create_rectangle(x2 - 7, cy - 16, x2 + 7, cy - 8, fill="", outline=c2_fg, width=2)
        c.create_rectangle(x2 - 11, cy - 8, x2 + 11, cy + 15, fill="", outline=c2_fg, width=2)
        c.create_line(x2 - 3, cy - 13, x2 - 3, cy - 10, fill=c2_fg, width=2)
        c.create_line(x2 + 3, cy - 13, x2 + 3, cy - 10, fill=c2_fg, width=2)

        c3_bg = THEME["primary_btn"] if ready else THEME["bg_surface"]
        c3_fg = "#ffffff" if ready else THEME["fg_muted"]
        c.create_oval(x3 - r, cy - r, x3 + r, cy + r, fill=c3_bg, outline=THEME["border"], width=1)
        bolt = [
            x3 + 2, cy - 16,
            x3 - 10, cy + 2,
            x3 - 1, cy + 2,
            x3 - 3, cy + 16,
            x3 + 10, cy - 2,
            x3 + 1, cy - 2,
        ]
        c.create_polygon(bolt, fill=c3_fg, outline="")

        self.btn_iso.set_style(
            fill_color=THEME["bg_surface"] if has_iso else THEME["accent"],
            hover_color=THEME["bg_input"] if has_iso else THEME["accent_hover"],
            text_color=THEME["fg_text"] if has_iso else "#ffffff",
            text="Alterar ISO" if has_iso else "Flash from file",
        )

        self.btn_usb.set_style(
            fill_color=THEME["bg_surface"] if has_usb else THEME["accent"],
            hover_color=THEME["bg_input"] if has_usb else THEME["accent_hover"],
            text_color=THEME["fg_text"] if has_usb else "#ffffff",
            text="Alterar USB" if has_usb else "Select target",
        )

        self.btn_flash.set_style(
            fill_color=THEME["primary_btn"] if ready else THEME["bg_surface"],
            hover_color=THEME["primary_hover"] if ready else THEME["bg_surface"],
            text_color="#ffffff" if ready else THEME["fg_muted"],
            text="Flash!",
            enabled=ready,
        )

    def build_ui(self):
        header = tk.Frame(self.root, bg=THEME["bg_main"], pady=14, padx=24)
        header.pack(fill="x")

        brand_box = tk.Frame(header, bg=THEME["bg_main"])
        brand_box.pack(side="left")

        tk.Label(
            brand_box,
            text="❖",
            font=("Sans", 15, "bold"),
            bg=THEME["bg_main"],
            fg=THEME["primary_btn"],
        ).pack(side="left", padx=(0, 6))

        tk.Label(
            brand_box,
            text="WinUSB",
            font=("Sans", 14, "bold"),
            bg=THEME["bg_main"],
            fg=THEME["fg_text"],
        ).pack(side="left")

        tk.Label(
            brand_box,
            text="Maker",
            font=("Sans", 14),
            bg=THEME["bg_main"],
            fg=THEME["fg_muted"],
        ).pack(side="left")

        tk.Label(
            header,
            text=f"v{APP_VERSION}",
            font=("Sans", 8, "bold"),
            bg=THEME["bg_surface"],
            fg=THEME["fg_muted"],
            padx=8,
            pady=2,
        ).pack(side="right")

        center_container = tk.Frame(self.root, bg=THEME["bg_main"], padx=20)
        center_container.pack(fill="x", pady=(6, 10))

        self.flow_view = tk.Frame(center_container, bg=THEME["bg_main"])
        self.flow_view.pack(fill="x")

        self.stage_canvas = tk.Canvas(
            self.flow_view,
            width=700,
            height=96,
            bg=THEME["bg_main"],
            highlightthickness=0,
            bd=0,
        )
        self.stage_canvas.pack()

        cols_frame = tk.Frame(self.flow_view, bg=THEME["bg_main"])
        cols_frame.pack(fill="x")
        cols_frame.columnconfigure(0, weight=1, uniform="col")
        cols_frame.columnconfigure(1, weight=1, uniform="col")
        cols_frame.columnconfigure(2, weight=1, uniform="col")

        col1 = tk.Frame(cols_frame, bg=THEME["bg_main"])
        col1.grid(row=0, column=0)

        tk.Label(col1, textvariable=self.iso_title_var, font=("Sans", 10, "bold"), bg=THEME["bg_main"], fg=THEME["fg_text"]).pack()
        tk.Label(col1, textvariable=self.iso_sub_var, font=("Sans", 8), bg=THEME["bg_main"], fg=THEME["fg_muted"]).pack(pady=(2, 10))
        self.btn_iso = PillButton(col1, text="Flash from file", command=self.select_iso, width=155, height=36)
        self.btn_iso.pack()

        col2 = tk.Frame(cols_frame, bg=THEME["bg_main"])
        col2.grid(row=0, column=1)

        tk.Label(col2, textvariable=self.usb_title_var, font=("Sans", 10, "bold"), bg=THEME["bg_main"], fg=THEME["fg_text"]).pack()
        tk.Label(col2, textvariable=self.usb_sub_var, font=("Sans", 8), bg=THEME["bg_main"], fg=THEME["fg_muted"]).pack(pady=(2, 10))
        self.btn_usb = PillButton(col2, text="Select target", command=self.open_target_modal, width=155, height=36)
        self.btn_usb.pack()

        col3 = tk.Frame(cols_frame, bg=THEME["bg_main"])
        col3.grid(row=0, column=2)

        tk.Label(col3, text="Ready to flash", font=("Sans", 10, "bold"), bg=THEME["bg_main"], fg=THEME["fg_text"]).pack()
        tk.Label(col3, text="Partição única", font=("Sans", 8), bg=THEME["bg_main"], fg=THEME["fg_muted"]).pack(pady=(2, 10))
        self.btn_flash = PillButton(col3, text="Flash!", command=self.start_creation, width=155, height=36)
        self.btn_flash.pack()

        self.progress_view = tk.Frame(center_container, bg=THEME["bg_main"], pady=18, padx=30)

        prog_top = tk.Frame(self.progress_view, bg=THEME["bg_main"])
        prog_top.pack(fill="x", pady=(0, 8))

        tk.Label(prog_top, textvariable=self.status_var, font=("Sans", 11, "bold"), bg=THEME["bg_main"], fg=THEME["fg_text"]).pack(side="left")
        tk.Label(prog_top, textvariable=self.stats_var, font=("Sans", 11, "bold"), bg=THEME["bg_main"], fg=THEME["accent"]).pack(side="right")

        self.progress = ttk.Progressbar(
            self.progress_view,
            style="Etcher.Horizontal.TProgressbar",
            orient="horizontal",
            mode="determinate",
            maximum=100,
        )
        self.progress.pack(fill="x", pady=(0, 16))

        self.btn_cancel = PillButton(
            self.progress_view,
            text="Cancelar Gravação",
            command=self.cancel_creation,
            width=170,
            height=36,
            fill_color="#dc2626",
            hover_color="#b91c1c",
        )
        self.btn_cancel.pack()

        sep = tk.Frame(self.root, bg=THEME["border"], height=1)
        sep.pack(fill="x", padx=24, pady=(8, 0))

        bottom_bar = tk.Frame(self.root, bg=THEME["bg_main"], padx=24, pady=12)
        bottom_bar.pack(fill="x")

        settings_row = tk.Frame(bottom_bar, bg=THEME["bg_main"])
        settings_row.pack(fill="x")

        tk.Label(settings_row, text="Esquema:", font=("Sans", 8, "bold"), bg=THEME["bg_main"], fg=THEME["fg_muted"]).pack(side="left", padx=(0, 6))
        self.select_scheme = ModernSelect(settings_row, variable=self.partition_scheme, options=["GPT", "MBR"], width=86, height=28)
        self.select_scheme.pack(side="left", padx=(0, 18))

        tk.Label(settings_row, text="Formato:", font=("Sans", 8, "bold"), bg=THEME["bg_main"], fg=THEME["fg_muted"]).pack(side="left", padx=(0, 6))
        self.select_fs = ModernSelect(settings_row, variable=self.fs_display, options=list(self.FS_OPTIONS.keys()), width=165, height=28)
        self.select_fs.pack(side="left")

        self.btn_toggle_log = PillButton(
            settings_row,
            text="▸ Log técnico",
            command=self.toggle_log,
            width=105,
            height=26,
            bg_parent=THEME["bg_main"],
            fill_color=THEME["bg_surface"],
            hover_color=THEME["bg_input"],
            text_color=THEME["fg_muted"],
            font=("Sans", 8),
        )
        self.btn_toggle_log.pack(side="right")

        checks_row = tk.Frame(bottom_bar, bg=THEME["bg_main"])
        checks_row.pack(fill="x", pady=(10, 0))

        self.chk_ms_account = ModernCheckbox(
            checks_row,
            text="Win 10/11: Pular Conta Microsoft",
            variable=self.bypass_ms_account,
        )
        self.chk_ms_account.pack(side="left", padx=(0, 18))

        self.chk_win11_hw = ModernCheckbox(
            checks_row,
            text="Win 11: Remover TPM 2.0, Secure Boot e 4GB RAM",
            variable=self.bypass_win11_hw,
        )
        self.chk_win11_hw.pack(side="left")

        drivers_row = tk.Frame(bottom_bar, bg=THEME["bg_main"])
        drivers_row.pack(fill="x", pady=(4, 0))

        self.chk_inject_drivers = ModernCheckbox(
            drivers_row,
            text="Injetar drivers de armazenamento (Intel RST/VMD • 0 .inf)",
            variable=self.inject_drivers,
        )
        self.chk_inject_drivers.pack(side="left")

        self.txt_log = tk.Text(
            bottom_bar,
            height=5,
            bg=THEME["bg_log"],
            fg=THEME["fg_log"],
            font=("Monospace", 8),
            relief="flat",
            state="disabled",
            padx=8,
            pady=5,
        )

    def log(self, msg):
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", msg + "\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def load_iso_file(self, path: str):
        self.iso_path.set(path)
        self.config["last_iso_dir"] = os.path.dirname(path)
        save_config(self.config)

        size_gb = os.path.getsize(path) / (1024**3)
        name = os.path.basename(path)
        edition = detect_windows_edition(path)

        if edition == "Windows 10":
            self.bypass_win11_hw.set(False)
        elif edition == "Windows 11":
            self.bypass_win11_hw.set(True)

        short_name = name if len(name) <= 22 else name[:19] + "..."
        self.iso_title_var.set(short_name)
        self.iso_sub_var.set(f"{edition} • {size_gb:.2f} GB")
        self.log(f"ISO carregada: {name} ({edition} • {size_gb:.2f} GB)")
        self.draw_etcher_stage()

    def select_iso(self):
        if self.is_running:
            return
        initial_dir = self.config.get("last_iso_dir", "")
        if not initial_dir or not os.path.isdir(initial_dir):
            initial_dir = os.path.expanduser("~/Downloads/")
        if not os.path.isdir(initial_dir):
            initial_dir = os.path.expanduser("~/")
        if not initial_dir.endswith("/"):
            initial_dir += "/"

        path = ""
        if shutil.which("zenity"):
            res = subprocess.run(
                [
                    "zenity",
                    "--file-selection",
                    "--title=Selecione a imagem ISO do Windows",
                    f"--filename={initial_dir}",
                    "--file-filter=Imagens ISO (*.iso *.ISO) | *.iso *.ISO",
                    "--file-filter=Todos os arquivos | *",
                ],
                capture_output=True,
                text=True,
            )
            if res.returncode == 0:
                path = res.stdout.strip()
        else:
            path = filedialog.askopenfilename(
                title="Selecione a imagem ISO do Windows",
                initialdir=initial_dir,
                filetypes=[
                    ("Imagens ISO do Windows", "*.iso *.ISO"),
                    ("Todos os arquivos", "*.*"),
                ],
            )

        if path and os.path.isfile(path):
            self.load_iso_file(path)

    def scan_usb_devices(self, auto_select=False):
        devices = []
        try:
            res = subprocess.run(
                ["lsblk", "-J", "-o", "NAME,SIZE,MODEL,TRAN,RM,TYPE,PTTYPE"],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(res.stdout)
            for dev in data.get("blockdevices", []):
                if dev.get("type") != "disk":
                    continue
                tran = (dev.get("tran") or "").lower()
                rm = dev.get("rm") in (True, "1", 1)
                if tran == "usb" or rm:
                    dev_path = f"/dev/{dev['name']}"
                    model = (dev.get("model") or "Pendrive USB").strip()
                    size = dev.get("size") or "?"
                    pttype = (dev.get("pttype") or "").lower()
                    devices.append({
                        "path": dev_path,
                        "model": model,
                        "size": size,
                        "pttype": pttype,
                    })
        except Exception as e:
            self.log(f"Erro ao listar USB: {e}")

        if auto_select:
            if devices:
                self._apply_selected_device(devices[0])
            else:
                self._apply_selected_device(None)
        return devices

    def _apply_selected_device(self, dev):
        self.selected_dev = dev
        if dev:
            short_model = dev["model"] if len(dev["model"]) <= 20 else dev["model"][:17] + "..."
            pt = (dev.get("pttype") or "").upper()
            if pt == "DOS":
                pt = "MBR"
            pt_suffix = f" • {pt}" if pt else ""
            self.usb_title_var.set(short_model)
            self.usb_sub_var.set(f"{dev['path']} • {dev['size']}{pt_suffix}")
        else:
            self.usb_title_var.set("Select target")
            self.usb_sub_var.set("Nenhum USB selecionado")
        self.draw_etcher_stage()

    def open_target_modal(self):
        if self.is_running:
            return
        self.refresh_driver_label()
        devices = self.scan_usb_devices(auto_select=False)
        cur_path = self.selected_dev["path"] if self.selected_dev else ""
        dlg = TargetSelectDialog(
            self.root,
            devices=devices,
            current_path=cur_path,
            on_refresh=lambda: self.scan_usb_devices(auto_select=False),
        )
        if dlg.clean_request:
            dev_target, clean_fs = dlg.clean_request
            self._apply_selected_device(dev_target)
            self.start_clean_format(dev_target, clean_fs)
        elif dlg.convert_request:
            dev_target, target_scheme = dlg.convert_request
            self._apply_selected_device(dev_target)
            self.start_convert_pttable(dev_target, target_scheme)
        elif dlg.selected_device:
            self._apply_selected_device(dlg.selected_device)

    def switch_view(self, running: bool, allow_cancel: bool = True):
        enabled = not running
        self.select_scheme.set_enabled(enabled)
        self.select_fs.set_enabled(enabled)
        self.chk_ms_account.set_enabled(enabled)
        self.chk_win11_hw.set_enabled(enabled)
        self.chk_inject_drivers.set_enabled(enabled)

        if running:
            self.flow_view.pack_forget()
            self.progress_view.pack(fill="x")
            if allow_cancel:
                self.btn_cancel.pack()
                self.btn_cancel.set_style(text="Cancelar Gravação", enabled=True)
            else:
                self.btn_cancel.pack_forget()
        else:
            self.progress_view.pack_forget()
            self.flow_view.pack(fill="x")
            self.draw_etcher_stage()
        self.resize_window()

    def start_convert_pttable(self, dev: dict, target_scheme: str):
        if self.is_running:
            return

        src_scheme = "GPT" if target_scheme == "mbr" else "MBR"
        dst_scheme = target_scheme.upper()

        confirm = self.show_confirm(
            f"Converter {src_scheme} → {dst_scheme}",
            f"Alterar tabela de partição para {dst_scheme}?",
            f"Dispositivo: {dev['model']} ({dev['path']} • {dev['size']})\n"
            f"Conversão rápida in-place: {src_scheme} → {dst_scheme}\n\n"
            "Os arquivos do Windows já gravados no pendrive serão preservados sem precisar copiar a ISO novamente.",
            kind="info",
            confirm_text=f"Converter para {dst_scheme}",
            cancel_text="Voltar",
        )
        if not confirm:
            return

        self.is_running = True
        self.cancel_requested = False
        self.progress["value"] = 0
        self.status_var.set("Aguardando autenticação...")
        self.stats_var.set("0%")
        self.switch_view(True, allow_cancel=False)
        self.log(f"Iniciando conversão rápida {src_scheme} -> {dst_scheme} em {dev['path']}...")

        thread = threading.Thread(
            target=self.run_utility_worker,
            args=(
                ["--convert-pttable", dev["path"], target_scheme],
                "Conversão Concluída",
                f"Tabela convertida para {dst_scheme}!",
                f"O pendrive foi convertido de {src_scheme} para {dst_scheme} em segundos mantendo todos os arquivos intactos.",
                "Falha na Conversão",
            ),
            daemon=True,
        )
        thread.start()

    def start_clean_format(self, dev: dict, clean_fs: str):
        if self.is_running:
            return

        confirm = self.show_confirm(
            "Limpar e Formatar Pendrive",
            "Restaurar pendrive para uso comum?",
            f"Dispositivo: {dev['model']} ({dev['path']} • {dev['size']})\n"
            f"Novo formato: {clean_fs.upper()} (Partição única limpa)\n\n"
            "Todos os dados e arquivos de boot serão apagados.",
            kind="danger",
            confirm_text="Limpar Agora",
            cancel_text="Voltar",
        )
        if not confirm:
            return

        self.is_running = True
        self.cancel_requested = False
        self.progress["value"] = 0
        self.status_var.set("Aguardando autenticação...")
        self.stats_var.set("0%")
        self.switch_view(True, allow_cancel=False)
        self.log(f"Iniciando limpeza e formatação em {clean_fs.upper()} ({dev['path']})...")

        thread = threading.Thread(
            target=self.run_utility_worker,
            args=(
                ["--format-clean", dev["path"], clean_fs],
                "Pendrive Formatado",
                "Limpeza concluída!",
                f"O pendrive foi restaurado para uso comum em {clean_fs.upper()} (rótulo PENDRIVE).",
                "Falha na Formatação",
            ),
            daemon=True,
        )
        thread.start()

    def run_utility_worker(self, worker_args: list, ok_title: str, ok_head: str, ok_msg: str, err_title: str):
        tmp_dir = tempfile.mkdtemp(prefix="winusb_util_")
        worker_file = os.path.join(tmp_dir, "worker.py")

        try:
            with open(worker_file, "w") as wf:
                wf.write(WORKER_SCRIPT)
            os.chmod(worker_file, 0o755)

            cmd = ["pkexec", "python3", worker_file] + worker_args

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )

            error_msg = None
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                if line.startswith("PROGRESS:"):
                    parts = line.split(":", 3)
                    pct = int(parts[1])
                    msg = parts[2]
                    stats = parts[3] if len(parts) > 3 else f"{pct}%"
                    self.root.after(0, self.update_progress, pct, msg, stats)
                elif line.startswith("ERROR:"):
                    error_msg = line[6:]
                    self.root.after(0, self.log, f"[ERRO] {error_msg}")
                else:
                    self.root.after(0, self.log, line)

            proc.wait()

            if proc.returncode == 0 and not error_msg:
                self.root.after(
                    0,
                    lambda: self.show_alert(ok_title, ok_head, ok_msg, kind="success"),
                )
            else:
                msg_final = error_msg or "Operação cancelada ou erro na autenticação."
                self.root.after(
                    0,
                    lambda: self.show_alert(err_title, "Não foi possível concluir", msg_final, kind="error"),
                )
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            self.root.after(0, self.finish_ui)

    def start_creation(self):
        if self.is_running:
            return

        iso = self.iso_path.get().strip()
        scheme = self.partition_scheme.get().lower()
        fs = self.FS_OPTIONS.get(self.fs_display.get(), "fat32")
        do_drivers = self.inject_drivers.get()

        if not iso or not os.path.isfile(iso):
            self.show_alert(
                "ISO Inválida",
                "Selecione uma imagem ISO",
                "Clique em 'Flash from file' na Etapa 1 antes de gravar.",
                kind="warning",
            )
            return

        if not self.selected_dev:
            self.show_alert(
                "Destino não selecionado",
                "Nenhum dispositivo USB selecionado",
                "Clique em 'Select target' na Etapa 2 para escolher o pendrive.",
                kind="warning",
            )
            return

        if do_drivers and count_driver_infs(DRIVERS_DIR) == 0:
            self.inject_drivers.set(False)
            do_drivers = False

        dev = self.selected_dev
        drv_info = f"\nDrivers: Injeção ativa ({count_driver_infs(DRIVERS_DIR)} .inf)" if do_drivers else ""
        confirm = self.show_confirm(
            "Confirmar Formatação",
            "Todos os dados do pendrive serão apagados!",
            f"Destino: {dev['model']} ({dev['path']} • {dev['size']})\n"
            f"Formato: {scheme.upper()} / {fs.upper()}{drv_info}\n\n"
            "Essa ação é irreversível. Deseja iniciar agora?",
            kind="danger",
            confirm_text="Formatar e Gravar",
            cancel_text="Voltar",
        )
        if not confirm:
            return

        self.is_running = True
        self.cancel_requested = False
        self.progress["value"] = 0
        self.status_var.set("Aguardando autenticação...")
        self.stats_var.set("0%")
        self.switch_view(True, allow_cancel=True)
        self.log(f"Iniciando gravação ({scheme.upper()} / {fs.upper()}) em {dev['path']}...")

        thread = threading.Thread(
            target=self.run_worker,
            args=(
                iso,
                dev["path"],
                scheme,
                fs,
                self.bypass_ms_account.get(),
                self.bypass_win11_hw.get(),
                do_drivers,
            ),
            daemon=True,
        )
        thread.start()

    def cancel_creation(self):
        if not self.is_running or self.cancel_requested:
            return

        confirm = self.show_confirm(
            "Cancelar Gravação",
            "Interromper gravação em andamento?",
            "O processo será encerrado e os volumes serão desmontados com segurança.",
            kind="warning",
            confirm_text="Sim, Cancelar",
            cancel_text="Continuar",
        )
        if not confirm:
            return

        self.cancel_requested = True
        self.btn_cancel.set_style(text="Cancelando...", enabled=False)
        self.status_var.set("Cancelando e desmontando volumes...")
        self.log("[AVISO] Solicitação de cancelamento enviada. Aguarde desmontar...")

        if self.worker_pid_file and os.path.exists(self.worker_pid_file):
            try:
                subprocess.run(
                    ["pkexec", "pkill", "-TERM", "-f", self.worker_pid_file],
                    check=False,
                )
            except Exception:
                pass

    def run_worker(self, iso, dev_path, scheme, fs, bypass_ms, bypass_w11, do_drivers):
        tmp_dir = tempfile.mkdtemp(prefix="winusb_ui_")
        worker_file = os.path.join(tmp_dir, "worker.py")
        unattend_file = os.path.join(tmp_dir, "autounattend.xml")
        self.worker_pid_file = worker_file
        use_unattend = bypass_ms or bypass_w11 or do_drivers

        try:
            with open(worker_file, "w") as wf:
                wf.write(WORKER_SCRIPT)
            os.chmod(worker_file, 0o755)

            if use_unattend:
                with open(unattend_file, "w") as uf:
                    uf.write(build_autounattend(bypass_ms, bypass_w11, do_drivers))

            cmd = [
                "pkexec",
                "python3",
                worker_file,
                iso,
                dev_path,
                scheme,
                fs,
                "1" if use_unattend else "0",
                unattend_file,
                "1" if do_drivers else "0",
                DRIVERS_DIR,
            ]

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )

            error_msg = None
            was_cancelled = False

            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                if line.startswith("PROGRESS:"):
                    parts = line.split(":", 3)
                    pct = int(parts[1])
                    msg = parts[2]
                    stats = parts[3] if len(parts) > 3 else f"{pct}%"
                    self.root.after(0, self.update_progress, pct, msg, stats)
                elif line.startswith("CANCELLED:"):
                    was_cancelled = True
                    self.root.after(0, self.log, f"[CANCELADO] {line[10:]}")
                elif line.startswith("ERROR:"):
                    error_msg = line[6:]
                    self.root.after(0, self.log, f"[ERRO] {error_msg}")
                else:
                    self.root.after(0, self.log, line)

            proc.wait()

            if was_cancelled or self.cancel_requested:
                self.root.after(
                    0,
                    lambda: self.show_alert(
                        "Operação Cancelada",
                        "Gravação interrompida",
                        "Os volumes foram desmontados com segurança. Formate o pendrive novamente antes de usar.",
                        kind="warning",
                    ),
                )
            elif proc.returncode == 0 and not error_msg:
                self.root.after(
                    0,
                    lambda: self.show_alert(
                        "Concluído",
                        "Flash Complete!",
                        f"Pendrive bootável ({scheme.upper()} / {fs.upper()}) criado e validado com sucesso.\nVocê já pode remover o dispositivo com segurança.",
                        kind="success",
                    ),
                )
            else:
                msg_final = error_msg or "Operação cancelada ou erro na autenticação."
                self.root.after(
                    0,
                    lambda: self.show_alert(
                        "Falha na Gravação",
                        "Não foi possível concluir",
                        msg_final,
                        kind="error",
                    ),
                )
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            self.worker_pid_file = None
            self.root.after(0, self.finish_ui)

    def update_progress(self, pct, msg, stats):
        self.progress["value"] = pct
        self.status_var.set(msg)
        if stats and "%" in stats:
            self.stats_var.set(stats)
        elif stats and stats != "---":
            self.stats_var.set(f"{pct}% ({stats})")
        else:
            self.stats_var.set(f"{pct}%")
        self.log(msg)

    def finish_ui(self):
        self.is_running = False
        self.cancel_requested = False
        self.refresh_driver_label()
        self.switch_view(False)
        self.scan_usb_devices(auto_select=True)


if __name__ == "__main__":
    arg_iso = sys.argv[1] if len(sys.argv) > 1 else ""
    root = tk.Tk()
    app = WinUSBMakerApp(root, initial_iso=arg_iso)
    root.mainloop()
