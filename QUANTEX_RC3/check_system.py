"""
check_system.py -- pre-install machine requirements check (stdlib only).

Runs BEFORE the virtual environment exists (setup_windows.bat / setup.ps1
call it with the system Python), so it must import nothing outside the
standard library. Prints what it found, then a verdict.

Supported target for this release: Windows 10 or 11, 64-bit, Python 3.12.x
(64-bit), x86-64 CPU (ARM64 Windows is not verified), at least 4 GB RAM
(8 GB recommended) and at least 3 GB free disk space in the project folder.
Linux/macOS are accepted with a warning (development/CI only).

Exit code 0 = OK to install (possibly with warnings); 1 = a requirement is
not met. A probe that cannot determine a value (e.g. RAM) reports it as
UNKNOWN and warns -- it never crashes and never pretends to have measured.
"""
import ctypes
import os
import platform
import shutil
import sys

MIN_RAM_GB_FATAL = 3.5   # a physical 4 GB PC reports ~3.8-3.9 GB usable; measured peak of one
                          # symbol worker (startup + training + evaluation) is ~250 MB
MIN_RAM_GB_WARN = 8.0
MIN_DISK_GB_FATAL = 3.0
MIN_DISK_GB_WARN = 5.0
REQUIRED_PYTHON = (3, 12)
GB = 1024 ** 3


def _windows_memory():
    """(total_bytes, available_bytes) via GlobalMemoryStatusEx, or None."""
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return None
        return int(st.ullTotalPhys), int(st.ullAvailPhys)
    except Exception:
        return None


def _linux_memory():
    try:
        vals = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, _, v = line.partition(":")
                vals[k] = int(v.split()[0]) * 1024
        return vals["MemTotal"], vals.get("MemAvailable", vals.get("MemFree", 0))
    except Exception:
        return None


def collect(path=None):
    """Gather facts about this machine. Values that cannot be determined are None."""
    path = path or os.path.dirname(os.path.abspath(__file__))
    system = platform.system()
    if system == "Windows":
        mem = _windows_memory()
    elif system == "Linux":
        mem = _linux_memory()
    else:
        mem = None
    try:
        free_disk = shutil.disk_usage(path).free
    except Exception:
        free_disk = None
    return {
        "os": system,
        "os_release": platform.release(),
        "os_version": platform.version(),
        "machine": platform.machine(),
        "python": sys.version_info[:3],
        "python_bits": 64 if sys.maxsize > 2 ** 32 else 32,
        "cpu_count": os.cpu_count(),
        "ram_total": mem[0] if mem else None,
        "ram_available": mem[1] if mem else None,
        "disk_free": free_disk,
        "path": path,
    }


def evaluate(info):
    """Pure function: facts -> (fatal_problems, warnings). Easy to unit-test."""
    fatal, warn = [], []
    if info["python"][:2] != REQUIRED_PYTHON:
        fatal.append(f"Python {info['python'][0]}.{info['python'][1]} is not supported; this release "
                     f"is pinned to Python {REQUIRED_PYTHON[0]}.{REQUIRED_PYTHON[1]}.x.")
    if info["python_bits"] != 64:
        fatal.append("32-bit Python detected; install 64-bit Python 3.12 (numpy/xgboost/scikit-learn "
                     "wheels are not available for 32-bit).")
    if info["os"] == "Windows":
        try:
            major = int(str(info["os_release"]).split(".")[0])
        except ValueError:
            major = None
        if major is not None and major < 10:
            fatal.append(f"Windows {info['os_release']} is not supported; Windows 10 or 11 (64-bit) required.")
    else:
        warn.append(f"{info['os']} is not a supported target for this release (Windows 10/11 x64). "
                    f"It was developed/tested on Linux; treat this run as unsupported.")
    m = str(info["machine"]).lower()
    if m in ("amd64", "x86_64", "x64"):
        pass
    elif m in ("arm64", "aarch64"):
        warn.append("ARM64 CPU: prebuilt xgboost/lightgbm wheels for this platform were not verified "
                    "for this release; installation may fail.")
    elif m:
        fatal.append(f"CPU architecture '{info['machine']}' is not supported (x86-64 required).")
    rt = info["ram_total"]
    if rt is None:
        warn.append("Could not determine installed RAM (UNKNOWN); minimum is 4 GB, 8 GB recommended.")
    else:
        if rt / GB < MIN_RAM_GB_FATAL:
            fatal.append(f"{rt / GB:.1f} GB RAM detected; at least 4 GB installed (>= {MIN_RAM_GB_FATAL} GB reported) is required.")
        elif rt / GB < MIN_RAM_GB_WARN:
            warn.append(f"{rt / GB:.1f} GB RAM detected; {MIN_RAM_GB_WARN:.0f} GB is recommended "
                        f"(training several models at once is memory-hungry).")
    df = info["disk_free"]
    if df is None:
        warn.append("Could not determine free disk space (UNKNOWN); at least 3 GB is required.")
    else:
        if df / GB < MIN_DISK_GB_FATAL:
            fatal.append(f"{df / GB:.1f} GB free in the project folder; at least "
                         f"{MIN_DISK_GB_FATAL:.0f} GB is required (virtual environment + dependencies).")
        elif df / GB < MIN_DISK_GB_WARN:
            warn.append(f"Only {df / GB:.1f} GB free; {MIN_DISK_GB_WARN:.0f} GB is recommended "
                        f"(the venv alone is about 1 GB, plus pip's download cache).")
    return fatal, warn


def _fmt(v, unit=GB, suffix=" GB"):
    return "UNKNOWN" if v is None else f"{v / unit:.1f}{suffix}"


def main():
    info = collect()
    print("QUANTEX system requirements check")
    print("-" * 60)
    print(f"  OS:            {info['os']} {info['os_release']} (version {info['os_version']})")
    print(f"  CPU arch:      {info['machine']}   logical cores: {info['cpu_count']}")
    print(f"  Python:        {info['python'][0]}.{info['python'][1]}.{info['python'][2]} "
          f"({info['python_bits']}-bit)   required: {REQUIRED_PYTHON[0]}.{REQUIRED_PYTHON[1]}.x 64-bit")
    print(f"  RAM:           {_fmt(info['ram_total'])} total, {_fmt(info['ram_available'])} available "
          f"(min 4 GB installed, recommended {MIN_RAM_GB_WARN:.0f} GB)")
    print(f"  Free disk:     {_fmt(info['disk_free'])} in {info['path']} (min {MIN_DISK_GB_FATAL:.0f} GB)")
    fatal, warn = evaluate(info)
    for w in warn:
        print(f"  WARNING: {w}")
    for p in fatal:
        print(f"  FAIL:    {p}")
    print("-" * 60)
    if fatal:
        print("SYSTEM CHECK: FAIL -- fix the items marked FAIL above, then re-run setup.")
        return 1
    print("SYSTEM CHECK: PASS" + (" (with warnings)" if warn else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
