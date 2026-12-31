"""Hardware detection and model-tier recommendation for setup."""
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def _run(cmd, timeout=8):
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if res.returncode == 0:
            return (res.stdout or "").strip()
    except Exception:
        pass
    return ""


def total_ram_gb():
    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024 ** 3), 1)
        if sys.platform == "darwin":
            val = _run(["sysctl", "-n", "hw.memsize"])
            if val.isdigit():
                return round(int(val) / (1024 ** 3), 1)
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            for line in meminfo.read_text().splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb / (1024 ** 2), 1)
    except Exception:
        pass
    return None


def detect_gpu():
    """Return (vendor, name, vram_gb) or (None, None, 0.0)."""
    smi = shutil.which("nvidia-smi")
    if smi:
        out = _run([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
        if out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            if len(parts) >= 2:
                try:
                    vram = round(float(parts[1]) / 1024.0, 1)
                    return "nvidia", parts[0], vram
                except ValueError:
                    pass
    # AMD on Linux via sysfs
    if sys.platform.startswith("linux"):
        best = 0
        name = None
        for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
            dev = card / "device"
            mem = dev / "mem_info_vram_total"
            try:
                if mem.is_file():
                    b = int(mem.read_text().strip())
                    if b > best:
                        best = b
                        vf = dev / "product_name"
                        name = vf.read_text().strip() if vf.is_file() else "AMD GPU"
            except Exception:
                continue
        if best > 0:
            return "amd", name or "AMD GPU", round(best / (1024 ** 3), 1)
    rocm = shutil.which("rocm-smi")
    if rocm:
        out = _run([rocm, "--showmeminfo", "vram", "--csv"])
        vals = []
        for line in out.splitlines():
            for tok in line.replace('"', "").split(","):
                tok = tok.strip()
                if tok.isdigit() and int(tok) > 0:
                    vals.append(int(tok))
        if vals:
            b = max(vals)
            if b > 10 ** 9:
                return "amd", "AMD GPU", round(b / (1024 ** 3), 1)
    if sys.platform == "darwin":
        is_arm = platform.machine().lower() in ("arm64", "aarch64")
        if not is_arm:
            try:
                is_arm = _run(["sysctl", "-n", "hw.optional.arm64"]) == "1"
            except Exception:
                is_arm = False
        if is_arm:
            ram = total_ram_gb() or 0
            eff = round(ram * 0.6, 1)
            return "apple", "Apple Silicon / unified GPU", eff
        return None, None, 0.0
    return None, None, 0.0


def recommend_tier(hw, catalog):
    tiers = catalog.get("tiers") or []
    if not tiers:
        raise ValueError("model catalog has no tiers")
    gpu = hw.get("gpu") or {}
    vendor = gpu.get("vendor")
    vram = float(gpu.get("vram_gb") or 0)
    if vendor in ("nvidia", "amd", "apple") and vram > 0:
        if vram >= 24:
            target = "gpu24"
        elif vram >= 16:
            target = "gpu16"
        elif vram >= 12:
            target = "gpu12"
        elif vram >= 8:
            target = "gpu8"
        else:
            target = "mobile"
        for t in tiers:
            if t["id"] == target:
                return t
    for t in tiers:
        if t["id"] == "mobile":
            return t
    return tiers[-1]


def detect_hardware():
    gpu_vendor, gpu_name, vram = detect_gpu()
    try:
        free_disk = round(shutil.disk_usage(str(Path.home())).free / (1024 ** 3), 1)
    except Exception:
        free_disk = None
    return {
        "os": sys.platform,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "ram_gb": total_ram_gb(),
        "free_disk_gb": free_disk,
        "gpu": {"vendor": gpu_vendor, "name": gpu_name, "vram_gb": vram},
    }


def recommend_for_hw(hw, catalog):
    tier = recommend_tier(hw, catalog)
    return {
        "tier": tier["id"],
        "label": tier.get("label", tier["id"]),
        "notes": tier.get("notes", ""),
        "default": tier.get("default"),
        "compact": tier.get("compact"),
        "creative_default": tier.get("creative_default"),
        "creative_compact": tier.get("creative_compact"),
    }
