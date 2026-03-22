#!/usr/bin/env python3
"""
TTS-хук для Claude Code (Stop и PreToolUse хуки).

Читает новые текстовые блоки ассистента из транскрипта (с момента последнего
вызова хука) и отправляет их TTS-демону. Позиция отслеживается в файле
состояния, чтобы не дублировать уже озвученный текст.

Активируется только если существует файл-флаг ~/.claude/tts_output_enabled.
"""

import importlib
import json
import os
import re
import subprocess
import sys
import time

import win32file
import pywintypes

PROJECT_DIR   = os.path.dirname(os.path.abspath(__file__))

# Позволяет импортировать пакет replacements из папки проекта
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

# pythonw.exe запускает демон без окна консоли; python.exe — запасной вариант.
# Берём интерпретатор того же Python, которым запущен сам хук.
_PYTHON_DIR  = os.path.dirname(sys.executable)
VENV_PYTHONW = os.path.join(_PYTHON_DIR, 'pythonw.exe')
VENV_PYTHON  = sys.executable
DAEMON_SCRIPT = os.path.join(PROJECT_DIR, 'daemon.py')

# Расширенное логирование (тайминги хука). Включить: TTS_DEBUG=1.
DEBUG = os.environ.get('TTS_DEBUG') == '1'

FLAG_FILE  = os.path.expanduser(r'~\.claude\tts_output_enabled')
LOG_FILE   = os.path.expanduser(r'~\.claude\tts_hook.log')
STATE_FILE = os.path.expanduser(r'~\.claude\tts_position.json')
PIPE_NAME  = r'\\.\pipe\claude_code_tts'

# Сколько секунд ждать готовности демона после запуска
DAEMON_START_TIMEOUT = 60


def log(message: str) -> None:
    timestamp = time.strftime('%H:%M:%S')
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(f'[{timestamp}] {message}\n')


def log_debug(message: str) -> None:
    """Пишет в лог только если включён DEBUG-режим (TTS_DEBUG=1)."""
    if DEBUG:
        log(message)


def _process_inline_code(match: re.Match) -> str:
    """
    Решает, что читать вместо инлайн-кода.

    - match: совпадение регулярного выражения для `...`

    Правила:
    - URL (http://, https://, ftp://) → пропускаем
    - Путь с разделителями (/ или \\) → читаем только имя файла
    - Длиннее 40 символов → пропускаем (скорее всего команда или сложное выражение)
    - Всё остальное (числа, короткие имена, идентификаторы) → читаем как есть
    """
    content = match.group(1).strip()

    # URL — не читаем
    if re.match(r'https?://', content) or re.match(r'ftp://', content):
        return ''

    # Слишком длинная строка — скорее всего команда или сложное выражение
    # (проверяем до пути, чтобы длинные команды с URL внутри тоже отсекались)
    if len(content) > 40:
        return ''

    # Путь с разделителями — берём только имя файла
    if '/' in content or '\\' in content:
        basename = os.path.basename(content.replace('\\', '/'))
        return basename if basename else ''

    return content


def _load_language_patterns() -> list:
    """
    Загружает паттерны текстовых замен для языка из настроек Claude Code.

    Читает поле language из ~/.claude/settings.json. При отсутствии файла
    или ошибке чтения использует английский как язык по умолчанию.
    Возвращает пустой список если модуль для языка не найден.
    """
    settings_path = os.path.expanduser(r'~\.claude\settings.json')
    language = 'English'
    try:
        with open(settings_path, 'r', encoding='utf-8') as f:
            language = json.load(f).get('language', 'English')
    except Exception:
        pass

    lang_code = 'ru' if 'Russian' in language else 'en'
    try:
        module = importlib.import_module(f'replacements.{lang_code}')
        return module.PATTERNS
    except Exception:
        return []


def strip_markdown(text: str, patterns: list) -> str:
    """
    Убирает markdown-разметку перед передачей в TTS и применяет языковые замены.

    - text: исходный текст с возможной markdown-разметкой
    - patterns: список (pattern, replacement) из языкового модуля replacements/
    """
    # Блоки кода — полностью удаляем
    text = re.sub(r'```[\s\S]*?```', '', text)
    # Инлайн-код — обрабатываем по правилам (URL пропускаем, пути сокращаем, короткое читаем)
    text = re.sub(r'`([^`]+)`', _process_inline_code, text)
    # Заголовки
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
    # Жирный и курсив
    text = re.sub(r'\*{1,3}([^*\n]+)\*{1,3}', r'\1', text)
    text = re.sub(r'_{1,3}([^_\n]+)_{1,3}', r'\1', text)
    # Ссылки — оставляем текст ссылки, URL пропускаем
    text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', text)
    # Маркеры списков
    text = re.sub(r'^\s*[-*+]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*\d+\.\s+', '', text, flags=re.MULTILINE)
    # Строки таблиц — пропускаем
    text = re.sub(r'^\|.*\|$', '', text, flags=re.MULTILINE)
    # Языковые замены (символы, аббревиатуры, единицы измерения)
    for pattern, replacement in patterns:
        text = re.sub(pattern, replacement, text)
    # Множественные пустые строки
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def load_state() -> dict:
    """Загружает состояние позиций по транскриптам из файла."""
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_state(state: dict) -> None:
    """Сохраняет состояние позиций в файл."""
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(state, f)


def collect_new_text(transcript_path: str, from_line: int) -> tuple[list[str], int]:
    """
    Читает новые текстовые блоки ассистента из транскрипта.

    - transcript_path: путь к JSONL-файлу сессии
    - from_line: номер строки, с которой начинать чтение (0 = с начала)

    Возвращает (список текстовых блоков, итоговое число строк в файле).
    """
    parts: list[str] = []
    current_line = 0

    with open(transcript_path, 'r', encoding='utf-8') as f:
        for raw_line in f:
            current_line += 1
            if current_line <= from_line:
                continue

            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                entry = json.loads(raw_line)
            except json.JSONDecodeError:
                continue

            message = entry.get('message', {})
            if message.get('role') != 'assistant':
                continue

            content = message.get('content', [])
            if not isinstance(content, list):
                continue

            text_parts = [
                block['text']
                for block in content
                if block.get('type') == 'text' and block.get('text', '').strip()
            ]
            parts.extend(text_parts)

    return parts, current_line


def _try_send(text: str) -> bool:
    """
    Пытается подключиться к пайпу демона и отправить текст.

    Возвращает True при успехе, False если демон недоступен.
    """
    try:
        handle = win32file.CreateFile(
            PIPE_NAME,
            win32file.GENERIC_WRITE,
            0, None,
            win32file.OPEN_EXISTING,
            0, None,
        )
        win32file.WriteFile(handle, text.encode('utf-8'))
        win32file.CloseHandle(handle)
        return True
    except pywintypes.error:
        return False


def send_to_daemon(text: str) -> None:
    """
    Отправляет текст демону, при необходимости запуская его.

    Если демон не запущен, стартует его как отдельный процесс и ждёт
    появления пайпа до DAEMON_START_TIMEOUT секунд.
    """
    if _try_send(text):
        return

    log('daemon not running, starting...')
    # pythonw.exe запускает процесс без окна консоли
    python_exe = VENV_PYTHONW if os.path.exists(VENV_PYTHONW) else VENV_PYTHON
    subprocess.Popen(
        [python_exe, DAEMON_SCRIPT],
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    deadline = time.monotonic() + DAEMON_START_TIMEOUT
    while time.monotonic() < deadline:
        time.sleep(1.0)
        if _try_send(text):
            return

    log('daemon start timeout')


def main() -> None:
    hook_start = time.time()

    try:
        raw = sys.stdin.read()
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as e:
        log(f'JSON parse error: {e}')
        return

    transcript_path = data.get('transcript_path')
    if not transcript_path or not os.path.exists(transcript_path):
        return

    state = load_state()
    from_line = state.get(transcript_path, 0)

    parts, last_line = collect_new_text(transcript_path, from_line)

    # Позицию обновляем всегда — даже когда TTS выключен, чтобы при
    # повторном включении не воспроизводился текст, накопленный в паузе.
    state[transcript_path] = last_line
    save_state(state)

    if not os.path.exists(FLAG_FILE):
        return

    if not parts:
        return

    patterns = _load_language_patterns()
    text = strip_markdown('\n\n'.join(parts), patterns)
    if not text:
        return

    log_debug(f'hook elapsed: {time.time() - hook_start:.3f}s | {text[:40]!r}')

    try:
        send_to_daemon(text)
    except Exception as e:
        log(f'send error: {e}')


if __name__ == '__main__':
    main()
