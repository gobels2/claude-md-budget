"""Write a message to the outbox. A separate job sends it."""


def outbox_row(order_id, event, text):
    return {"key": (order_id, event), "text": text}
