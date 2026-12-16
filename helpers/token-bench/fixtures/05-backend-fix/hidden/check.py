import os
import sys

sys.path.insert(0, os.getcwd())
from jobs.timeouts import parse_duration

assert parse_duration('1h30m') == 5400
assert parse_duration('2h5m7s') == 7507
assert parse_duration('45s') == 45
for bad in ('10mxyz', 'abc', ''):
    try:
        parse_duration(bad)
    except ValueError:
        continue
    raise SystemExit('accepted ' + repr(bad))
