# Install and operate Perch

[Download and checksum](README.md) · [Architecture](ARCHITECTURE.md) · [Testing](TESTING.md)

## Environment

Use an interactive desktop and Python 3.10 or newer. Python 3.10 on Windows is the tested interpreter. A new virtual environment isolates dependencies. Run commands from the directory containing `perch.py`. Do not run as administrator.

### Windows 11

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe perch.py
```

Use the last line to reopen Perch. No PowerShell activation or execution policy change is needed. Qt is the default. If Qt imports fail, Windows can use Tk and pywin32. The fallback can use Windows PowerShell and .NET UI Automation for hosted controls. Restricted policies can limit inspection. Allow desktop microphone access for Live. Expect reduced access to elevated apps and secure desktop prompts.

### macOS and Linux X11

These paths are experimental. See [platform dependencies](requirements.txt). On macOS, allow Accessibility and Input Monitoring for the launching host. Voice needs Microphone access and approved image crops need Screen Recording. PortAudio may be required. Focus uses application PIDs, so windows of one app can be ambiguous.

Linux requires native X11, PortAudio, GObject introspection and distribution AT-SPI bindings such as `python3-pyatspi`. Enable desktop accessibility. Use a distribution Python with access to those bindings. If necessary create the environment with `python3 -m venv --system-site-packages .venv`. Wayland sessions are rejected.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python perch.py
```

## Key and model settings

Enter a user-supplied key from [OpenRouter](https://openrouter.ai/settings/keys) in the masked launch dialog. Cancel to leave the router disconnected. Alternatively supply `OPENROUTER_API_KEY` in the launching process environment. Perch removes that variable from its own environment when reading it. Closing the process ends the in-memory session. Never put a key in chat, a task, a repository file, a screenshot or a command line.

| Purpose | Default model | Setting |
| --- | --- | --- |
| Voice and routine Live decisions | `openai/gpt-realtime-2.1` | Fixed in the app |
| Routine text planning | `deepseek/deepseek-v4.1-flash-1214` | `FAST_UI_MODEL` |
| Complex planning, approved vision and HTTP recovery | `openai/gpt-6.3-astra` | `DEEP_AGENT_MODEL` |

Optional planner overrides go in the process environment or a local ignored `.env` copied from [.env.example](.env.example). Environment values take precedence. Use compatible tool-calling models with image support for vision. The voice model ignores old `REALTIME_VOICE_MODEL` overrides. The badge shows the current route. Both endpoints are fixed to OpenRouter. Upstream providers can vary. Check access, available credit and spending limits before testing. Each connection or decision can incur charges.

## Using the panel

- **Alt+Shift+Space** brings up the panel. Pick deliberate, balanced or fast pointer movement. Use **Guide** before starting for advice and overlays without desktop input.
- **Run** or Enter opens the typed sharing review. Starting a typed request stops Live. Check the request and focus the destination within three seconds of approval. Perch can share window titles and accessible labels across multiple turns. Review image crops and sensitive steps separately. Confirmations apply once.
- **Start Live** authorizes continuous mic sharing and desktop context for the session. Use headphones and wait for **Listening**, which appears after the first audio buffer is sent. With Guide off, supported navigation, labelled clicks, installed-app launches, common shortcuts and literal dictation may proceed automatically. Perch cannot authenticate a speaker. Anyone nearby can issue instructions.
- **Mute** ends Live. A session lasts up to two minutes and can end after 30 idle seconds outside active work. Speech can interrupt a reply or task after the provider detects it. A late event can delay interruption.
- **Stop** or **Ctrl+Shift+Esc** cancels pending work. Windows may also open Task Manager. Rapid pointer movement interrupts outside target selection and modal review. Hold the pointer still after approving. Always inspect the result before trying again.

Hands-free tasks stop if review is required, including for shell execution and image sharing. Submit a separate reviewed text request if appropriate. Treat app content as untrusted. Check recipients, file paths, settings, amounts and form submissions yourself. Risk detection is heuristic.

### Windows targeting

Try “Open Notepad and type hello world” only with a disposable blank document. The voice model may change punctuation or wording. The simple launch-and-dictate path checks blank native Edit or RichEdit controls and can compare the result locally. Nonempty targets stop this path. Custom editors may require planning or review.

Perch resolves a unique AppsFolder registration on the current PC. Use the Start menu display name. Portable apps, localized names, duplicate windows and launchers can prevent a match. Perch checks app identity using registered IDs, executable paths or visible hosted child processes. A single matching candidate may be focused once. Existing windows can also be matched by process metadata. Those hints do not authenticate a publisher. For a Codex new-chat shortcut the app can inspect composer labels. An inaccessible composer can leave the outcome unverified.

The panel tries to move clear without stealing focus. A maximized target may remain partly covered. **Aim** marks a proposed point. **Activate** indicates a Windows accessibility invocation. A uniquely matched enabled button can be activated while your physical mouse stays still. If unsupported before dispatch, a checked shared-pointer click may be used. An uncertain activation is never repeated as a physical click. Dragging, scrolling and custom controls can require the system pointer. Perch has no independent OS mouse or privileged desktop.

## Local MCP

Use one of these commands with your environment's Python. The external server requires a visible local reviewer and no OpenRouter key. For stdio, configure the client to launch Python with the absolute path to `perch.py` and the arguments `--mcp stdio`.

```text
python perch.py --mcp stdio
python perch.py --mcp sse
```

Legacy SSE listens at `http://127.0.0.1:8765/sse` with a per-connection message path. Browser origins are rejected. Keep the unauthenticated port local. Use only trusted clients. Review each call and what the client will receive.

A reviewed `shell_exec` launches an argument vector directly under your account. There is no implicit shell expansion. The program may access files, use the network or start children. Output is discarded. The exit check waits up to ten seconds and the process can continue. Review is not isolation.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Live rejected with 402 | Check available credit, temporary holds, workspace policy and key limits. A positive account balance alone does not establish that a session can start. Text uses separate HTTPS requests. |
| Planner budget countdown | A recognized temporary hold with a numeric retry interval stops Live and blocks requests until the timer expires. No task is replayed. Inspect previous actions first. Restarting clears only the local timer. |
| 401, 403, 404 or 429 | Check the key, account or model access, configured route and rate limits respectively. Access to one model does not prove access to the others. |
| No Listening indicator | Check the default input and output devices, permissions and network. The connection timeout is 15 seconds. After device startup the first buffer has eight seconds, later mic or upload stalls have two seconds. |
| Missing spoken summary | Read the panel. A missing tool acknowledgement can suppress the summary. Do not repeat an action solely because no speech played. |
| Stream interrupted or incomplete | Check what already happened. A disconnect before headers does not prove the provider received nothing. No automatic replay after transfer failure. |
| Target changed or outcome unverified | Check foreground focus, document contents and duplicate windows. Close conflicting assistants. Try Guide first on a clean workspace. |
