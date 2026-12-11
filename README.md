# WinUSB Maker

Aplicativo desktop para **Linux Mint (Cinnamon)** e distribuições baseadas em Ubuntu/Debian focado na criação rápida e confiável de **pendrives bootáveis do Windows (10, 11 e Server) em partição única**.

## Recursos Principais

- **Partição Única Nativa (GPT ou MBR):** Cria uma única partição em `FAT32 (UEFI Padrão)` ou `NTFS`, sem dividir o pendrive em múltiplas partições ocultas.
- **Split Automático de `install.wim` > 4 GB:** No modo `FAT32`, divide automaticamente imagens `install.wim` maiores que 4 GB em arquivos `install.swm` no armazenamento local antes de gravar no USB (`wimlib-imagex`).
- **Bootloader UEFI e BCD Validados:** Garante a extração/cópia de `EFI/BOOT/BOOTX64.EFI` e da árvore `EFI/Microsoft/Boot/BCD`, validando a integridade pós-gravação.
- **Opções Autônomas (`autounattend.xml`):**
  - Pular obrigatoriedade de Conta Microsoft (`BypassNRO` + `HideOnlineAccountScreens`).
  - Remover verificações de hardware do Windows 11 (`TPM 2.0`, `Secure Boot`, `RAM` e `CPU`).
- **Injeção de Drivers de Armazenamento (Intel RST / VMD):** Copia automaticamente drivers colocados em `~/.config/winusb-maker/drivers` para `$WinPEDriver$` e registra o carregamento no pass `windowsPE`.
- **Limpeza Rápida de Pendrive (`Limpar USB`):** Restaura pendrives bootáveis para uso comum em partição única `exFAT` ou `NTFS` direto pelo modal de seleção de destino.
- **Integração com o Nemo:** Clique com o botão direito em qualquer arquivo `.iso` e escolha **Criar pendrive bootável com WinUSB Maker**.

## Instalação

### Opção 1: Pacote `.deb` (Recomendado)

Baixe o arquivo `winusb-maker_2.4.2_all.deb` na aba [Releases](https://github.com/marcfelt/winusb-maker/releases) e instale via terminal (resolve todas as dependências automaticamente):

```bash
sudo apt install ./winusb-maker_2.4.2_all.deb
