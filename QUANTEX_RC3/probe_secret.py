"""Forensic Probe: probe_secret.py
Tests QX-20 (CSRF simple request from foreign origin, hard-coded default SECRET_KEY).
"""
import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as flask_app

def run_probe():
    print("=" * 60)
    print("RUNNING PROBE: probe_secret.py (QX-20)")
    print("=" * 60)
    failures = []

    # 1. Hard-coded default SECRET_KEY check
    secret = flask_app.app.config.get("SECRET_KEY")
    print("Current app SECRET_KEY:", secret)
    if secret == "quantex-stage-f1-dev-key":
        print("[VULNERABLE / UNREPAIRED] QX-20: Hard-coded default dev secret key in app config!")
        failures.append("QX-20: Hard-coded default SECRET_KEY")
    else:
        print("[SAFE / REPAIRED] QX-20: Secure random secret key in use.")

    # 2. Test Client CSRF from foreign origin on /api/halt
    client = flask_app.app.test_client()
    resp = client.post("/api/halt", headers={
        "Origin": "https://evil-attacker-site.com",
        "Content-Type": "text/plain"
    }, data="malicious_payload")
    print(f"POST /api/halt from evil origin status: {resp.status_code}")
    if resp.status_code == 200:
        print("[VULNERABLE / UNREPAIRED] QX-20: State-changing endpoint /api/halt accepted foreign Origin without CSRF protection!")
        failures.append("QX-20: Foreign origin accepted on state-changing endpoint")
    elif resp.status_code in (400, 403):
        print("[SAFE / REPAIRED] QX-20: Foreign origin or invalid content-type rejected with", resp.status_code)

    print("\nSummary probe_secret.py:")
    if failures:
        print(f"-> REPRODUCED: {failures}")
        return 1
    else:
        print("-> API SECURITY ENFORCED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_probe())
