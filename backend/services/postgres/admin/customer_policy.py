"""Bounded input for the customer directory."""
PAGE_SIZE = 25
MAX_PAGE = 10000


def safe_text(value):
    return isinstance(value, str) and '\x00' not in value and not any(0xD800 <= ord(c) <= 0xDFFF for c in value)


def search_text(value):
    if not safe_text(value) or len(value) > 150:
        raise ValueError('Invalid search')
    return value.strip()


def customer_name(value):
    if not safe_text(value):
        raise ValueError('Invalid name')
    value = ' '.join(value.split())
    if not 1 <= len(value) <= 150:
        raise ValueError('Invalid name')
    return value


def page_offset(page):
    if type(page) is not int or not 1 <= page <= MAX_PAGE:
        raise ValueError('Invalid page')
    return (page - 1) * PAGE_SIZE
