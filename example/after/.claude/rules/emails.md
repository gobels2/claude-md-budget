---
paths:
  - "src/emails/**/*.{py,html,txt}"
---

# E-mails

## Voice

- Write to one person. Use "you" and short sentences.
- Use the name of the pet only when the customer gave it to us in their account. Never guess the animal.
- No exclamation mark in a message about a problem, a delay or a refund.
- The subject says what happened: "Your order left the shop", not "Good news".

## Templates

- Each message has a text version and an HTML version. The text version comes first, and the two say the same.
- A template receives values that are ready to show. It does no calculation and no query.
- Every template has a test with a long name, an accent and an empty optional field.
- Links are complete addresses. A relative link does not work in an e-mail.

## Sending

- `send.py` writes to the table `outbox`. A separate job sends the messages. No request waits for an e-mail.
- One order event makes one message. The pair of order id and event is unique in `outbox`.
- An unsubscribed customer still gets messages about an open order, and gets nothing else.
- After 3 failures a message stops and goes to the daily report. Do not add another retry loop.
