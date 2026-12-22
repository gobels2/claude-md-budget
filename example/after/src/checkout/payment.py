"""Authorise, then capture."""


def idempotency_key(order_id, step):
    return f"{order_id}-{step}"
