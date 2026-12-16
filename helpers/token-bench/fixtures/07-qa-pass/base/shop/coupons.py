import datetime

COUPONS = {'SAVE10': datetime.date(2030, 6, 30)}
MINIMUM_CENTS = 5000


def is_valid(code, total_cents, today):
    expires = COUPONS.get(code)
    if expires is None:
        return False
    if not today < expires:
        return False
    return total_cents > MINIMUM_CENTS
