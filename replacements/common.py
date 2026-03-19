"""
Shared utilities for replacement pattern modules.
"""

import re

# Number pattern: integer or decimal (300, 1.8, 6.2)
NUM = r'(\d+(?:[.,]\d+)?)'


def unit_replacer(agree, suffix: str = ''):
    """
    Creates a re.sub replacement function for a unit of measurement.

    - agree: callable(number_str: str) -> str, returns the correct word form for the number
    - suffix: fixed string appended after the word form (e.g. ' per second', ' в секунду')
    """
    def replacer(match: re.Match) -> str:
        number = match.group(1)
        return f'{number} {agree(number)}{suffix}'
    return replacer
