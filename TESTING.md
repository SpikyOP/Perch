# Perch verification

[Setup](PYTHON.md) · [Architecture](ARCHITECTURE.md)

## Offline checks

From the extracted release folder or checkout, use the Python interpreter containing the dependencies. Substitute `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on Unix if the environment is not activated.

```text
python -B perch.py --help
python -B -m unittest discover -s tests -v
```

[The offline suite](tests/test_python_perch.py) uses fake provider responses, synthetic observations and simulated input. It needs no model key, hardware capture or paid calls. It covers routing, budget holds, stream parsing, stale responses, cancellation, validation, keyboard and mouse release, target changes, approval boundaries and MCP framing. A simulated Live sequence exercises calculator buttons without sending real desktop input.

## Windows fallback HUD

Use a disposable interactive desktop. These checks create visible windows and can change focus. The environment flag below is scoped to the child process.

```powershell
cmd /c "set PERCH_HUD_CHECK=1&& python -B -m unittest discover -s tests -p test_hud.py -v"
```

[The HUD tests](tests/test_hud.py) use a mock controller. They cover status, budget countdown, review cancellation, overlays, pointer display and moving the panel without taking focus. A third opt-in test activates a disposable Windows button through accessibility. Only enable it on a test desktop by also setting `PERCH_BUTTON_CHECK=1` for that process.

## v0.2.0 verification record

- Windows, Python 3.10, existing development environment. The launcher help and 100 offline tests passed. Two Windows Tk HUD checks passed, including foreground focus. The separate button test was skipped for this release.
- The full fresh dependency installation and Qt UI were not exercised. The tested Windows environment uses the fallback without PySide6, pynput or the Python UI Automation package.
- No real account, microphone session, model billing, cross-platform behavior or complete voice-to-desktop workflow was verified for this release. A simulated result is insufficient to establish compatibility with OpenRouter's alpha service.

## Optional manual acceptance checks

For the local Windows Human Mode build, the optional `test_human_switch_and_type` check requires both `PERCH_HUD_CHECK=1` and `PERCH_HUMAN_CHECK=1`. It moves the real system pointer, clicks a disposable window title bar and types “Hello, world!” only while its field has focus. Use a separate test desktop. The normal offline suite simulates shell results, application identity, focus loss, physical button routing and cancellation without touching the desktop.

Use a disposable desktop with no private windows. Model checks transmit data and may incur charges. Only start Live when everyone within microphone range consents.

| Test | Expected observation |
| --- | --- |
| Guide with a visible editor | Advice or highlighting without typing or clicking. |
| Reviewed text in a blank document | Check the selected target and exact contents. Cancel any unexpected operation. |
| Start Live and ask a short question | Listening precedes speech. Interrupt the reply and check playback stops. |
| Ask for 125 × 48 in Calculator | Independently check the display for 6,000. A launch or dispatched click alone does not pass. |
| Stop during a multi-step request | No additional queued actions. Inspect already-dispatched input. |
| Switch away during planning | Unexpected target changes block input to the replacement window. |

For a failure, record the version, mode, model badge, public status text and visible result. Remove credentials, private labels, document contents and identifying details before sharing diagnostics.
