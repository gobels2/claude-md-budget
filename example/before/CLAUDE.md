# Pet shop

The online shop of an invented pet shop. It sells food, toys and beds for dogs and cats. Python, SQLite, no framework.

## Commands

- Tests: `python -m unittest`
- One test file: `python -m unittest tests.test_cart`

## Layout

- `src/checkout/`: cart, coupons, payment and refunds
- `src/stock/`: counts, reservations and supplier orders
- `src/emails/`: the text of each message to a customer
- `tests/`: one file for each module

## Never

- Never charge a card, send an e-mail or change the live database from a session.
- Never write a customer's name, address or pet name in a log, a test or a commit message.
- Always ask before a refund, and before a change of `src/checkout/payment.py`.
- Never edit a migration that is already in `main`. Add a new one.

## Style

- Money is an integer number of cents. A float in a price is a bug.
- Dates are stored in UTC and shown in the time zone of the shop.
- A function that talks to another service has the name of that service in its name.
- A test names the behaviour: `test_coupon_expires_at_midnight`, not `test_coupon_2`.
- Write the reason for a workaround in a comment, with the date.

## Checkout

### Cart

- A cart belongs to a browser session until the customer signs in. Then the two carts merge, and the larger quantity
  of each product wins.
- The cart keeps the product id and the quantity. It never keeps a price. Read the price again at each step.
- A product that left the catalogue stays in the cart with the label "no longer sold", and blocks the payment button.
- The quantity of a heavy bag of food has a limit of 4 for each order, because of the courier. The limit is in
  `cart.py`, in `HEAVY_LIMIT`. Do not repeat the number in a template.

### Coupons

- One coupon for each order. A second coupon replaces the first one, and the page says so.
- A coupon applies to the products and never to the delivery.
- Round the discount down to a whole cent, one time, on the total. Do not round for each line.
- A coupon expires at midnight in the time zone of the shop, not in UTC.

### Payment

- `payment.py` has two steps: authorise, then capture. Capture only after the stock reservation succeeded.
- Each call to the payment provider has an idempotency key made from the order id and the step. A retry uses the same
  key. A new key charges the customer two times.
- A timeout is not a refusal. Read the state of the payment before you show an error.
- Test cards only in tests. The fake provider is in `tests/test_cart.py`.

### Refunds

- A refund goes back to the same payment. Never create a new payment with a negative value.
- A partial refund names its lines. The sum of the refunds of an order never goes over the captured value.
- Opened food is not returned to the stock. Write the reason `opened` in the refund.

## Stock

### Counts

- The table `movements` is the truth. The number in `products.on_hand` is a cache, and `rebuild_counts()` makes it again.
- Never update `on_hand` by hand. Add a movement with a reason: `sale`, `return`, `delivery`, `count` or `expired`.
- A count below zero is allowed for one case: a sale in the physical shop while the network is down. Any other case
  raises an error.

### Reservations

- A reservation holds the units for 15 minutes. The number is in `reservations.py`, in `HOLD_MINUTES`.
- Release a reservation when the payment fails, when the customer empties the cart, and when the time ends.
- Reserve all lines of an order in one transaction. Half of an order is never reserved.

### Expiry dates

- Food has a batch and an expiry date. Sell the batch that expires first.
- A batch with fewer than 30 days left does not go in an online order. The physical shop can still sell it.
- A bed or a toy has no batch. Do not add an empty one to make a query shorter.

### Supplier orders

- `suggest_order()` proposes quantities. A person sends the order. No code sends one.
- The suggestion uses the sales of the last 8 weeks, without the weeks when the product was out of stock.
- Suppliers sell in full boxes. Round up to a box, and show the units and the boxes.

## E-mails

### Voice

- Write to one person. Use "you" and short sentences.
- Use the name of the pet only when the customer gave it to us in their account. Never guess the animal.
- No exclamation mark in a message about a problem, a delay or a refund.
- The subject says what happened: "Your order left the shop", not "Good news".

### Templates

- Each message has a text version and an HTML version. The text version comes first, and the two say the same.
- A template receives values that are ready to show. It does no calculation and no query.
- Every template has a test with a long name, an accent and an empty optional field.
- Links are complete addresses. A relative link does not work in an e-mail.

### Sending

- `send.py` writes to the table `outbox`. A separate job sends the messages. No request waits for an e-mail.
- One order event makes one message. The pair of order id and event is unique in `outbox`.
- An unsubscribed customer still gets messages about an open order, and gets nothing else.
- After 3 failures a message stops and goes to the daily report. Do not add another retry loop.
