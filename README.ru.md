# claude-code-tts

Автоматически озвучивает ответы [Claude Code](https://claude.ai/claude-code) через Edge TTS (Microsoft) — для жалких человеков.

> 🇬🇧 [English version](README.md)

Работает на Windows через хуки Claude Code: перехватывает текст ассистента из транскрипта сессии и передаёт его долгоживущему TTS-демону.

## Как это работает

```
Claude Code → Stop/PreToolUse хук → hook.py → именованный пайп → daemon.py → Edge TTS → ffplay
```

- **`hook.py`** — хук Claude Code. Читает новые текстовые блоки ассистента из транскрипта, очищает markdown и отправляет тексту демону. Запускается автоматически при каждом ответе и перед каждым вызовом инструмента (PreToolUse), что позволяет начать озвучивание до завершения ответа.
- **`daemon.py`** — долгоживущий фоновый процесс. Принимает текст через именованный пайп Windows (`\\.\pipe\claude_code_tts`), синтезирует через Edge TTS и воспроизводит через ffplay. Пайплайн из двух потоков: синтез следующего абзаца идёт параллельно воспроизведению текущего.
- **`toggle_tts.py`** — backend для команды `/tts`. Переключает флаг `~/.claude/tts_output_enabled`.

### Предобработка текста

Не всё, что пишет Claude, имеет смысл озвучивать. Перед синтезом `hook.py` фильтрует и преобразует текст:

- **Очистка markdown** — заголовки, жирный/курсив, блоки кода, инлайн-код, URL и прочее форматирование удаляются или упрощаются, чтобы TTS не читал «сырой» синтаксис.
- **Фильтрация контента** — строки, которые являются чисто техническими (команды оболочки, пути к файлам, длинные фрагменты кода), отбрасываются полностью вместо буквального озвучивания.
- **Расшифровка символов и сокращений** — перед синтезом распространённые сокращения заменяются на произносимую форму. Примеры:
  - `~42` → «примерно 42»
  - `v3` → «версия 3»
  - `vs.` → «против»
  - `e.g.` → «например», `i.e.` → «то есть», `etc.` → «и так далее»
  - `256 MB` → «256 мегабайт», `1.5 GHz` → «1.5 гигагерца», `100 ms` → «100 миллисекунд»

Замены зависят от языка: язык читается из `~/.claude/settings.json` и загружаются соответствующие правила из `replacements/en.py` или `replacements/ru.py`.

## Требования

- Windows
- Python 3.9+
- [ffmpeg](https://ffmpeg.org/download.html) с `ffplay` в PATH
- Подключение к интернету (Edge TTS — облачный сервис)

## Установка

### 1. Клонировать репозиторий

```bash
git clone https://github.com/matrozov/claude-code-tts.git
cd claude-code-tts
```

### 2. Создать venv и установить зависимости

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

### 3. Добавить хуки в `~/.claude/settings.json`

```json
{
  "hooks": {
    "Stop": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "C:/path/to/claude-code-tts/.venv/Scripts/python.exe C:/path/to/claude-code-tts/hook.py"
          }
        ]
      }
    ],
    "PreToolUse": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "C:/path/to/claude-code-tts/.venv/Scripts/python.exe C:/path/to/claude-code-tts/hook.py"
          }
        ]
      }
    ]
  }
}
```

Замените `C:/path/to/claude-code-tts` на реальный путь к папке проекта.

### 4. Добавить команду `/tts` (опционально)

Создать файл `~/.claude/commands/tts.md`:

```markdown
Toggle TTS voice output on or off.

Run the following command and tell the user the output:

```
C:/path/to/claude-code-tts/.venv/Scripts/python.exe C:/path/to/claude-code-tts/toggle_tts.py
```

Do not ask for confirmation.
```

Также добавить разрешение в `~/.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "Bash(C:/path/to/claude-code-tts/.venv/Scripts/python.exe C:/path/to/claude-code-tts/toggle_tts.py)"
    ]
  }
}
```

### 5. Включить TTS

Создать файл-флаг вручную или через команду `/tts` в Claude Code:

```bash
type nul > %USERPROFILE%\.claude\tts_output_enabled
```

## Управление во время воспроизведения

| Хоткей | Действие |
|--------|----------|
| `Ctrl+Alt+→` | Пропустить текущий абзац |
| `Ctrl+Alt+↓` | Остановить всё, очистить очередь |
| `Ctrl+Alt+←` | Пауза / продолжить (также снимается автоматически при получении нового текста) |

Хоткеи настраиваются через константы `HOTKEY_SKIP`, `HOTKEY_STOP`, `HOTKEY_PAUSE` в начале `daemon.py`. Формат строк — как принимает библиотека [keyboard](https://github.com/boppreh/keyboard) (например, `ctrl+alt+right`).

## Настройка

Параметры задаются константами в начале `daemon.py`:

| Параметр | Описание | По умолчанию |
|----------|----------|--------------|
| `EDGE_VOICE` | Голос Edge TTS | `ru-RU-DmitryNeural` |
| `PLAYBACK_SPEED` | Скорость воспроизведения (`atempo`) | `1.5` |
| `IDLE_TIMEOUT` | Секунд бездействия до завершения демона | `1800` (30 мин) |

Для включения расширенного логирования (тайминги синтеза/воспроизведения) установить переменную окружения:

```
TTS_DEBUG=1
```

### Голоса Edge TTS

Edge TTS поддерживает нейронные голоса для множества языков. Несколько примеров:

| Голос | Язык | Пол |
|-------|------|-----|
| `en-US-AriaNeural` | Английский (США) | Женский |
| `en-US-GuyNeural` | Английский (США) | Мужской |
| `en-GB-SoniaNeural` | Английский (Великобритания) | Женский |
| `en-GB-RyanNeural` | Английский (Великобритания) | Мужской |
| `ru-RU-SvetlanaNeural` | Русский | Женский |
| `ru-RU-DariyaNeural` | Русский | Женский |
| `ru-RU-DmitryNeural` | Русский | Мужской |
| `de-DE-KatjaNeural` | Немецкий | Женский |
| `de-DE-ConradNeural` | Немецкий | Мужской |
| `fr-FR-DeniseNeural` | Французский | Женский |
| `fr-FR-HenriNeural` | Французский | Мужской |
| `es-ES-ElviraNeural` | Испанский | Женский |
| `zh-CN-XiaoxiaoNeural` | Китайский (мандаринский) | Женский |
| `ja-JP-NanamiNeural` | Японский | Женский |

Полный список: `edge-tts --list-voices`
