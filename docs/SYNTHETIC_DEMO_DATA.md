# Synthetic restaurant-chain demo data

The development seed creates the same tenant-isolated fictional operating world
for `northstar-demo` and `southwind-demo`. It is additive and idempotent: it
does not delete incidents, imports, or user-created records.

Run it with:

```sh
make seed-operational
```

## Operating footprint

- Bengaluru central kitchen and dry-goods warehouse
- Mumbai central kitchen
- Outlets in Bengaluru, Mumbai, Hyderabad, New Delhi, Pune, and Chennai

## Supply and menu data

- Six suppliers, including produce, spices, dairy, staples, and oil vendors
- Eight supplier products and ingredient mappings
- Nine batches, purchase references, goods receipts, stock balances, inventory events, and transfers
- Seven active menu items spanning curry, biryani, salad, paneer, yogurt rice, and tomato rice dishes

The original `CM-2401-R` coconut-milk recall scenario remains unchanged for
traceability and gold-truth evaluation. `CM-2402-SAFE` remains an expected
exclusion. The added batches are ordinary operating data for richer demos,
not additional recall scenarios.
