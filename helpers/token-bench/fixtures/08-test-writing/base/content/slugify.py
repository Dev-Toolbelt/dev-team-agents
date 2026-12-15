import re
import unicodedata


def slugify(text, max_length=40):
    """URL slug: ASCII, lowercase, words joined by single hyphens, at most max_length characters,
    never ending in a hyphen. Raises ValueError when nothing usable remains."""
    ascii_text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    slug = re.sub(r'[^a-z0-9]+', '-', ascii_text.lower()).strip('-')
    slug = slug[:max_length].rstrip('-')
    if not slug:
        raise ValueError('nothing to slugify')
    return slug
