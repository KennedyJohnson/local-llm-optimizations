# RAM: staying at 3200 (overclock decided against)

**Decision: no RAM overclock.** All four sticks stay at 3200 (A-XMP). The expected gain (local AI ~8-12%, CPU-bound games ~3-7%, compiles ~2-5%) was not worth the risk of unstable RAM silently corrupting files on four mixed sticks. For faster boots, use the motherboard's fast-boot options instead (e.g. MSI Fast Boot and Memory Fast Boot on the reference board); they do nothing for inference speed but skip POST and DRAM retraining.

The PC has 4x 8 GB DDR4: 2x G.Skill Ripjaws V F4-3600C16-8GVKC (3600 CL16-19-19-39, 1.35 V) and 2x Corsair Vengeance LPX CMK16GX4M2B3200C16 (3200 16-18-18-36, 1.35 V, SK Hynix chips).
All four run at the slower rating, 3200 (check: `sudo dmidecode -t memory | grep -i 'configured memory speed'`).

## Reference only: how it would have been done

The idea was to push the Corsair sticks to 3600. They usually reach it but may need 1.40 V and looser timings. Four sticks from two kits is the hard part; many such setups top out at 3200-3466.

## Steps (BIOS: Del at boot, F7 for Advanced mode, OC tab)

1. DRAM Frequency: **3600**.
2. Infinity Fabric Frequency (FCLK): **1800 MHz**.
3. DRAM Voltage: **1.40 V**.
4. Advanced DRAM Configuration, first four timings: **18-22-22-42** (loose).
5. CPU NB/SoC Voltage: keep **1.1 V or lower**. Set it by hand if the BIOS raises it.
6. F10 to save and reboot, then F11 > **Memtest86+**, one full pass (30-60 min), 0 errors. Don't use it daily until a pass is clean.
7. If it passed, tighten timings to **16-19-19-39** and run Memtest again. If that fails, go back to 18-22-22-42.

## If step 4 fails (no boot, crashes, Memtest errors)

1. DRAM Frequency **3466**, FCLK **1733**, same 18-22-22-42 timings.
2. Otherwise turn A-XMP on (3200).

A failed boot usually resets itself after a few tries. If not, press Clear CMOS on the rear I/O. Only BIOS settings are lost.

## Risk

Small for the hardware (1.35 V is stock XMP; DDR4 handles ~1.45 V daily). The real risk is unstable RAM quietly corrupting files, which is why the overclock was decided against on four mixed sticks.

## Result

Not done; staying at 3200 with A-XMP.
