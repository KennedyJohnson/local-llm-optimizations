# System tweaks

- `sysctl-99-swappiness.conf` → `/etc/sysctl.d/99-swappiness.conf`: `vm.swappiness=10`. The model keeps its expert weights in system RAM; low swappiness stops the kernel from pushing them to the slow SATA swap while the GPU is busy. With 16 GB of swap configured, the model still fits without swapping.

```bash
sudo cp sysctl-99-swappiness.conf /etc/sysctl.d/99-swappiness.conf
sudo sysctl --system
```
