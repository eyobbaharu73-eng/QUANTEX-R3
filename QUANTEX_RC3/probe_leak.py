"""Forensic Probe: probe_leak.py
Tests QX-19 (Telegram bot token leakage in logs and exception messages).
"""
import sys
import os
import re
import io
import logging
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import quantex_engine as qe

def run_probe():
    print("=" * 60)
    print("RUNNING PROBE: probe_leak.py (QX-19)")
    print("=" * 60)
    failures = []

    # Test TelegramConnector exception logging with simulated token
    test_token = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz_1234567"
    tg = qe.TelegramConnector(token=test_token, chat_id="123456")

    # Capture log output
    log_stream = io.StringIO()
    handler = logging.StreamHandler(log_stream)
    qe.log.addHandler(handler)

    try:
        # Mock requests.post raising exception with URL containing the secret token
        import requests
        orig_post = requests.post
        def mock_post(*args, **kwargs):
            raise requests.exceptions.ConnectionError(
                f"HTTPSConnectionPool(host='api.telegram.org', port=443): "
                f"Max retries exceeded with url: /bot{test_token}/sendMessage"
            )
        requests.post = mock_post
        try:
            tg.send("test message")
        finally:
            requests.post = orig_post
    finally:
        qe.log.removeHandler(handler)

    captured = log_stream.getvalue()
    print("Captured log output during Telegram failure:")
    print(captured.strip())

    if test_token in captured:
        print("[VULNERABLE / UNREPAIRED] QX-19: Bot token leaked directly into log output!")
        failures.append("QX-19: Bot token exposed in log stream")
    else:
        print("[SAFE / REPAIRED] QX-19: Bot token was redacted from log output.")

    print("\nSummary probe_leak.py:")
    if failures:
        print(f"-> REPRODUCED: {failures}")
        return 1
    else:
        print("-> TOKEN LEAKAGE PREVENTED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_probe())
