---
paths:
  - "src/checkout/**/*.py"
  - "tests/test_cart.py"
---

# Checkout

## Cart

- A cart belongs to a browser session until the customer signs in. Then the two carts merge, and the larger quantity
  of each product wins.
- The cart keeps the product id and the quantity. It never keeps a price. Read the price again at each step.
- A product that left the catalogue stays in the cart with the label "no longer sold", and blocks the payment button.
- The quantity of a heavy bag of food has a limit of 4 for each order, because of the courier. The limit is in
  `cart.py`, in `HEAVY_LIMIT`. Do not repeat the number in a template.

## Coupons

- One coupon for each order. A second coupon replaces the first one, and the page says so.
- A coupon applies to the products and never to the delivery.
- Round the discount down to a whole cent, one time, on the total. Do not round for each line.
- A coupon expires at midnight in the time zone of the shop, not in UTC.

## Payment

- `payment.py` has two steps: authorise, then capture. Capture only after the stock reservation succeeded.
- Each call to the payment provider has an idempotency key made from the order id and the step. A retry uses the same
  key. A new key charges the customer two times.
- A timeout is not a refusal. Read the state of the payment before you show an error.
- Test cards only in tests. The fake provider is in `tests/test_cart.py`.

## Refunds

- A refund goes back to the same payment. Never create a new payment with a negative value.
- A partial refund names its lines. The sum of the refunds of an order never goes over the captured value.
- Opened food is not returned to the stock. Write the reason `opened` in the refund.
