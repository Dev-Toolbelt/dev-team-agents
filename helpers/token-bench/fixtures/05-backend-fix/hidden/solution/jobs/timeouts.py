import re

_UNITS = {'h': 3600, 'm': 60, 's': 1}


def parse_duration(text):
    """Seconds in a duration such as '45s', '10m' or '1h30m'."""
    if not re.fullmatch(r'(?:\d+[hms])+', text):
        raise ValueError(text)
    return sum(int(n) * _UNITS[u] for n, u in re.findall(r'(\d+)([hms])', text))
