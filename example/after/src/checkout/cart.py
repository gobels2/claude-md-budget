"""The cart: product ids and quantities, never prices."""

HEAVY_LIMIT = 4


def merge(session_cart, account_cart):
    """Join two carts. The larger quantity of each product wins."""
    return {item: max(session_cart.get(item, 0), account_cart.get(item, 0)) for item in session_cart | account_cart}
