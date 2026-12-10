# TURZX 8.8" Hardware Monitor (Windows & Linux)

A lightweight, cross-platform, open-source Python hardware monitor for **TURZX 8.8-inch Rev C (480×1920)** USB LCD panels on **Windows** and **Linux** (tested on Windows 11, Bazzite, and CachyOS)—no bloated vendor software required.

<p align="center">
  <img src="assets/hero-showcase.jpg" alt="TURZX 8.8-inch portrait hardware monitor showcase" width="760">
</p>

> [!NOTE]
> **AI-Assisted ("Vibecoded") Project:** This project was built collaboratively with **Gemini 4 Neon**, with human creative direction, layout design, and real-hardware testing. Contributions, bug reports, and PRs are welcome!

## Features

- **Cross-platform Rev C USB Serial driver** (`pyserial`): auto-detects the TURZX wake bridge (`1A86:CA88`) and data interface (`0525:A4A7` / `1D6B:0106` / `1D6B:0121`), handles handshake, brightness, 180° rotation, and clean screen-off on exit.
- **Clean 3-panel portrait layout (480×1920)**:
  - Centered `HH:MM` clock
  - **CPU**: load %, live temperature, frequency (`GHz`), auto-detected CPU model
  - **GPU**: load %, temperature, VRAM usage (`nvidia-smi`), auto-detected GPU model
  - **Memory**: load % and `used / total GiB`
- **Native background services**:
  - **Windows**: windowless (`pythonw.exe`) Scheduled Task (`install-task.ps1` / `uninstall-task.ps1`)
  - **Linux**: `systemd --user` service (`linux/install-service.sh` / `linux/uninstall-service.sh`)
- **Live CPU temperature**:
  - **Linux**: reads `k10temp` / `coretemp` / `zenpower` directly from `/sys/class/hwmon`
  - **Windows**: queries [FanControl](https://getfancontrol.com/) + [FanControl.DataServer](https://github.com/JesusRomero77/FanControl.DataServer) over local HMAC-SHA256 authenticated HTTP (no admin privileges needed for Python)

### Actual Rendered Dashboard (480×1920)

<p align="center">
  <img src="assets/dashboard-preview.png" alt="Rendered 480x1920 dashboard preview" width="240">
</p>

## Requirements

- **OS**: Windows 10/11 or Linux (Bazzite, CachyOS, Arch, Fedora, Ubuntu, etc.)
- **Python**: 3.10+ (or [uv](https://docs.astral.sh/uv/))
- **Display**: TURZX 8.8-inch Rev C USB LCD panel
- **GPU stats**: NVIDIA GPU with `nvidia-smi`
- **Windows CPU temp (optional, recommended)**: [FanControl](https://getfancontrol.com/) + [FanControl.DataServer](https://github.com/JesusRomero77/FanControl.DataServer)

---

## Windows Setup

### 1. Clone & install dependencies

Using **uv** (recommended):

```powershell
git clone https://github.com/mystifiedviper/turzx-88-monitor.git
cd turzx-88-monitor
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
```

Or using standard **pip**:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

### 2. Test

```powershell
# Render a local PNG preview without touching the USB screen
.\.venv\Scripts\python.exe turzx-monitor.py --preview assets\preview.png

# Send one live frame to the TURZX display
.\.venv\Scripts\python.exe turzx-monitor.py --once
```

### 3. Install as a background Windows Scheduled Task

```powershell
.\install-task.ps1
# Optional flags:
# .\install-task.ps1 -Brightness 80 -Interval 2 -Reverse
```

To stop and remove it:

```powershell
.\uninstall-task.ps1
```

### 4. Live CPU Temperature on Windows (via FanControl)

Windows does not expose AMD Ryzen `Tctl/Tdie` or Intel package temperatures to non-admin Python processes. To display live CPU temperatures cleanly:

1. Install [FanControl](https://getfancontrol.com/).
2. Download `FanControl.DataServer.dll` from [FanControl.DataServer Releases](https://github.com/JesusRomero77/FanControl.DataServer/releases), place it in FanControl's `Plugins\` folder, and right-click → **Properties** → **Unblock**.
3. Open FanControl, click the **`+`** button → **Add an Offset temperature sensor**, name it **CPU Temp**, select your CPU temperature source (e.g. `Core (Tctl/Tdie)`), leave the offset at `0`, and save.
4. `turzx-monitor.py` automatically reads `%LocalAppData%\FanControl\DataServerConfig.xml` (default port `8765`, password `Password1234`) and authenticates via HMAC-SHA256.

---

## Linux Setup (Bazzite / CachyOS / Arch / Fedora / Ubuntu)

### 1. Grant serial port permissions

Add your user to the serial device group, then log out and back in:

```bash
# Fedora / Bazzite / Ubuntu / Debian:
sudo usermod -aG dialout "$USER"

# Arch / CachyOS:
sudo usermod -aG uucp "$USER"
```

### 2. Install & enable the `systemd --user` service

```bash
git clone https://github.com/mystifiedviper/turzx-88-monitor.git
cd turzx-88-monitor
chmod +x linux/install-service.sh linux/uninstall-service.sh
./linux/install-service.sh
```

To check status or logs:

```bash
systemctl --user status turzx-monitor.service
journalctl --user -u turzx-monitor.service -f
```

To uninstall:

```bash
./linux/uninstall-service.sh
```

---

## CLI Options

| Flag | Default | Description |
|---|---|---|
| `--preview PATH` | — | Render one dashboard frame to a PNG file and exit |
| `--once` | `false` | Send one live dashboard frame to the panel and exit |
| `--brightness PERCENT` | `65` | Panel brightness (`0`–`100`) |
| `--interval SECONDS` | `3` | Refresh interval in seconds (`>= 1`) |
| `--reverse` | `false` | Rotate the display output 180° |
| `--cpu-name NAME` | *(auto-detected)* | Override the CPU subtitle text |
| `--gpu-name NAME` | *(auto-detected)* | Override the GPU subtitle text |
| `--dataserver-port PORT` | `8765` | Override `FanControl.DataServer` port (Windows) |
| `--dataserver-password PW` | *(from XML)* | Override `FanControl.DataServer` password (Windows) |

## Customizing Logos

Place transparent PNGs (recommended max `132×40` px) in `logos/`:
- `logos/ryzen.png` (CPU panel)
- `logos/nvidia.png` (GPU panel)
- `logos/corsair.png` (Memory panel)

Remove any file you don't want displayed—missing logo files are skipped automatically.

## Credits & Attribution

This project builds on the work of the open-source community:

- **TURZX Rev C USB Protocol**: Adapted from [turing-smart-screen-python (`lcd_comm_rev_c.py`)](https://github.com/mathoudebine/turing-smart-screen-python/blob/main/library/lcd/lcd_comm_rev_c.py) — Copyright © 2021 **Matthieu Houdebine**, Copyright © 2023 **Alex W. Baulé** and **Arthur Ferrai**.
- **Windows Fan & Sensor Telemetry**: [FanControl](https://github.com/Rem0o/FanControl.Releases) by **Rem0o** and [FanControl.DataServer](https://github.com/JesusRomero77/FanControl.DataServer) by **JesusRomero77**.
- **Logo Assets (Wikimedia Commons)**:
  - [AMD Ryzen logo](https://commons.wikimedia.org/wiki/File:AMD_Ryzen_logo.svg)
  - [NVIDIA logo](https://commons.wikimedia.org/wiki/File:NVIDIA_logo.svg)
  - [Corsair 2020 logo](https://commons.wikimedia.org/wiki/File:Corsair_2020_logo.svg)
  - *(All brand logos are trademarks of their respective owners and are included solely for personal hardware dashboard customization.)*

## License

Distributed under the **GNU General Public License v3.0 or later (GPL-3.0-or-later)** — see [COPYING](COPYING).
