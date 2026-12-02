"""Operator opt-in monitor. Run as python -m tools.release.monitor.

No cron, webhook or network action is enabled by importing this module.
"""
import argparse
import json
import os
from common.release_monitor import probe, webhook


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout-seconds", required=True, type=float)
    parser.add_argument("--send-alert", action="store_true")
    args = parser.parse_args()
    try:
        base = os.environ["SKHOLAR_MONITOR_BASE_URL"]
        callback = None
        if args.send_alert:
            target = os.environ["SKHOLAR_ALERT_WEBHOOK_URL"]
            callback = lambda report: webhook(target, report, args.timeout_seconds)
        report = probe(base, args.timeout_seconds, alert=callback)
    except Exception:
        print(json.dumps({"ok": False, "error": "monitor_configuration_or_delivery_failed"}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
