---
paths:
  - "src/stock/**/*.py"
  - "tests/test_stock.py"
---

# Stock

## Counts

- The table `movements` is the truth. The number in `products.on_hand` is a cache, and `rebuild_counts()` makes it again.
- Never update `on_hand` by hand. Add a movement with a reason: `sale`, `return`, `delivery`, `count` or `expired`.
- A count below zero is allowed for one case: a sale in the physical shop while the network is down. Any other case
  raises an error.

## Reservations

- A reservation holds the units for 15 minutes. The number is in `reservations.py`, in `HOLD_MINUTES`.
- Release a reservation when the payment fails, when the customer empties the cart, and when the time ends.
- Reserve all lines of an order in one transaction. Half of an order is never reserved.

## Expiry dates

- Food has a batch and an expiry date. Sell the batch that expires first.
- A batch with fewer than 30 days left does not go in an online order. The physical shop can still sell it.
- A bed or a toy has no batch. Do not add an empty one to make a query shorter.

## Supplier orders

- `suggest_order()` proposes quantities. A person sends the order. No code sends one.
- The suggestion uses the sales of the last 8 weeks, without the weeks when the product was out of stock.
- Suppliers sell in full boxes. Round up to a box, and show the units and the boxes.
