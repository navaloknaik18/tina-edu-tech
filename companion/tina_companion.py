"""CLI daemon for the TINA Windows 11 Desktop Companion (outbound HMAC polling only)."""

import argparse
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
from typing import Dict

import requests

from companion.actions import execute_action
from companion.monitor import collect_snapshot

DEFAULT_CONFIG_PATH = Path.home() / ".tina_companion.json"


def _sign(secret: str, timestamp: str, nonce: str, method: str, path: str, body: bytes) -> str:
    body_hash = hashlib.sha256(body or b"").hexdigest()
    canonical = f"{timestamp}.{nonce}.{method.upper()}.{path}.{body_hash}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()


def _signed_headers(device_id: int, secret: str, method: str, path: str, body: bytes) -> Dict[str, str]:
    ts = str(int(time.time()))
    nonce = secrets.token_urlsafe(18)
    sig = _sign(secret, ts, nonce, method, path, body)
    return {
        "Content-Type": "application/json",
        "X-Tina-Device-Id": str(device_id),
        "X-Tina-Timestamp": ts,
        "X-Tina-Nonce": nonce,
        "X-Tina-Signature": sig,
    }


def pair(server_url: str, pairing_code: str, config_path: Path = DEFAULT_CONFIG_PATH) -> None:
    url = server_url.rstrip("/") + "/api/companion/agent/pair/complete"
    res = requests.post(url, json={"pairing_code": pairing_code.strip()}, timeout=15)
    res.raise_for_status()
    data = res.json()
    cfg = {
        "server_url": server_url.rstrip("/"),
        "device_id": data["device_id"],
        "device_name": data["device_name"],
        "hmac_secret": data["hmac_secret"],
        "allowed_roots": data.get("allowed_roots", []),
    }
    config_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(f"Paired successfully as '{cfg['device_name']}' (device_id={cfg['device_id']}). Config saved to {config_path}")


def run_poll_loop(config_path: Path = DEFAULT_CONFIG_PATH, interval_seconds: float = 5.0) -> None:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    server = cfg["server_url"].rstrip("/")
    device_id = int(cfg["device_id"])
    secret = cfg["hmac_secret"]
    allowed_roots = cfg.get("allowed_roots", [])

    print(f"TINA Desktop Companion running for '{cfg['device_name']}' -> {server} (outbound polling only)")
    while True:
        try:
            hb_path = "/api/companion/agent/heartbeat"
            hb_body = json.dumps({"snapshot": collect_snapshot()}).encode("utf-8")
            requests.post(
                server + hb_path,
                data=hb_body,
                headers=_signed_headers(device_id, secret, "POST", hb_path, hb_body),
                timeout=10,
            )

            next_path = "/api/companion/agent/actions/next"
            res = requests.get(
                server + next_path,
                headers=_signed_headers(device_id, secret, "GET", next_path, b""),
                timeout=10,
            )
            if res.ok:
                action = res.json().get("action")
                if action:
                    res_path = f"/api/companion/agent/actions/{action['id']}/result"
                    try:
                        output = execute_action(
                            action["action_type"],
                            action.get("params") or {},
                            allowed_roots=allowed_roots,
                        )
                        payload = {"success": True, "result": output}
                    except Exception as exc:
                        payload = {"success": False, "error": str(exc)}
                    body = json.dumps(payload).encode("utf-8")
                    requests.post(
                        server + res_path,
                        data=body,
                        headers=_signed_headers(device_id, secret, "POST", res_path, body),
                        timeout=10,
                    )
        except Exception as exc:
            print(f"Companion poll warning: {type(exc).__name__}")
        time.sleep(max(2.0, interval_seconds))


def main() -> None:
    parser = argparse.ArgumentParser(description="TINA AI Windows 11 Desktop Companion")
    sub = parser.add_subparsers(dest="command", required=True)
    p_pair = sub.add_parser("pair", help="Pair this computer using a one-time code from TINA")
    p_pair.add_argument("--server", required=True, help="e.g. http://127.0.0.1:5000 or https://tina.edu.tech")
    p_pair.add_argument("--code", required=True, help="8-character pairing code from TINA")

    p_run = sub.add_parser("run", help="Start secure outbound polling loop")
    p_run.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()

    if args.command == "pair":
        pair(args.server, args.code)
    else:
        run_poll_loop(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
