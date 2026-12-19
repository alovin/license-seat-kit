# license-seat-kit

License keys with seat limits, expiring download tokens and refund
revocation — the half of selling software that comes *after* checkout —
as one offline Python file you own. No account, no server, no percentage
of your sales.

Feed it orders from wherever you already sell (Stripe, Lemon Squeezy,
Polar, a spreadsheet) and it handles delivery bookkeeping:

- **Issue** a human-readable key per order (`WID-XXXX-XXXX-XXXX-CC`, no
  0/O or 1/I/L lookalikes, built-in checksum so typos fail fast). The key
  is printed once; only its SHA-256 hash is stored, so a leaked database
  leaks no usable keys.
- **Activate** on a limited number of devices; re-activating the same
  device is idempotent and never eats a second seat. **Deactivate** to
  free a seat when a buyer replaces a machine.
- **Verify** a key (optionally bound to a device) from your app or a
  support script; expired and revoked licenses fail with a clear reason.
- **Download tokens** that expire (default 72 h) and cap redemptions
  (default 3), also stored only as hashes.
- **Revoke by order** when a refund lands: every license for that order
  stops verifying immediately.

## Usage

```sh
python3 license_seat_kit.py --db licenses.json issue \
  --product "Widget Pro" --order ord_1001 --email buyer@example.com --seats 2
# WID-… (printed once — email it to the buyer)

python3 license_seat_kit.py --db licenses.json activate WID-… --device laptop
python3 license_seat_kit.py --db licenses.json verify   WID-… --device laptop
python3 license_seat_kit.py --db licenses.json token --order ord_1001 --product "Widget Pro"
python3 license_seat_kit.py --db licenses.json redeem dl_…
python3 license_seat_kit.py --db licenses.json revoke-order --order ord_1001   # refund
python3 license_seat_kit.py --db licenses.json list   # hints only, never full keys
```

Exit codes: `0` success, `1` refused (seat limit, revoked, expired,
exhausted token), `2` bad input. See `examples/walkthrough.sh` for the
full loop. State is a single JSON file written atomically — back it up
like any other business record.

## Honest boundaries

This is bookkeeping, not DRM: a determined user can patch a client-side
check, and offline verification can't see a revocation until it next
talks to something holding the database. For hosted enforcement, put
`verify` behind your own tiny endpoint. Payment webhooks, customer
portals and GitHub/Drive access grants are deliberately out of scope.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

## Inspiration

Clean-room reimplementation of the core idea behind
[Keyplar](https://www.producthunt.com/products/keyplar)
(Product Hunt, 2026-12-17, #12), which delivers license keys, downloads
and access grants after a Stripe checkout. This project is an
independent, self-hosted, offline take on the same workflow, with
original code and no Keyplar assets. MIT licensed.
