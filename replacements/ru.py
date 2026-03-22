"""
Text replacement patterns for Russian.

Includes:
  - Russian-specific text substitutions (abbreviations, symbols)
  - Unit patterns for both English abbreviations (GB, MHz, ms) and Russian (мс, ГГц),
    because English unit abbreviations are common in Russian technical texts.

Unit replacements use pymorphy3 for grammatical agreement with numbers.

Each entry is a (pattern, replacement) tuple compatible with re.sub():
  - replacement can be a string (with backreferences like \\1) or a callable(match) -> str
  - use inline flags for options: (?i) for case-insensitive
"""

import pymorphy3

from replacements.common import NUM, unit_replacer

_morph = pymorphy3.MorphAnalyzer()


def _agree(word: str, number_str: str) -> str:
    """
    Склоняет слово под число с помощью pymorphy3.

    - word: слово в именительном падеже единственного числа
    - number_str: строковое представление числа (целое или дробное)

    Дробные числа используют родительный падеж единственного числа (2.5 секунды).
    Целые числа склоняются через make_agree_with_number.
    """
    parsed = _morph.parse(word)[0]
    if '.' in number_str or ',' in number_str:
        inflected = parsed.inflect({'gent', 'sing'})
    else:
        inflected = parsed.make_agree_with_number(int(number_str))
    return inflected.word if inflected else word


def _u(word: str, suffix: str = ''):
    """Shorthand для unit_replacer с русским согласованием."""
    return unit_replacer(lambda n: _agree(word, n), suffix)


# Порядок важен: составные единицы (GB/s, GHz) раньше простых (GB, Hz).
_UNIT_PATTERNS = [
    # Скорость передачи данных
    (NUM + r'\s*GB/s\b',     _u('гигабайт', ' в секунду')),
    (NUM + r'\s*Gbps\b',     _u('гигабит',  ' в секунду')),
    (NUM + r'\s*MB/s\b',     _u('мегабайт', ' в секунду')),
    (NUM + r'\s*Mbps\b',     _u('мегабит',  ' в секунду')),
    (NUM + r'\s*KB/s\b',     _u('килобайт', ' в секунду')),
    (NUM + r'\s*Kbps\b',     _u('килобит',  ' в секунду')),
    # Объём памяти (перед Hz, чтобы B в GB/MB/KB не конфликтовал)
    (NUM + r'\s*[Tt][Bb]\b', _u('терабайт')),
    (NUM + r'\s*[Gg][Bb]\b', _u('гигабайт')),
    (NUM + r'\s*[Mm][Bb]\b', _u('мегабайт')),
    (NUM + r'\s*[Kk][Bb]\b', _u('килобайт')),
    # Частота
    (NUM + r'\s*GHz\b',      _u('гигагерц')),
    (NUM + r'\s*MHz\b',      _u('мегагерц')),
    (NUM + r'\s*kHz\b',      _u('килогерц')),
    (NUM + r'\s*Hz\b',       _u('герц')),
    # Время (мс/нс раньше с, чтобы не захватить одиночную «с»)
    (NUM + r'\s*мс\b',       _u('миллисекунда')),
    (NUM + r'\s*ms\b',       _u('миллисекунда')),
    (NUM + r'\s*нс\b',       _u('наносекунда')),
    (NUM + r'\s*ns\b',       _u('наносекунда')),
    (NUM + r'\s*мин\b',      _u('минута')),
    (NUM + r'\s*min\b',      _u('минута')),
    (NUM + r'\s*ч\b',        _u('час')),
    (NUM + r'\s*h\b',        _u('час')),
    (NUM + r'\s*s\b',        _u('секунда')),
    (NUM + r'\s*с\b',        _u('секунда')),
]

PATTERNS = [
    # Эмодзи
    ('✅',                  'готово'),

    # Тильда перед числом → «примерно»
    (r'~(\d)',              r'примерно \1'),

    # Версии: v2 → версия 2
    (r'\bv(\d+)\b',        r'версия \1'),

    # vs / VS → против
    (r'(?i)\bvs\.?\b',     'против'),

    # Английские сокращения
    (r'\be\.g\.',          'например'),
    (r'\bi\.e\.',          'то есть'),
    (r'\betc\.',           'и так далее'),
    (r'\bN/A\b',           'не применимо'),

    # Русские сокращения
    (r'\bт\.е\.',          'то есть'),
    (r'\bт\.к\.',          'так как'),
    (r'\bт\.д\.',          'и так далее'),
    (r'\bтыс\.\B',         'тысяч'),
    (r'\bмлн\b',           'миллионов'),
    (r'\bмлрд\b',          'миллиардов'),
    (r'\bкол-во\b',        'количество'),

    # Единицы измерения с согласованием по числу
    *_UNIT_PATTERNS,
]
