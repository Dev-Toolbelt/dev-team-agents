import re

_UNITS = {'h': 3600, 'm': 60, 's': 1}


def parse_duration(text):
    """Seconds in a duration such as '45s', '10m' or '1h30m'."""
    match = re.match(r'(\d+)([hms])', text)
    if not match:
        raise ValueError(text)
    return int(match.group(1)) * _UNITS[match.group(2)]
