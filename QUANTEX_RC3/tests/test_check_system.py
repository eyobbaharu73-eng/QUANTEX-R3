"""tests/test_check_system.py -- pure-logic tests of the requirements checker
plus a real probe on this machine. The Windows-only memory probe cannot be
executed on Linux; it is only checked to fail SAFE (return None, never raise)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import check_system as cs
FAILURES = []
def check(label, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if not cond: FAILURES.append(label)

GB = cs.GB
good = {"os": "Windows", "os_release": "11", "os_version": "10.0.22631", "machine": "AMD64",
        "python": (3, 12, 3), "python_bits": 64, "cpu_count": 8, "ram_total": 16 * GB,
        "ram_available": 8 * GB, "disk_free": 50 * GB, "path": "."}
def ev(**kw): return cs.evaluate({**good, **kw})

f, w = ev(); check("a supported Windows 11 x64 / Py3.12 / 16GB / 50GB machine passes cleanly", not f and not w)
check("Windows 10 passes", not ev(os_release="10")[0])
check("Windows 8.1 is rejected", any("Windows" in x for x in ev(os_release="8.1")[0]))
check("Python 3.11 is rejected", any("3.11" in x for x in ev(python=(3, 11, 9))[0]))
check("Python 3.13 is rejected", ev(python=(3, 13, 0))[0] != [])
check("32-bit Python is rejected", any("32-bit" in x for x in ev(python_bits=32)[0]))
check("x86 (32-bit CPU) is rejected", ev(machine="x86")[0] != [])
check("ARM64 is a warning, not silently accepted", not ev(machine="ARM64")[0] and any("ARM64" in x for x in ev(machine="ARM64")[1]))
check("2 GB RAM is rejected", any("RAM" in x for x in ev(ram_total=2 * GB)[0]))
check("6 GB RAM passes with a recommendation warning", not ev(ram_total=6 * GB)[0] and ev(ram_total=6 * GB)[1] != [])
check("1 GB free disk is rejected", any("free" in x for x in ev(disk_free=1 * GB)[0]))
check("4 GB free disk passes with a warning", not ev(disk_free=4 * GB)[0] and ev(disk_free=4 * GB)[1] != [])
f, w = ev(ram_total=None, disk_free=None)
check("undeterminable RAM/disk is reported as UNKNOWN warnings, not a pass-by-omission and not a crash",
      not f and sum("UNKNOWN" in x for x in w) == 2)
f, w = ev(os="Linux", os_release="6.1")
check("non-Windows OS is accepted only with an explicit 'unsupported' warning", not f and any("not a supported" in x for x in w))
check("the Windows memory probe fails safe off-Windows (returns None, never raises)",
      sys.platform == "win32" or cs._windows_memory() is None)
real = cs.collect()
check("collect() reports this machine's Python, arch and a positive free-disk value",
      real["python"][:2] == sys.version_info[:2] and real["machine"] and (real["disk_free"] or 0) > 0)
_fatal, _warn = cs.evaluate(cs.collect())
check("main() returns exactly the verdict evaluate() gives for this machine (1 iff a requirement is unmet)",
      cs.main() == (1 if _fatal else 0))
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S)"); sys.exit(1)
print("ALL TESTS PASSED")
