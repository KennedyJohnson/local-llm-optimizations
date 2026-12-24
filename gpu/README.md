# gpu/ — hardware-level tweaks

Three hardware changes that add tokens/second (or stop the PC freezing under load). All are modest individually; together they're free speed.

## GPU power limit + memory overclock (NVML)

Raising the power limit and memory clock is usually the cheapest speed gain on an aging card. `gpu-tune.py` sets both through NVIDIA's NVML library, which works on Wayland (nvidia-settings overclocking only works on X11). Needs root; a reboot undoes everything unless the service reapplies it.

```bash
sudo python3 gpu-tune.py          # apply
sudo python3 gpu-tune.py reset    # back to stock
python3 gpu-tune.py show          # current values, no root
sudo cp gpu-tune.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now gpu-tune   # reapply at boot
```

Notes: NVML memory units are 2x MSI Afterburner's (+1000 here is +500 there). If games or video glitch, lower the memory offset first. Core offset barely helps local AI; left stock.

## Re-Size BAR (BIOS)

Above 4G Decoding + Re-Size BAR Support lifts the GPU's BAR1 window from 256 MB to 8 GB. A small BAR1 fills up under video decode and can freeze the PC; a large one also helps inference servers map the model. Check: `nvidia-smi -q -d MEMORY` should show BAR1 Total = 8192 MiB. If it shows 256 with the setting on, the GPU vBIOS may lack Re-Size BAR support. `bios-resizable-bar.md` has the full flashing steps for the reference board.

## RAM speed

Because MoE experts stream from system RAM, RAM speed directly sets tokens/second on a split setup. `ram-overclock.md` has the reference steps for pushing mixed DDR4 kits from 3200 to 3600 MT/s (~8-12% expected for local AI), and why it was decided against here: four mixed sticks risk silently corrupting files.

## Reference machine

RTX 3070 8 GB: 250 W power limit (stock 240, card max 250) + memory +1000 MHz — ~7% faster local model writing, GPU 51-54 °C. MSI B450 TOMAHAWK MAX, BIOS 7C02v3M5, BAR1 8192 MiB. 32 GB DDR4-3200 (4x 8 GB, two mixed kits).
