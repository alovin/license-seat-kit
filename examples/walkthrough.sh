#!/bin/sh
# End-to-end walkthrough against a throwaway database.
set -eu
cd "$(dirname "$0")/.."
DB="$(mktemp -u)/licenses.json"
mkdir -p "$(dirname "$DB")"

KEY=$(python3 license_seat_kit.py --db "$DB" issue \
  --product "Widget Pro" --order ord_1001 --email buyer@example.com --seats 2)
echo "issued: $KEY"
python3 license_seat_kit.py --db "$DB" activate "$KEY" --device laptop
python3 license_seat_kit.py --db "$DB" activate "$KEY" --device desktop
python3 license_seat_kit.py --db "$DB" verify "$KEY" --device laptop
TOKEN=$(python3 license_seat_kit.py --db "$DB" token \
  --order ord_1001 --product "Widget Pro" --ttl-hours 72 --max-uses 3)
python3 license_seat_kit.py --db "$DB" redeem "$TOKEN"
python3 license_seat_kit.py --db "$DB" list
# Refund: revoke everything tied to the order.
python3 license_seat_kit.py --db "$DB" revoke-order --order ord_1001
python3 license_seat_kit.py --db "$DB" verify "$KEY" || echo "verify after refund correctly failed"
