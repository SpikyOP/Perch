# Perch

A Python desktop assistant for spoken and typed requests. Perch reads accessible controls, shows where it intends to act and can operate apps through local Model Context Protocol (MCP) tools. One OpenRouter key supplies voice and planning. Windows 11 is the primary development platform.

**[Download Perch v0.2.0 for Python](https://github.com/SpikyOP/Perch/releases/tag/v0.2.0)** · [Setup and troubleshooting](PYTHON.md) · [Architecture](ARCHITECTURE.md) · [Testing](TESTING.md)

Perch is distributed as Python source. Use Python 3.10+ and the dependencies in [requirements.txt](requirements.txt). Extract the ZIP into a fresh folder and launch `perch.py`. The Windows executable has been retired and its download removed. No migration or background service is required.

## Start on Windows

1. Download `Perch-0.2.0-python.zip` and its `.sha256` file from the release while signed into GitHub with repository access.
2. Open PowerShell in the download folder. The following checks the ZIP against the companion checksum and stops on a mismatch.

```powershell
$zip = 'Perch-0.2.0-python.zip'
$expected = ((Get-Content -Raw "$zip.sha256").Trim() -split '\s+')[0]
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected) { throw 'Checksum mismatch' }
Expand-Archive $zip -DestinationPath .
Set-Location Perch-0.2.0
```

3. From the extracted folder or a Git checkout, prepare the environment once. Installation requires network access.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe perch.py
```

Use the last command for subsequent launches. Enter your key only in the masked prompt. The mic starts off. You need [OpenRouter](https://openrouter.ai/) access and available credit. Usage can be billed. For a keyless check use ` .\.venv\Scripts\python.exe perch.py --help`.

## First session

Close sensitive windows and use a disposable document. **Alt+Shift+Space** summons the panel. Set **Guide** before starting if you only want advice and highlights. Guide still shares context.

| Mode | What to do | What can happen |
| --- | --- | --- |
| Typed | Enter “Show me where to change the font”, select **Run**, review sharing and focus the target within three seconds. | Perch sends the request and accessibility data. With Guide off, routine steps may run automatically. Sensitive steps and image crops need separate review. |
| Live | Use headphones, read the disclosure, choose **Start Live** and wait for **Listening**. Try “What can you help me with?” | Continuous microphone audio goes to OpenRouter. With Guide off, supported actions can run hands-free. Nearby voices can direct Perch. Steps requiring review stop hands-free work. |
| Local MCP | Connect a trusted client via [stdio or loopback SSE](PYTHON.md#local-mcp). | Perch provides reviewed desktop tools without using a model key. The client controls what it does with results. |

**Stop** or **Ctrl+Shift+Esc** cancels pending work. Rapid manual pointer movement can also interrupt. Check the target before repeating a request. Sent data and existing changes cannot be recalled.

## What runs where

- **On your computer** the HUD, microphone capture, audio playback, desktop inspection, visual pointer, target checks and input run in the interactive user session. Some Windows buttons support direct activation. Other actions share your mouse and keyboard focus.
- **On OpenRouter and its routed providers** GPT-Realtime 2.1 handles conversation and routine voice steps, DeepSeek handles routine typed planning and GPT-6.3 Astra handles complex goals, approved vision and some recovery. Accessible labels and window titles can contain private data. Live has a two-minute session limit.
- **Offline** the test suite and local MCP server can run once dependencies are present. AI requests require connectivity. There is no bundled local model.

This is a development release. Live voice-to-action, model availability, cost, Qt, macOS and Linux remain incompletely verified. See the [verification record](TESTING.md) before relying on it. Perch is independent and makes no claim of Skydive parity.
