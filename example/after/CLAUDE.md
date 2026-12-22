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

## Rules for one part of the code

The details are in `.claude/rules/`: `checkout.md`, `stock.md` and `emails.md`. Each one loads with the files of its part.
