# Coupon validation

- **AC-1** Given an unknown code, when it is validated, then it is rejected.
- **AC-2** Given a coupon whose expiry date is today, when it is validated today, then it is accepted.
- **AC-3** Given an order total of exactly 5000 cents, when a coupon is validated, then it is accepted (the minimum is 5000 cents, inclusive).
- **AC-4** Given the code `save10` typed in any letter case, when it is validated, then it matches `SAVE10`.
