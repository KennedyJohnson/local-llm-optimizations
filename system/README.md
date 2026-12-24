# System tweaks

Two kernel-level settings that keep the model's RAM-resident experts from being pushed to slow disk and keep large writes from stalling the desktop.

- `zram-generator.conf` → `/etc/systemd/zram-generator.conf`: creates an 8 GB zstd zram device at swap priority 100. Memory pressure lands in compressed RAM first, before the disk swapfile.
- `sysctl-99-swappiness.conf` → `/etc/sysctl.d/99-swappiness.conf`:
  - `vm.swappiness=100` and `vm.page-cluster=0` suit the zram-first setup (the kernel is willing to swap pages into compressed RAM, and reads one page at a time). If you only have a disk swapfile, use a low value such as `vm.swappiness=10` instead, so RAM-resident experts stay out of disk swap while the GPU is busy.
  - `vm.dirty_background_bytes` (128 MiB) and `vm.dirty_bytes` (1 GiB) keep dirty writeback incremental so a large copy cannot fill RAM and stall on a slow disk.
  - The reference machine keeps its 16 GB disk swapfile on the NVMe; on a plain SATA swap the low-swappiness advice matters more.

```bash
sudo cp zram-generator.conf /etc/systemd/zram-generator.conf
sudo cp sysctl-99-swappiness.conf /etc/sysctl.d/99-swappiness.conf
sudo sysctl --system && sudo systemctl daemon-reload
sudo systemctl start systemd-zram-setup@zram0.service
```
