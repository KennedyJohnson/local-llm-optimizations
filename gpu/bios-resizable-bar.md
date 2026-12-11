# Motherboard BIOS (MSI B450 TOMAHAWK MAX, MS-7C02)

**Status: done.** Running 7C02v3M5 (`/sys/class/dmi/id/bios_version` reads 3.M5). Above 4G Decoding and Re-Size BAR are on: `nvidia-smi -q -d MEMORY` shows BAR1 Total = 8192 MiB.

- BIOS: **7C02v3M5**, MSI's newest stable one. The zip isn't kept in the repo.
- Download: https://download.msi.com/bos_exe/mb/7C02v3M5.zip (or the B450 TOMAHAWK MAX support page > BIOS).
- SHA-256: `88742c2b2c90242d4e90f1113a1f81d5c437332fb2c965e3656098ce08dc6c34`
- Why: Re-Size BAR lifts the RTX 3070's BAR1 above 256 MB. A 256 MB BAR1 gets filled by Brave's video decode and freezes the PC (see pc-linux-setup.md section 0).

## Flash it (by hand, about 10 minutes)

1. Download and check: `cd ~/Downloads && wget https://download.msi.com/bos_exe/mb/7C02v3M5.zip && sha256sum 7C02v3M5.zip` must print the hash above.
2. Unzip onto the root of a FAT32 USB stick: `unzip 7C02v3M5.zip -d /media/$USER/<stick>` (the BIOS file is `E7C02AMS.3M5`). Eject safely.
3. Plug into a rear USB port, reboot, press **Del**.
4. **M-Flash**, let it reboot into flash mode, pick `E7C02AMS.3M5`, confirm. Don't touch the PC until it reboots on its own.
5. The update resets BIOS settings. Turn **A-XMP** back on if it was on, and check the boot drive is first.
6. Settings > Advanced > PCI Subsystem Settings: turn on **Above 4G memory/Crypto Currency mining**, then **Re-Size BAR Support**. CSM stays off. Save and exit (F10).

## Dual boot notes

Both OSes boot UEFI from GPT, so Re-Size BAR works in both. Windows isn't BitLocker-encrypted, so no recovery key prompt. After the flash:
- The boot order may reset. In BIOS > Settings > Boot, set Boot Option #1 to **Kubuntu**. F11 at startup picks Windows once.
- The flash may reset the firmware TPM. If Windows asks for your PIN / Windows Hello again, sign in with your Microsoft password and set a new PIN.

## Check it worked

`nvidia-smi -q -d MEMORY` should show BAR1 Total = 8192 MiB.
If it shows 256, the GPU vBIOS (94.04.46.00.EA) lacks Re-Size BAR and needs MSI's GPU vBIOS update.
