#!/usr/bin/env python3
"""
TTS-демон для Claude Code.

Использует Edge TTS (Microsoft) для синтеза речи. Принимает текст через
именованный пайп Windows (\\.\pipe\claude_code_tts). Текст разбивается на
абзацы и обрабатывается пайплайном из двух потоков:
  - _synthesizer: синтезирует MP3, пока предыдущий абзац воспроизводится
  - _player: воспроизводит готовые MP3 через ffplay

Глобальные хоткеи (настраиваются константами HOTKEY_* в начале файла):
  Ctrl+Alt+Right — пропустить текущий абзац, перейти к следующему
  Ctrl+Alt+Down  — остановить всё воспроизведение, очистить очередь
  Ctrl+Alt+Left  — пауза / снятие паузы
"""

import asyncio
import ctypes
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import win32api
import win32event
import win32file
import win32pipe
import pywintypes
import winerror

PIPE_NAME      = r'\\.\pipe\claude_code_tts'
PLAYBACK_SPEED = 1.5

# ffplay ищется в PATH. Если не найден — демон упадёт с понятной ошибкой при воспроизведении.
FFPLAY_PATH = shutil.which('ffplay') or 'ffplay'
LOG_FILE    = os.path.expanduser(r'~\.claude\tts_daemon.log')

# Расширенное логирование (тайминги синтеза/воспроизведения). Включить: TTS_DEBUG=1.
DEBUG = os.environ.get('TTS_DEBUG') == '1'

# Настройки Edge TTS. Русские голоса:
#   ru-RU-SvetlanaNeural — женский
#   ru-RU-DariyaNeural   — женский
#   ru-RU-DmitryNeural   — мужской
EDGE_VOICE = 'ru-RU-DmitryNeural'

# Таймаут бездействия: демон завершается если не было новых текстов N секунд
IDLE_TIMEOUT = 30 * 60

# Глобальные хоткеи управления воспроизведением.
# Формат строк — как принимает библиотека keyboard: https://github.com/boppreh/keyboard
HOTKEY_SKIP  = 'ctrl+alt+right'
HOTKEY_STOP  = 'ctrl+alt+down'
HOTKEY_PAUSE = 'ctrl+alt+left'

_PROCESS_ALL_ACCESS = 0x1F0FFF


def log(message: str) -> None:
    timestamp = time.strftime('%H:%M:%S')
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(f'[{timestamp}] {message}\n')


def log_debug(message: str) -> None:
    """Пишет в лог только если включён DEBUG-режим (TTS_DEBUG=1)."""
    if DEBUG:
        log(message)


def _suspend_process(process: subprocess.Popen) -> None:
    """Приостанавливает процесс ffplay через NtSuspendProcess."""
    try:
        handle = ctypes.windll.kernel32.OpenProcess(_PROCESS_ALL_ACCESS, False, process.pid)
        ctypes.windll.ntdll.NtSuspendProcess(handle)
        ctypes.windll.kernel32.CloseHandle(handle)
    except Exception:
        pass


def _resume_process(process: subprocess.Popen) -> None:
    """Возобновляет приостановленный процесс ffplay через NtResumeProcess."""
    try:
        handle = ctypes.windll.kernel32.OpenProcess(_PROCESS_ALL_ACCESS, False, process.pid)
        ctypes.windll.ntdll.NtResumeProcess(handle)
        ctypes.windll.kernel32.CloseHandle(handle)
    except Exception:
        pass


class Daemon:
    def __init__(self):
        # Очередь текстовых абзацев для синтеза
        self._text_queue  = queue.Queue()
        # Очередь готовых MP3-файлов для воспроизведения
        self._audio_queue = queue.Queue()
        self._ffplay      = None   # текущий subprocess ffplay
        self._lock        = threading.Lock()
        self._last_activity = time.monotonic()
        # Event для паузы: set = работаем, clear = пауза.
        # Синтезатор и плеер ждут на нём перед началом каждого абзаца.
        self._not_paused  = threading.Event()
        self._not_paused.set()

    # ── Управление воспроизведением ──────────────────────────────────────────

    def skip(self) -> None:
        """Прерывает текущий абзац; очередь продолжается со следующего."""
        with self._lock:
            if self._ffplay and self._ffplay.poll() is None:
                self._ffplay.terminate()

    def stop_all(self) -> None:
        """Очищает обе очереди, снимает паузу и прерывает текущее воспроизведение."""
        # Снимаем паузу, чтобы синтезатор и плеер не зависли на ожидании
        self._not_paused.set()
        while not self._text_queue.empty():
            try:
                self._text_queue.get_nowait()
            except queue.Empty:
                break
        while not self._audio_queue.empty():
            try:
                _, mp3_path = self._audio_queue.get_nowait()
                try:
                    os.remove(mp3_path)
                except Exception:
                    pass
            except queue.Empty:
                break
        self.skip()

    def pause_toggle(self) -> None:
        """Переключает паузу. Приостанавливает или возобновляет текущее воспроизведение и пайплайн."""
        if self._not_paused.is_set():
            self._not_paused.clear()
            with self._lock:
                if self._ffplay and self._ffplay.poll() is None:
                    _suspend_process(self._ffplay)
            log('paused')
        else:
            self._not_paused.set()
            with self._lock:
                if self._ffplay and self._ffplay.poll() is None:
                    _resume_process(self._ffplay)
            log('unpaused')

    # ── Приём и постановка текста в очередь ──────────────────────────────────

    def enqueue(self, text: str) -> None:
        """Разбивает текст на абзацы и добавляет их в очередь синтеза. Снимает паузу если активна."""
        self._last_activity = time.monotonic()
        # Новый текст от пользователя снимает паузу
        if not self._not_paused.is_set():
            self._not_paused.set()
            with self._lock:
                if self._ffplay and self._ffplay.poll() is None:
                    _resume_process(self._ffplay)
            log('unpaused (new text)')
        paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
        for paragraph in paragraphs:
            self._text_queue.put((time.time(), paragraph))
        log(f'received {len(paragraphs)} paragraph(s), queue: {self._text_queue.qsize()}')

    # ── Синтез ───────────────────────────────────────────────────────────────

    def _synthesize(self, text: str, mp3_path: str) -> None:
        """Синтезирует текст через Edge TTS и сохраняет в mp3_path."""
        import edge_tts
        asyncio.run(edge_tts.Communicate(text, EDGE_VOICE).save(mp3_path))

    def _synthesizer(self) -> None:
        """
        Синтезирует абзацы из текстовой очереди и кладёт MP3-пути в audio_queue.

        Работает параллельно с _player: пока воспроизводится абзац N,
        синтезируется абзац N+1, что устраняет паузу между абзацами.
        """
        while True:
            enqueue_time, text = self._text_queue.get()
            # Ждём снятия паузы перед синтезом следующего абзаца
            self._not_paused.wait()
            mp3_path = os.path.join(tempfile.gettempdir(), f'claude_code_tts_{uuid.uuid4().hex}.mp3')
            try:
                t0 = time.time()
                self._synthesize(text, mp3_path)
                log_debug(
                    f'synthesized: +{time.time() - enqueue_time:.3f}s since enqueue, '
                    f'{time.time() - t0:.2f}s synthesis | {text[:40]!r}'
                )
                self._audio_queue.put((enqueue_time, mp3_path))
            except Exception as e:
                log(f'synthesis error: {e}')
                try:
                    os.remove(mp3_path)
                except Exception:
                    pass

    # ── Воспроизведение ───────────────────────────────────────────────────────

    def _player(self) -> None:
        """
        Воспроизводит MP3-файлы из audio_queue через ffplay.

        Удаляет файл после воспроизведения.
        """
        while True:
            enqueue_time, mp3_path = self._audio_queue.get()
            # Ждём снятия паузы перед началом воспроизведения следующего абзаца
            self._not_paused.wait()
            try:
                t0 = time.time()
                log_debug(f'playback started: +{t0 - enqueue_time:.3f}s since enqueue')
                process = subprocess.Popen(
                    [FFPLAY_PATH, '-nodisp', '-autoexit', '-loglevel', 'quiet',
                     '-af', f'atempo={PLAYBACK_SPEED}', mp3_path],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                with self._lock:
                    self._ffplay = process
                process.wait()
                log_debug(f'playback finished: {time.time() - t0:.2f}s')
            except Exception as e:
                log(f'playback error: {e}')
            finally:
                try:
                    os.remove(mp3_path)
                except Exception:
                    pass

    # ── Прочие потоки ─────────────────────────────────────────────────────────

    def _watchdog(self) -> None:
        """Завершает процесс если не было новых текстов дольше IDLE_TIMEOUT секунд."""
        while True:
            time.sleep(60)
            idle = time.monotonic() - self._last_activity
            if idle >= IDLE_TIMEOUT:
                log(f'idle timeout ({IDLE_TIMEOUT // 60} min) — shutting down')
                sys.exit(0)

    def _hotkey_listener(self) -> None:
        """Регистрирует глобальные хоткеи управления воспроизведением."""
        import keyboard
        keyboard.add_hotkey(HOTKEY_SKIP, self.skip)
        keyboard.add_hotkey(HOTKEY_STOP, self.stop_all)
        keyboard.add_hotkey(HOTKEY_PAUSE, self.pause_toggle)
        log(f'hotkeys registered: {HOTKEY_SKIP}=skip, {HOTKEY_STOP}=stop, {HOTKEY_PAUSE}=pause')
        keyboard.wait()

    def _pipe_server(self) -> None:
        """
        Серверный цикл именованного пайпа.

        Каждое подключение клиента — один текстовый блок. Сервер читает
        данные до закрытия соединения, затем ставит текст в очередь.
        """
        while True:
            pipe = win32pipe.CreateNamedPipe(
                PIPE_NAME,
                win32pipe.PIPE_ACCESS_INBOUND,
                win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE | win32pipe.PIPE_WAIT,
                win32pipe.PIPE_UNLIMITED_INSTANCES,
                0, 65536,
                0, None,
            )
            try:
                win32pipe.ConnectNamedPipe(pipe, None)
                chunks = []
                while True:
                    try:
                        _, chunk = win32file.ReadFile(pipe, 65536)
                        if chunk:
                            chunks.append(chunk)
                    except pywintypes.error:
                        # Клиент закрыл соединение — конец блока
                        break
                text = b''.join(chunks).decode('utf-8').strip()
                if text:
                    self.enqueue(text)
            except Exception as e:
                log(f'pipe error: {e}')
            finally:
                try:
                    win32file.CloseHandle(pipe)
                except Exception:
                    pass

    # ── Точка входа ──────────────────────────────────────────────────────────

    def run(self) -> None:
        log('daemon started (Edge TTS pipeline), waiting for connections')

        threading.Thread(target=self._synthesizer, daemon=True).start()
        threading.Thread(target=self._player, daemon=True).start()
        threading.Thread(target=self._hotkey_listener, daemon=True).start()
        threading.Thread(target=self._watchdog, daemon=True).start()

        self._pipe_server()


if __name__ == '__main__':
    # Именованный мьютекс гарантирует единственный экземпляр демона.
    # CreateMutex атомарен — при одновременном запуске нескольких Claude
    # только первый процесс захватит мьютекс, остальные тихо завершатся.
    _mutex = win32event.CreateMutex(None, True, 'claude_code_tts_daemon')
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        sys.exit(0)
    Daemon().run()
