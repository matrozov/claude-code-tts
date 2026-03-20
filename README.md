# claude-code-tts

Automatically reads [Claude Code](https://claude.ai/claude-code) responses aloud using Edge TTS (Microsoft) — for the benefit of miserable humans.

Works on Windows via Claude Code hooks: captures the assistant's text from the session transcript and sends it to a long-running TTS daemon.

> 🇷🇺 [Русская версия](README.ru.md)

## How it works

```
Claude Code → Stop/PreToolUse hook → hook.py → named pipe → daemon.py → Edge TTS → ffplay
```

- **`hook.py`** — Claude Code hook. Reads new assistant text blocks from the transcript, strips markdown, and sends them to the daemon. Fires on every response and before every tool call (PreToolUse), so speech can start before the response is fully complete.
- **`daemon.py`** — long-running background process. Receives text via a Windows named pipe (`\\.\pipe\claude_code_tts`), synthesizes via Edge TTS, and plays back via ffplay. Two-thread pipeline: the next paragraph is synthesized while the current one is playing.
- **`toggle_tts.py`** — backend for the `/tts` command. Toggles the flag file `~/.claude/tts_output_enabled`.

### Text preprocessing

Not everything Claude writes is worth reading aloud. Before synthesis, `hook.py` filters and transforms the text:

- **Markdown stripping** — headings, bold/italic markers, code blocks, inline code, URLs, and other formatting symbols are removed or simplified so the TTS engine doesn't read raw syntax.
- **Content filtering** — lines that are purely technical (e.g. shell commands, file paths, long code snippets) are dropped entirely rather than being read verbatim.
- **Symbol and abbreviation expansion** — common shorthand is replaced with its spoken form before synthesis. Examples:
  - `~42` → "approximately 42"
  - `v3` → "version 3"
  - `vs.` → "versus"
  - `e.g.` → "for example", `i.e.` → "that is", `etc.` → "and so on"
  - `256 MB` → "256 megabytes", `1.5 GHz` → "1.5 gigahertz", `100 ms` → "100 milliseconds"

Replacements are language-aware: the language is read from `~/.claude/settings.json` and the corresponding rules are loaded from `replacements/en.py` or `replacements/ru.py`.

## Requirements

- Windows
- Python 3.9+
- [ffmpeg](https://ffmpeg.org/download.html) with `ffplay` in PATH
- Internet connection (Edge TTS is a cloud service)

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/matrozov/claude-code-tts.git
cd claude-code-tts
```

### 2. Create a venv and install dependencies

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

### 3. Add hooks to `~/.claude/settings.json`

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

Replace `C:/path/to/claude-code-tts` with the actual path to the project folder.

### 4. Add the `/tts` command (optional)

Create `~/.claude/commands/tts.md`:

```markdown
Toggle TTS voice output on or off.

Run the following command and tell the user the output:

```
C:/path/to/claude-code-tts/.venv/Scripts/python.exe C:/path/to/claude-code-tts/toggle_tts.py
```

Do not ask for confirmation.
```

Also add a permission to `~/.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "Bash(C:/path/to/claude-code-tts/.venv/Scripts/python.exe C:/path/to/claude-code-tts/toggle_tts.py)"
    ]
  }
}
```

### 5. Enable TTS

Create the flag file manually or via the `/tts` command in Claude Code:

```bash
type nul > %USERPROFILE%\.claude\tts_output_enabled
```

## Playback controls

| Hotkey | Action |
|--------|--------|
| `Ctrl+Alt+→` | Skip current paragraph |
| `Ctrl+Alt+↓` | Stop all playback, clear queue |
| `Ctrl+Alt+←` | Pause / resume (also auto-resumes when new text arrives) |

Hotkeys are configurable via `HOTKEY_SKIP`, `HOTKEY_STOP`, `HOTKEY_PAUSE` constants in `daemon.py`. Format follows the [keyboard](https://github.com/boppreh/keyboard) library notation (e.g. `ctrl+alt+right`).

## Configuration

Constants at the top of `daemon.py`:

| Parameter | Description | Default |
|-----------|-------------|---------|
| `EDGE_VOICE` | Edge TTS voice name | `ru-RU-DmitryNeural` |
| `PLAYBACK_SPEED` | Playback speed (`atempo`) | `1.5` |
| `IDLE_TIMEOUT` | Seconds of inactivity before daemon exits | `1800` (30 min) |

To enable debug logging (synthesis/playback timings), set the environment variable:

```
TTS_DEBUG=1
```

### Edge TTS voices

Edge TTS provides neural voices for many languages. A few examples:

| Voice | Language | Gender |
|-------|----------|--------|
| `en-US-AriaNeural` | English (US) | Female |
| `en-US-GuyNeural` | English (US) | Male |
| `en-GB-SoniaNeural` | English (UK) | Female |
| `en-GB-RyanNeural` | English (UK) | Male |
| `ru-RU-SvetlanaNeural` | Russian | Female |
| `ru-RU-DariyaNeural` | Russian | Female |
| `ru-RU-DmitryNeural` | Russian | Male |
| `de-DE-KatjaNeural` | German | Female |
| `de-DE-ConradNeural` | German | Male |
| `fr-FR-DeniseNeural` | French | Female |
| `fr-FR-HenriNeural` | French | Male |
| `es-ES-ElviraNeural` | Spanish (ES) | Female |
| `zh-CN-XiaoxiaoNeural` | Chinese (Mandarin) | Female |
| `ja-JP-NanamiNeural` | Japanese | Female |

Full list: `edge-tts --list-voices`
