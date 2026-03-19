#!/usr/bin/env python3
"""
Переключает флаг TTS.

Используется как backend для скилла /tts в Claude Code.
При включении Stop-хук прочитает ответ из транскрипта и отправит демону.
"""

import os
import sys

# Принудительно UTF-8, чтобы кириллица не ломалась в терминале Claude Code
sys.stdout.reconfigure(encoding='utf-8')

FLAG_FILE = os.path.expanduser(r'~\.claude\tts_output_enabled')

if os.path.exists(FLAG_FILE):
    os.remove(FLAG_FILE)
    print('TTS отключён.')
else:
    open(FLAG_FILE, 'w').close()
    print('TTS включён.')
