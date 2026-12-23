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
- **Run** or Enter stops Live and authorizes sharing the typed request, window titles and accessible labels with OpenRouter and routed providers for up to 12 turns. Focus the destination within three seconds. Routine tasks such as launching a named registered app run without confirmation unless Guide is on. Sensitive or unclear steps and image requests stop without a prompt.
- **Review text** is optional and off at launch. Select it before Run for a sharing dialog and separate review of app launches, sensitive steps and image crops. Confirmations apply once. This checkbox does not change Live or external MCP reviews.
- **Start Live** authorizes continuous mic sharing and desktop context for the session. Use headphones and wait for **Listening**, which appears after the first audio buffer is sent. With Guide off, supported navigation, labelled clicks, installed-app launches, common shortcuts and literal dictation may proceed automatically. Perch cannot authenticate a speaker. Anyone nearby can issue instructions.
- **Mute** ends Live. A session lasts up to two minutes and can end after 30 idle seconds outside active work. Speech can interrupt a reply or task after the provider detects it. A late event can delay interruption.
- **Stop** or **Ctrl+Shift+Esc** cancels pending work. Windows may also open Task Manager. Rapid pointer movement interrupts outside target selection and modal review. Hold the pointer still after approving. Always inspect the result before trying again.

Hands-free tasks stop if review is required, including for shell execution and image sharing. Submit a separate reviewed text request if appropriate. Treat app content as untrusted. Check recipients, file paths, settings, amounts and form submissions yourself. Risk detection is heuristic.

### Windows targeting

**Human Mode** starts enabled on Windows. Choose the mode before Run or Start Live. It stays fixed for that task or voice session. Guide still prevents control. Keep your hands off the shared pointer during work unless you want to interrupt.

1. Perch resolves a unique local app registration. It clicks the visible taskbar Search button or uses Win+S. It checks the Windows Search host and keyboard focus while typing the registered display name. Windows may retain queries or send them online according to your settings.
2. Perch looks for a unique enabled result matching the full registered name and an app category. It recognizes several English layouts including Best match, Desktop app and a separate category child. It reads again after a short delay if results are missing and rechecks the control and hit point before clicking. An ambiguous match stops the launch.
3. Perch checks nested labels within the same Search result and excludes web suggestions and unrelated rows. If accessibility yields no match, Perch reads the upper-left part of the foreground Search panel in memory with Windows OCR. It requires the English Best match heading, exact installed name and app category, then checks again after moving the pointer. Missing OCR support, unexpected layouts or unstable results stop the launch. Close Search before starting another attempt. Windows builds and non-English layouts can expose unsupported labels.
4. Perch checks foreground ownership after launch. Switching windows uses a visible title bar or a uniquely matching taskbar button. Obscured, grouped and minimized windows may be unreachable. Perch stops if it loses the target. It never retries a dispatched launch using the direct path.
5. Mouse actions follow the system pointer. Shortcuts and single-line typing use keyboard events. Human Mode blocks shell execution. It does not guarantee every Windows task is supported. Search and navigation are local OS operations within a bounded tool call.
6. The text planner can plan ahead but is asked for one action at a time. The routine output ceiling is 1,024 tokens and may increase the budget reserved. Truncated output is discarded without replay. After input, Perch checks a fresh target observation for a changed title, text or status matching the reported result. Exact numeric answers can match changed English readouts such as Display is 6,000. Unconfirmed outcomes stay unverified. Specific editor and new-chat checks still run separately.
7. Reviewed vision uses the deep model for an approved crop of an unlabelled area in the foreground app. The planner must request it. Windows checks nine points before and after capture, which can miss small overlays. Keep private windows away. The pointer can hide during review or capture. Windows Search uses local accessibility matching and local OCR. No Search images are sent.

Uncheck **Human Mode** before starting to use direct registration launch, programmatic focus and supported accessibility activation. This option remains available for compatibility.

The visual cursor starts at the system pointer, glides between accessible buttons at the selected speed and holds its position during planning. For physical actions it joins the shared mouse and follows its movement. Interrupting a task clears the overlay. The cursor indicates intent and dispatch. Check the app itself for the result.

The Human Mode pointer summary counts completed movement paths, observed coordinate changes along those paths and mouse clicks dispatched by the input driver. It includes launcher movements. These counts cannot tell you whether an animation looked smooth or whether the destination accepted a click.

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
| Live rejected with 402 | Check available credit, temporary holds, workspace policy and key limits. The rejection alone does not identify the cause. The microphone has not opened. |
| Live only countdown | If a Live handshake returns 402 or 429 with a single positive numeric Retry-After interval (up to six digits), Perch pauses new Live connections for that many seconds. Without a usable interval there is no countdown. Text remains separately available unless a planner hold applies. Nothing restarts automatically. |
| Planner budget countdown | A recognized temporary hold with a numeric retry interval stops Live and blocks requests until the timer expires. No task is replayed. Inspect previous actions first. Restarting clears only the local timer. |
| 401, 403, 404 or 429 | Check the key, account or model access, configured route and rate limits respectively. Access to one model does not prove access to the others. |
| No Listening indicator | Check the default input and output devices, permissions and network. The connection timeout is 15 seconds. After device startup the first buffer has eight seconds, later mic or upload stalls have two seconds. |
| Missing spoken summary | Read the panel. A missing tool acknowledgement can suppress the summary. Do not repeat an action solely because no speech played. |
| Stream interrupted or incomplete | Check what already happened. A disconnect before headers does not prove the provider received nothing. No automatic replay after transfer failure. |
| Target changed or outcome unverified | Check foreground focus, document contents and duplicate windows. Close conflicting assistants. Try Guide first on a clean workspace. |
