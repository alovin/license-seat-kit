#!/usr/bin/env python3
"""Issue and verify license keys with seat limits, fully offline.

The half of selling software that comes after checkout: generate a license
key per order, let the buyer's app activate it on a limited number of
devices, hand out expiring download tokens, and revoke everything when an
order is refunded. State lives in one JSON file you own; keys and tokens
are stored only as SHA-256 hashes, so a leaked database does not leak
usable credentials. No account, no server, no payment-provider lock-in --
feed it orders from Stripe, Lemon Squeezy, Polar or a spreadsheet.

Inspired by Keyplar (Product Hunt, 2026-12-17):
https://www.producthunt.com/products/keyplar
Original clean-room implementation; no Keyplar code or assets are used.
Hosted portals, GitHub/Drive grants and payment webhooks are out of scope.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Crockford-style alphabet: no 0/O or 1/I/L confusion when read aloud.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(value: str) -> str:
    return hashlib.sha256(value.strip().upper().encode()).hexdigest()


def _check_chars(body: str) -> str:
    digest = hashlib.sha256(body.encode()).digest()
    return "".join(ALPHABET[b % len(ALPHABET)] for b in digest[:2])


def generate_key(prefix: str = "LIC") -> str:
    body = "".join(secrets.choice(ALPHABET) for _ in range(12))
    groups = "-".join(body[i:i + 4] for i in range(0, 12, 4))
    return f"{prefix.upper()}-{groups}-{_check_chars(body)}"


def key_well_formed(key: str) -> bool:
    parts = key.strip().upper().split("-")
    if len(parts) != 5 or any(len(p) != 4 for p in parts[1:4]) or len(parts[4]) != 2:
        return False
    body = "".join(parts[1:4])
    return all(c in ALPHABET for c in body) and parts[4] == _check_chars(body)


class Store:
    def __init__(self, path: Path):
        self.path = path
        if path.exists():
            self.data = json.loads(path.read_text(encoding="utf-8"))
        else:
            self.data = {"licenses": {}, "tokens": {}}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)


def issue(store: Store, product: str, order: str, email: str,
          seats: int = 1, expires_days: int | None = None, prefix: str = "LIC") -> str:
    if seats < 1:
        raise ValueError("seats must be at least 1")
    key = generate_key(prefix)
    expires = (_now() + timedelta(days=expires_days)).isoformat() if expires_days else None
    store.data["licenses"][_hash(key)] = {
        "product": product, "order": order, "email": email, "seats": seats,
        "devices": {}, "issued_at": _now().isoformat(), "expires_at": expires,
        "revoked": False, "key_hint": f"{prefix.upper()}-…{key[-2:]}",
    }
    store.save()
    return key


def _lookup(store: Store, key: str) -> dict | None:
    if not key_well_formed(key):
        return None
    return store.data["licenses"].get(_hash(key))


def _status(lic: dict) -> str:
    if lic["revoked"]:
        return "revoked"
    if lic.get("expires_at") and datetime.fromisoformat(lic["expires_at"]) <= _now():
        return "expired"
    return "active"


def activate(store: Store, key: str, device: str) -> tuple[bool, str]:
    lic = _lookup(store, key)
    if lic is None:
        return False, "unknown or malformed key"
    status = _status(lic)
    if status != "active":
        return False, f"license is {status}"
    if device in lic["devices"]:
        return True, f"already activated on {device} ({len(lic['devices'])}/{lic['seats']} seats)"
    if len(lic["devices"]) >= lic["seats"]:
        return False, f"seat limit reached ({lic['seats']}); deactivate a device first"
    lic["devices"][device] = _now().isoformat()
    store.save()
    return True, f"activated on {device} ({len(lic['devices'])}/{lic['seats']} seats)"


def deactivate(store: Store, key: str, device: str) -> tuple[bool, str]:
    lic = _lookup(store, key)
    if lic is None:
        return False, "unknown or malformed key"
    if device not in lic["devices"]:
        return False, f"device {device} is not activated"
    del lic["devices"][device]
    store.save()
    return True, f"deactivated {device} ({len(lic['devices'])}/{lic['seats']} seats)"


def verify(store: Store, key: str, device: str | None = None) -> tuple[bool, str]:
    lic = _lookup(store, key)
    if lic is None:
        return False, "unknown or malformed key"
    status = _status(lic)
    if status != "active":
        return False, f"license is {status}"
    if device and device not in lic["devices"]:
        return False, f"not activated on {device}"
    return True, f"active: {lic['product']} for {lic['email']} ({len(lic['devices'])}/{lic['seats']} seats)"


def revoke_order(store: Store, order: str) -> int:
    count = 0
    for lic in store.data["licenses"].values():
        if lic["order"] == order and not lic["revoked"]:
            lic["revoked"] = True
            count += 1
    if count:
        store.save()
    return count


def issue_token(store: Store, order: str, product: str,
                ttl_hours: float = 72, max_uses: int = 3) -> str:
    token = "dl_" + secrets.token_urlsafe(24)
    store.data["tokens"][_hash(token)] = {
        "order": order, "product": product, "uses_left": max_uses,
        "expires_at": (_now() + timedelta(hours=ttl_hours)).isoformat(),
    }
    store.save()
    return token


def redeem_token(store: Store, token: str) -> tuple[bool, str]:
    record = store.data["tokens"].get(_hash(token))
    if record is None:
        return False, "unknown token"
    if datetime.fromisoformat(record["expires_at"]) <= _now():
        return False, "token expired"
    if record["uses_left"] <= 0:
        return False, "token uses exhausted"
    record["uses_left"] -= 1
    store.save()
    return True, f"download allowed: {record['product']} ({record['uses_left']} uses left)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default="licenses.json", help="state file (default licenses.json)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("issue", help="issue a license key for an order (printed once)")
    p.add_argument("--product", required=True)
    p.add_argument("--order", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--seats", type=int, default=1)
    p.add_argument("--expires-days", type=int)
    p.add_argument("--prefix", default="LIC")

    for name, help_text in [("activate", "activate a key on a device"),
                            ("deactivate", "free a seat"),
                            ("verify", "check a key (optionally for a device)")]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("key")
        p.add_argument("--device", required=(name != "verify"))

    p = sub.add_parser("revoke-order", help="revoke every license for an order (refund)")
    p.add_argument("--order", required=True)

    p = sub.add_parser("token", help="issue an expiring download token for an order")
    p.add_argument("--order", required=True)
    p.add_argument("--product", required=True)
    p.add_argument("--ttl-hours", type=float, default=72)
    p.add_argument("--max-uses", type=int, default=3)

    p = sub.add_parser("redeem", help="redeem a download token")
    p.add_argument("token")

    sub.add_parser("list", help="list licenses (hashes and hints only, never full keys)")
    ns = parser.parse_args(argv)
    store = Store(Path(ns.db))

    try:
        if ns.cmd == "issue":
            print(issue(store, ns.product, ns.order, ns.email,
                        ns.seats, ns.expires_days, ns.prefix))
            return 0
        if ns.cmd == "activate":
            ok, msg = activate(store, ns.key, ns.device)
        elif ns.cmd == "deactivate":
            ok, msg = deactivate(store, ns.key, ns.device)
        elif ns.cmd == "verify":
            ok, msg = verify(store, ns.key, ns.device)
        elif ns.cmd == "revoke-order":
            count = revoke_order(store, ns.order)
            print(f"revoked {count} license(s) for order {ns.order}")
            return 0 if count else 1
        elif ns.cmd == "token":
            print(issue_token(store, ns.order, ns.product, ns.ttl_hours, ns.max_uses))
            return 0
        elif ns.cmd == "redeem":
            ok, msg = redeem_token(store, ns.token)
        elif ns.cmd == "list":
            for lic in store.data["licenses"].values():
                print(f"{lic['key_hint']}  {lic['product']}  order={lic['order']}  "
                      f"{lic['email']}  {len(lic['devices'])}/{lic['seats']} seats  {_status(lic)}")
            return 0
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
