"""
Text replacement patterns for English.

Each entry is a (pattern, replacement) tuple compatible with re.sub():
  - replacement can be a string (with backreferences like \\1) or a callable(match) -> str
  - use inline flags for options: (?i) for case-insensitive
"""

import re

from replacements.common import NUM, unit_replacer


def _agree(singular: str, plural: str = ''):
    """
    Returns an agree function for English singular/plural.

    - singular: word form for exactly 1 (e.g. 'second')
    - plural: word form for other counts; defaults to singular + 's'
    """
    resolved_plural = plural or singular + 's'

    def agree(number_str: str) -> str:
        use_plural = '.' in number_str or ',' in number_str or number_str != '1'
        return resolved_plural if use_plural else singular

    return agree


def _u(singular: str, plural: str = '', suffix: str = ''):
    """Shorthand for unit_replacer(_agree(singular, plural), suffix)."""
    return unit_replacer(_agree(singular, plural), suffix)


# Order matters: compound units (GB/s, GHz) before simple ones (GB, Hz).
_UNIT_PATTERNS = [
    # Data transfer rates
    (NUM + r'\s*GB/s\b',     _u('gigabyte per second',  'gigabytes per second')),
    (NUM + r'\s*Gbps\b',     _u('gigabit per second',   'gigabits per second')),
    (NUM + r'\s*MB/s\b',     _u('megabyte per second',  'megabytes per second')),
    (NUM + r'\s*Mbps\b',     _u('megabit per second',   'megabits per second')),
    (NUM + r'\s*KB/s\b',     _u('kilobyte per second',  'kilobytes per second')),
    (NUM + r'\s*Kbps\b',     _u('kilobit per second',   'kilobits per second')),
    # Storage (before Hz so B in GB/MB/KB doesn't conflict)
    (NUM + r'\s*[Tt][Bb]\b', _u('terabyte')),
    (NUM + r'\s*[Gg][Bb]\b', _u('gigabyte')),
    (NUM + r'\s*[Mm][Bb]\b', _u('megabyte')),
    (NUM + r'\s*[Kk][Bb]\b', _u('kilobyte')),
    # Frequency (invariant plural)
    (NUM + r'\s*GHz\b',      _u('gigahertz', 'gigahertz')),
    (NUM + r'\s*MHz\b',      _u('megahertz', 'megahertz')),
    (NUM + r'\s*kHz\b',      _u('kilohertz', 'kilohertz')),
    (NUM + r'\s*Hz\b',       _u('hertz',     'hertz')),
    # Time (ms/ns before s to avoid matching the lone 's')
    (NUM + r'\s*ms\b',       _u('millisecond')),
    (NUM + r'\s*ns\b',       _u('nanosecond')),
    (NUM + r'\s*min\b',      _u('minute')),
    (NUM + r'\s*h\b',        _u('hour')),
    (NUM + r'\s*s\b',        _u('second')),
]

PATTERNS = [
    # Emoji
    ('✅',                  'done'),

    # Tilde before a number → "approximately"
    (r'~(\d)',              r'approximately \1'),

    # Version numbers: v2 → version 2
    (r'\bv(\d+)\b',        r'version \1'),

    # vs / VS → versus
    (r'(?i)\bvs\.?\b',     'versus'),

    # Common abbreviations
    (r'\be\.g\.',          'for example'),
    (r'\bi\.e\.',          'that is'),
    (r'\betc\.',           'and so on'),
    (r'\bN/A\b',           'not applicable'),

    # Unit patterns
    *_UNIT_PATTERNS,
]
