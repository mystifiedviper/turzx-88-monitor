#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Rev C framing adapted from turing-smart-screen-python.
# Copyright (C) 2021 Matthieu Houdebine
# Copyright (C) 2023 Alex W. Baulé and Arthur Ferrai
"""Display live Windows or Linux system metrics on a TURZX 8.8-inch Rev C USB panel."""
import argparse
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET

import psutil
from PIL import Image, ImageDraw, ImageFont
import serial
from serial.tools import list_ports

WIDTH, HEIGHT = 480, 1920
PACKET = 250

BRIDGE_ID = (0x1A86, 0xCA88)
DATA_IDS = ((0x0525, 0xA4A7), (0x1D6B, 0x0106), (0x1D6B, 0x0121))


def usb_ports():
    for port in sorted(list_ports.comports(), key=lambda p: p.device):
        if port.vid is not None and port.pid is not None:
            yield (port.vid, port.pid), port.device


@contextmanager
def serial_port(device):
    ser = serial.Serial(
        port=device,
        baudrate=115200,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        rtscts=True,
        timeout=1.0,
        write_timeout=15.0,
    )
    try:
        ser.dtr = True
        yield ser
    finally:
        ser.close()


def find_panel():
    bridges = [dev for ident, dev in usb_ports() if ident == BRIDGE_ID]
    if len(bridges) != 1:
        raise OSError(f'Expected one TURZX 8.8-inch Rev C bridge, found {len(bridges)}')
    wake_port = bridges[0]
    for attempt in range(16):
        for ident, data_port in usb_ports():
            if ident in DATA_IDS:
                if attempt:
                    time.sleep(1)
                return data_port
        if attempt < 15:
            with serial_port(wake_port):
                time.sleep(1)
    raise OSError('The TURZX data interface did not appear')


def command(ser, data, response_size=0, fill=b'\0'):
    wire = memoryview(data + fill * (-len(data) % PACKET))
    while wire:
        written = ser.write(wire[:16384])
        if not written:
            raise TimeoutError('TURZX serial write timed out')
        wire = wire[written:]

    if response_size <= 0:
        return b''

    reply = bytearray()
    deadline = time.monotonic() + 1.0
    while len(reply) < response_size:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        ser.timeout = remaining
        part = ser.read(response_size - len(reply))
        if not part:
            break
        reply.extend(part)
    return bytes(reply)


def initialize(ser, brightness):
    reply = b''
    for _ in range(5):
        ser.reset_input_buffer()
        reply = command(ser, bytes.fromhex('01 ef 69 00 00 00 01 00 00 00 c5 d3'), 23)
        if reply.startswith(b'chs_'):
            print(f'TURZX handshake: {reply.decode(errors="replace").strip(chr(0))}', flush=True)
            break
        time.sleep(1)
    else:
        raise OSError(f'No valid Rev C handshake (last response {reply!r})')
    command(ser, bytes.fromhex('79 ef 69 00 00 00 01'))
    command(ser, bytes.fromhex('96 ef 69 00 00 00 01'), 1024)
    command(ser, bytes.fromhex('7b ef 69 00 00 00 01 00 00 00') + bytes([brightness * 255 // 100]))
    command(ser, bytes.fromhex('7d ef 69 00 00 00 05 00 00 00 2d 00 00 00 00'))


def screen_off(ser):
    command(ser, bytes.fromhex('79 ef 69 00 00 00 01'))
    command(ser, bytes.fromhex('96 ef 69 00 00 00 01'), 1024)
    command(ser, bytes.fromhex('83 ef 69 00 00 00 01'))
    ser.flush()
    print('TURZX screen-off command sent', flush=True)


def send_frame(ser, image, reverse):
    if reverse:
        image = image.transpose(Image.Transpose.ROTATE_180)
    pixels = image.tobytes('raw', 'BGRA')
    payload = b'\0'.join(pixels[i:i + 249] for i in range(0, len(pixels), 249))
    command(ser, bytes.fromhex('86 ef 69 00 00 00 01'))
    command(ser, b',', fill=b',')
    command(ser, bytes.fromhex('c8 ef 69 00 38 40 0e 10'))
    command(ser, payload, 1024)
    if not command(ser, bytes.fromhex('cf ef 69 00 00 00 01'), 1024):
        raise TimeoutError('No status response after sending the frame')


def detect_cpu_name():
    if sys.platform == 'win32':
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r'HARDWARE\DESCRIPTION\System\CentralProcessor\0',
            ) as key:
                name, _ = winreg.QueryValueEx(key, 'ProcessorNameString')
                return _clean_cpu_name(name)
        except OSError:
            pass
    else:
        try:
            for line in Path('/proc/cpuinfo').read_text().splitlines():
                if line.startswith('model name'):
                    return _clean_cpu_name(line.split(':', 1)[1])
        except OSError:
            pass
    return _clean_cpu_name(platform.processor() or 'CPU')


def _clean_cpu_name(name):
    name = ' '.join(name.split())
    for suffix in (' 8-Core Processor', ' 12-Core Processor', ' 16-Core Processor',
                   ' 6-Core Processor', ' Processor'):
        name = name.replace(suffix, '')
    return name.replace('AMD ', '').strip()[:24]


def detect_gpu_name():
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
    try:
        out = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=name', '--format=csv,noheader'],
            text=True, timeout=3, stderr=subprocess.DEVNULL, creationflags=flags,
        ).splitlines()[0].strip()
        return out.replace('GeForce ', '')[:24]
    except (OSError, subprocess.SubprocessError, IndexError):
        return 'GPU'


def _dataserver_config(port_override=None, password_override=None):
    port, password = 8765, 'Password1234'
    cfg = Path(os.environ.get('LOCALAPPDATA', '')) / 'FanControl' / 'DataServerConfig.xml'
    try:
        if cfg.is_file():
            root = ET.parse(cfg).getroot()
            p = (root.findtext('Port') or '').strip()
            if p.isdigit():
                port = int(p)
            pw = (root.findtext('Password') or '').strip()
            if pw:
                password = pw
    except Exception:
        pass
    if port_override is not None:
        port = port_override
    if password_override is not None:
        password = password_override
    return f'http://localhost:{port}', password


def _linux_cpu_temp():
    for sensor in Path('/sys/class/hwmon').glob('hwmon*'):
        try:
            name = (sensor / 'name').read_text().strip()
            if name not in ('k10temp', 'coretemp', 'zenpower'):
                continue
            for label in sorted(sensor.glob('temp*_label')):
                if label.read_text().strip() in ('Tctl', 'Package id 0'):
                    value = label.with_name(label.name.replace('_label', '_input')).read_text()
                    return f'{int(value) / 1000:.0f} °C'
        except (OSError, ValueError):
            continue
    return '--'


def cpu_temp(ds_port=None, ds_password=None):
    """Read live CPU temp (Linux hwmon sysfs or Windows FanControl.DataServer)."""
    if sys.platform != 'win32':
        return _linux_cpu_temp()
    try:
        base, password = _dataserver_config(ds_port, ds_password)
        with urllib.request.urlopen(f'{base}/challenge', timeout=1.5) as resp:
            nonce = json.loads(resp.read().decode())['nonce']
        sig = hmac.new(password.encode('utf-8'), nonce.encode('utf-8'), hashlib.sha256).hexdigest()
        req = urllib.request.Request(
            f'{base}/readings',
            headers={'Authorization': f'HMAC {nonce}:{sig}'},
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode())
        for sensor in data.get('sensors', []):
            ident = (sensor.get('identifier') or '').lower()
            val = sensor.get('value')
            if val is not None and ('cpu' in ident or 'tctl' in ident or 'tdie' in ident):
                return f'{float(val):.0f} °C'
        for sensor in data.get('sensors', []):
            if sensor.get('value') is not None:
                return f'{float(sensor["value"]):.0f} °C'
    except Exception:
        pass
    return '--'


def cpu_freq():
    freq = psutil.cpu_freq()
    return f'{freq.current / 1000:.2f} GHz' if freq and freq.current else '--'


def gpu_stats():
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
    try:
        result = subprocess.check_output([
            'nvidia-smi', '--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total',
            '--format=csv,noheader,nounits'],
            text=True, timeout=3, stderr=subprocess.DEVNULL, creationflags=flags)
        load, temp, used, total = map(float, result.splitlines()[0].split(','))
        return f'{load:.0f}%', f'{temp:.0f} °C', f'{used / 1024:.1f} / {total / 1024:.1f} GiB'
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return '--', '--', '--'


def render(logos, cpu_name, gpu_name, ds_port=None, ds_password=None):
    cpu_load = psutil.cpu_percent(interval=None)
    vm = psutil.virtual_memory()
    used_gib = vm.used / (1024 ** 3)
    total_gib = vm.total / (1024 ** 3)
    gpu_load, gpu_temp, vram = gpu_stats()

    image = Image.new('RGBA', (WIDTH, HEIGHT), '#101722')
    draw = ImageDraw.Draw(image)
    draw.text((WIDTH // 2, 90), time.strftime('%H:%M'),
              font=ImageFont.load_default(76), fill='#eaf2fc', anchor='mm')

    cards = [
        ('CPU', f'{cpu_load:.0f}%', cpu_temp(ds_port, ds_password), cpu_freq(), cpu_name),
        ('GPU', gpu_load, gpu_temp, f'VRAM  {vram}', gpu_name),
        ('Memory', f'{vm.percent:.0f}%', f'{used_gib:.1f} / {total_gib:.1f} GiB', '', ''),
    ]
    card_height = 530
    card_gap = 40
    top_y = 175
    for index, (label, value, detail, subdetail, model) in enumerate(cards):
        y = top_y + index * (card_height + card_gap)
        draw.rounded_rectangle((30, y, 450, y + card_height), radius=28, fill='#1b2636')
        draw.text((60, y + 46), label, font=ImageFont.load_default(44), fill='#a2b3c9')
        if model:
            draw.text((60, y + 116), model, font=ImageFont.load_default(34), fill='#eaf2fc')
        if label in logos:
            logo = logos[label]
            draw.rounded_rectangle((276, y + 40, 420, y + 90), radius=10, fill='#f6f8fb')
            image.alpha_composite(logo, (348 - logo.width // 2, y + 65 - logo.height // 2))
        draw.text((60, y + (185 if model else 155)), value, font=ImageFont.load_default(110),
                  fill='#73e6d3')
        draw.text((60, y + 340), detail, font=ImageFont.load_default(46), fill='#eaf2fc')
        if subdetail:
            draw.text((60, y + 420), subdetail, font=ImageFont.load_default(36), fill='#a2b3c9')
    return image


def load_logos(logo_dir):
    logos = {}
    for label, filename in (('CPU', 'ryzen.png'), ('GPU', 'nvidia.png'), ('Memory', 'corsair.png')):
        path = logo_dir / filename
        if path.is_file():
            with Image.open(path) as logo:
                logos[label] = logo.convert('RGBA')
    return logos


def _start_windows_shutdown_listener(stop_event):
    """Listen for Windows shutdown, logoff, and sleep events in a hidden Win32 window."""
    if sys.platform != 'win32':
        return
    import ctypes
    from ctypes import wintypes

    WM_QUERYENDSESSION = 0x0011
    WM_ENDSESSION = 0x0016
    WM_POWERBROADCAST = 0x0218
    PBT_APMSUSPEND = 0x0004

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ('style', wintypes.UINT),
            ('lpfnWndProc', WNDPROC),
            ('cbClsExtra', ctypes.c_int),
            ('cbWndExtra', ctypes.c_int),
            ('hInstance', wintypes.HINSTANCE),
            ('hIcon', wintypes.HICON),
            ('hCursor', wintypes.HICON),
            ('hbrBackground', wintypes.HBRUSH),
            ('lpszMenuName', wintypes.LPCWSTR),
            ('lpszClassName', wintypes.LPCWSTR),
        ]

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t

    def _run():
        @WNDPROC
        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_QUERYENDSESSION:
                stop_event.set()
                return 1
            if msg == WM_ENDSESSION and wparam:
                stop_event.set()
                return 0
            if msg == WM_POWERBROADCAST and wparam == PBT_APMSUSPEND:
                stop_event.set()
                return 1
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        hinst = kernel32.GetModuleHandleW(None)
        cls_name = 'TurzxMonitorShutdownListener'
        wc = WNDCLASSW()
        wc.lpfnWndProc = wndproc
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassW(ctypes.byref(wc))
        hwnd = user32.CreateWindowExW(0, cls_name, cls_name, 0, 0, 0, 0, 0, 0, 0, hinst, 0)
        if not hwnd:
            return
        msg = wintypes.MSG()
        while not stop_event.is_set() and user32.GetMessageW(ctypes.byref(msg), hwnd, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=_run, name='win-shutdown-listener', daemon=True).start()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--preview', type=Path, help='Save a sample dashboard as PNG and exit')
    mode.add_argument('--once', action='store_true', help='Send one dashboard frame and exit')
    parser.add_argument('--brightness', type=int, default=65, metavar='PERCENT')
    parser.add_argument('--interval', type=float, default=3, metavar='SECONDS')
    parser.add_argument('--reverse', action='store_true', help='Rotate the panel image 180 degrees')
    parser.add_argument('--cpu-name', default=None, help='Override detected CPU display name')
    parser.add_argument('--gpu-name', default=None, help='Override detected GPU display name')
    parser.add_argument('--dataserver-port', type=int, default=None, help='FanControl.DataServer port')
    parser.add_argument('--dataserver-password', default=None, help='FanControl.DataServer password')
    args = parser.parse_args()
    if not 0 <= args.brightness <= 100 or not 1 <= args.interval < float('inf'):
        parser.error('Brightness must be 0-100 and interval must be at least one second')

    try:
        logos = load_logos(Path(__file__).resolve().parent / 'logos')
        cpu_name = args.cpu_name or detect_cpu_name()
        gpu_name = args.gpu_name or detect_gpu_name()

        psutil.cpu_percent(interval=None)
        time.sleep(0.25)
        if args.preview:
            args.preview.parent.mkdir(parents=True, exist_ok=True)
            render(logos, cpu_name, gpu_name, args.dataserver_port, args.dataserver_password).save(args.preview)
            print(f'Preview saved to {args.preview}', flush=True)
            return

        stop_event = threading.Event()

        def request_stop(_signal, _frame):
            stop_event.set()

        signal.signal(signal.SIGTERM, request_stop)
        if hasattr(signal, 'SIGBREAK'):
            signal.signal(signal.SIGBREAK, request_stop)
        _start_windows_shutdown_listener(stop_event)

        path = find_panel()
        with serial_port(path) as ser:
            initialize(ser, args.brightness)
            first_frame = True
            while not stop_event.is_set():
                start = time.monotonic()
                image = render(logos, cpu_name, gpu_name, args.dataserver_port, args.dataserver_password)
                send_frame(ser, image, args.reverse)
                if first_frame:
                    print(f'Dashboard frame sent to {path}', flush=True)
                    first_frame = False
                if stop_event.is_set():
                    break
                if args.once:
                    return
                stop_event.wait(max(0, args.interval - (time.monotonic() - start)))
            screen_off(ser)
    except PermissionError as error:
        parser.exit(1, f'{error}. Another app may be using the TURZX serial port.\n')
    except (OSError, serial.SerialException) as error:
        parser.exit(1, f'TURZX monitor: {error}\n')
    except KeyboardInterrupt:
        return


if __name__ == '__main__':
    main()
