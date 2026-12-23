# Perch

A Python desktop assistant for spoken and typed requests. Perch reads accessible controls, shows where it intends to act and can operate apps through local Model Context Protocol (MCP) tools. One OpenRouter key supplies voice and planning. Windows 11 is the primary development platform.

**[Download Perch v0.3.0 for Python](https://github.com/SpikyOP/Perch/releases/tag/v0.3.0)** · [Setup and troubleshooting](PYTHON.md) · [Architecture](ARCHITECTURE.md) · [Testing](TESTING.md)

Perch is distributed as Python source. Use Python 3.10+ and the dependencies in [requirements.txt](requirements.txt). Extract the ZIP into a fresh folder and launch `perch.py`. The Windows executable has been retired and its download removed. No migration or background service is required.

**New in v0.3.0** — Windows Human Mode, local Search OCR, visible pointer feedback and stronger checks before desktop input. [Download main](https://github.com/SpikyOP/Perch/archive/refs/heads/main.zip) for development. The release checksum applies only to the matching release ZIP.

## Before you run Perch

**Perch can click, type and run actions on your real desktop.** A model can choose the wrong control or misunderstand a request. Start in Guide mode with a disposable document, close sensitive windows and supervise every task. Anyone within microphone range can give commands during Live. **Stop** or **Ctrl+Shift+Esc** cancels pending work but cannot undo completed actions.

Run and Live can send requests, window titles and control labels to OpenRouter and its providers. Live also streams microphone audio. Reviewed image requests can include other visible content. Provider charges may apply even if a task fails. Use only devices and data you have permission to control and share.

Copyright © 2026 SpikyOP. Perch is an independent, experimental project distributed under the [Apache License 2.0](LICENSE) without warranty. See the [copyright and disclaimer](COPYRIGHT.md).

## Help test Perch

Try a [manual check](TESTING.md#optional-manual-acceptance-checks) with a disposable document. We particularly welcome Windows Search results across languages and display scales. [Report a reproducible problem](https://github.com/SpikyOP/Perch/issues/new?template=desktop-test.md), [contribute a fix](CONTRIBUTING.md) or [report a vulnerability privately](SECURITY.md).

## Platform compatibility

**Windows 11 is partially tested. macOS and Linux X11 are experimental and untested.** The table describes the current source on main. Only the Windows Tk panel has passed desktop UI checks. End-to-end Live voice control remains unverified on every platform.

| Feature | Windows 11 | macOS | Linux X11 |
| --- | --- | --- | --- |
| Typed AI requests and Live voice | OpenRouter | OpenRouter | OpenRouter |
| Mouse, keyboard and hotkeys | pynput or Win32 fallback | pynput | pynput |
| Accessible controls and window focus | UI Automation and Win32 | Apple Accessibility, app-level focus | AT-SPI and X11 |
| Reviewed screen regions | JPEG crops | JPEG crops with Screen Recording permission | JPEG crops on X11 |
| Floating panel and overlays | Qt or tested Tk fallback | Qt | Qt |
| Launch installed apps by name (`open_app`) | Windows Start menu registrations | Unsupported | Unsupported |
| Activate supported buttons without moving the mouse | UI Automation with Human Mode off | Unsupported | Unsupported |

### Desktop requirements

Use an interactive desktop, Python 3.10+ and the dependencies in `requirements.txt`. AI requests need network access, an OpenRouter key, model access and available credit. Live also needs working audio input and output.

- **Windows 11** — Allow desktop microphone access for Live. Elevated apps and secure desktops can block input. Launch by name requires a unique registered app. Portable apps may be missing.
- **macOS** — Grant Accessibility and Input Monitoring to the host that launches Perch. Allow Microphone for Live and Screen Recording for approved crops. Multiple windows of the same app can be ambiguous.
- **Linux** — Use a native X11 session with desktop accessibility enabled. **Wayland is unsupported.** Install PortAudio, GObject introspection and your distribution's AT-SPI Python bindings (often `python3-pyatspi`). Make sure the chosen interpreter can import `pyatspi`.

## Start on Windows

1. Download `Perch-0.3.0-python.zip` and its `.sha256` file from the release. For main, extract the development ZIP, open PowerShell in the folder containing `perch.py` and skip to step 3.
2. Open PowerShell in the download folder. The following checks the ZIP against the companion checksum and stops on a mismatch.

```powershell
$zip = 'Perch-0.3.0-python.zip'
$expected = ((Get-Content -Raw "$zip.sha256").Trim() -split '\s+')[0]
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected) { throw 'Checksum mismatch' }
Expand-Archive $zip -DestinationPath .
Set-Location Perch-0.3.0
```

3. From the extracted folder or a Git checkout, prepare the environment once. Installation requires network access.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe perch.py
```

Use the last command for subsequent launches. For a keyless check use `.\.venv\Scripts\python.exe perch.py --help`.

## Start on macOS or Linux X11

Extract the Python ZIP and open a terminal in the folder containing `perch.py`. On macOS you may need PortAudio for voice. On Linux, if AT-SPI is installed for the system Python, use `python3 -m venv --system-site-packages .venv` in place of the first command.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python perch.py
```

## First session

**Human Mode is on by default on Windows.** Perch uses visible Windows Search for launches and your shared mouse and keyboard for control. Windows may send app names online according to its search settings. If accessibility labels are missing, Human Mode uses Windows OCR on the upper-left Search results area locally. It stays in Search if it cannot verify a unique app result. It never switches to the Applications folder or presses Enter on an unknown result. Uncheck Human Mode before a task for direct launches and supported accessibility actions. See [Windows targeting](PYTHON.md#windows-targeting).

In Human Mode the pointer stays visible between actions. Perch clears target markings before testing the click location. For an unlabelled area in an app, select **Review text** before Run to allow the planner to request an individually approved crop. Live and hands-free tasks stop on image requests. A verified on-screen label confirms that a specific result appeared. It cannot confirm external effects such as delivery.

Enter your [OpenRouter](https://openrouter.ai/) key in the masked prompt. The mic starts off. Usage can be billed. Close sensitive windows and use a disposable document. **Alt+Shift+Space** summons the panel. Set **Guide** before starting if you only want advice and highlights. Guide still shares context.

| Mode | What to do | What can happen |
| --- | --- | --- |
| Typed | Read the sharing notice, enter a task, press **Run** or Enter and focus the target within three seconds. | Run authorizes sharing the request, accessible controls and window titles for up to 12 turns. With Guide off, routine actions run without prompts. Sensitive steps and images stop the task unless you selected **Review text** before Run. |
| Live | Use headphones, read the disclosure, choose **Start Live** and wait for **Listening**. Try “What can you help me with?” | Continuous microphone audio goes to OpenRouter. With Guide off, supported actions can run hands-free. Nearby voices can direct Perch. Steps requiring review stop hands-free work. |
| Local MCP | Connect a trusted client via [stdio or loopback SSE](PYTHON.md#local-mcp). | Perch provides reviewed desktop tools without using a model key. The client controls what it does with results. |

**Stop** or **Ctrl+Shift+Esc** cancels pending work. Rapid manual pointer movement can also interrupt. Check the target before repeating a request. Sent data and existing changes cannot be recalled.

## What runs where

- **On your computer** the HUD, microphone capture, audio playback, desktop inspection, visual pointer, target checks and input run in the interactive user session. Some Windows buttons support direct activation. Other actions share your mouse and keyboard focus.
- **On OpenRouter and its routed providers** GPT-Realtime 2.1 handles conversation and routine voice steps, DeepSeek handles routine typed planning and GPT-6.3 Astra handles complex goals, approved vision and some recovery. Accessible labels and window titles can contain private data. Live has a two-minute session limit.
- **Offline** the test suite and local MCP server can run once dependencies are present. AI requests require connectivity. There is no bundled local model.

This is a development release. Live voice-to-action, model availability, cost, Qt, macOS and Linux remain incompletely verified. See the [verification record](TESTING.md) before relying on it. Perch is independent and makes no claim of Skydive parity.
