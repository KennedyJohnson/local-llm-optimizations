# GPU, BIOS and RAM tweaks

Hardware-level changes that add tokens/second (or stop the PC freezing under load).

## GPU tune (`gpu-tune.py`, `gpu-tune.service`)

Sets the RTX 3070 to a 250 W power limit (stock 240, card max 250) and memory +1000 MHz through NVIDIA's NVML library. Works on Wayland (nvidia-settings overclocking only works on X11). ~7% faster local model writing, GPU 51-54 °C.

```bash
sudo python3 gpu-tune.py          # apply
sudo python3 gpu-tune.py reset    # back to stock
python3 gpu-tune.py show          # current values, no root
```

Reapplies at boot:

```bash
sudo cp gpu-tune.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now gpu-tune
```

If games or video glitch, lower `MEM_OFFSET_MHZ` in the script first. NVML units are 2x MSI Afterburner's (+1000 here is +500 there).

## BIOS: Re-Size BAR (`bios-resizable-bar.md`)

BIOS 7C02v3M5 with Above 4G Decoding and Re-Size BAR Support on lifts the GPU's BAR1 window from 256 MB to 8192 MiB. A 256 MB BAR1 fills up under Brave's video decode and freezes the PC. Check: `nvidia-smi -q -d MEMORY` should show BAR1 Total = 8192 MiB.

## RAM overclock (`ram-overclock.md`)

Plan to push mixed 4x 8 GB DDR4 from 3200 to 3600 MT/s. Not tried yet. Expected gain: local AI ~8-12%.
