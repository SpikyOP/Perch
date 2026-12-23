# How Perch works

[Start here](README.md) · [Operating guide](PYTHON.md) · [Tests](TESTING.md)

## Process and trust boundaries

```text
Keyboard / microphone  ->  HUD and controller  ->  OpenRouter
                                  |                voice or planner
                                  v                      |
                          task loop  <-------------------+
                                  |
                        local guard + MCP dispatcher
                         /            |            \
                  accessibility    overlays    OS input / process
```

[perch.py](perch.py) creates the controller, connects the interruption listeners and runs asyncio on a background thread. The GUI thread owns [Qt](overlay_ui/qt.py) or the [Windows Tk fallback](overlay_ui/native.py). A [queue](overlay_ui/bridge.py) carries status, pointer updates and review requests. The normal app uses an in-process dispatcher. It needs no local web server, database or separate MCP daemon.

## From a request to a decision

| Path | Connection and decision |
| --- | --- |
| [Live audio](agent_orchestrator/realtime_voice_client.py) | The provider acknowledges setup before the audio device opens. Mono 24 kHz PCM16 travels over `wss://openrouter.ai/api/alpha/realtime`. Speech events can interrupt playback and pending work. |
| [Routine spoken actions](agent_orchestrator/realtime_steps.py) | A separate text context on the existing socket receives the goal, bounded history and fresh accessible data. Each decision returns one permitted tool or an answer. Perch correlates replies to pending steps and rejects late results. There is no automatic paid fallback after a direct Live error. |
| [Typed or complex tasks](agent_orchestrator/model_router.py) | HTTPS POST to `https://openrouter.ai/api/v1/chat/completions` with latency sorting. DeepSeek handles routine text. Complexity heuristics, approved vision or repeated lack of progress in the HTTP loop can select Astra. Complex spoken tasks can use HTTPS during Live. |

The HTTP planner sends the [static system message](prompts/master_mcp_prompt.py) first, tool definitions, the goal, up to three recent history entries and the current observation. Old frames are discarded. The serialized request cap is 200,000 bytes. The output budgets are 1,024 tokens for routine plans and simple vision and 1,536 for complex work or recovery. Astra requests low or high effort accordingly. Prompt text about pricing and performance is aspirational. No cache, cost or latency is guaranteed.

The HTTP client can negotiate HTTP/2 with h2. It assembles streamed tool arguments and requires a complete finish and `[DONE]` before acting on a stream. Ordinary JSON also goes through validation. A connection failure can be retried once before transmission. A partial response never authorizes an action.

## Desktop execution

On Windows the controller snapshots Human Mode at submission or Live start. The [Windows navigation layer](mcp_desktop_server/human.py) handles taskbar Search and visible window switching. It uses the shared physical input driver, the job cancellation signal and foreground checks. If the accessible result is missing, [local Search OCR](mcp_desktop_server/search_ocr.py) passes a PNG crop over an anonymous pipe to the installed Windows OCR engine via Windows PowerShell. Images and recognized words stay local and are discarded. There is no OCR model download. Human Mode bypasses direct button invocation and blocks shell execution. The direct path remains selectable before starting.

The HTTP planner also receives an ordered record of dispatched inputs for the current task. It includes click coordinates and short target labels, app launches and shortcut keys so the planner can track multi-step work beyond the three recent observations. This record omits typed contents and shell arguments. The original goal and current accessible controls may still contain private text. Duplicate input remains blocked even when a model asks to repeat it.

1. **Observe.** [Perception](mcp_desktop_server/perception.py) inspects native accessibility data and window identity. The active tree is bounded to 120 entries. Reviewed crops target unlabelled areas and return changed JPEGs up to 768 × 432. Global coordinates stay in desktop pixels.
2. **Decide.** The [task loop](agent_orchestrator/autonomous_loop.py) allows up to 12 turns and 24 inputs within roughly two minutes. HTTP decisions can contain up to four calls. Some Windows dictation and new-chat requests have local shortcuts after voice interpretation.
3. **Validate.** The [dispatcher](mcp_desktop_server/server.py) checks tool names, arguments, job state and target. The [guard](safety_guard.py) applies action review, hands-free restrictions and cancellation. Guide blocks control. A model's own confirmation does not grant permission.
4. **Dispatch.** [Actuation](mcp_desktop_server/actuation.py) handles focus, registered Windows launches, mouse movement, click, drag, scroll, single-line typing, key chords and reviewed process execution. A launch invalidates bundled actions targeting the prior window.
5. **Observe again.** Perch compares observations and rejects repeated input. Two consecutive stalls stop direct Live work or trigger deeper HTTP planning. Changed labels may reflect an animation. Input dispatch alone cannot establish that the requested result occurred.

## External clients

[Transport](mcp_desktop_server/transport.py) exposes the same tools through newline-delimited stdio or legacy SSE. It implements initialization, listing, calls, cancellation and ping. External calls require local review. This is a minimal interactive server. No remote deployment or multi-user authentication is provided. See [connection instructions](PYTHON.md#local-mcp).

## Failure boundaries

Cancellation cannot undo delivered input, reverse a transmission or reliably terminate a spawned child. Focus checks and OS input are separate operations. Shared browser handles, unstable titles, overlays, mixed DPI and custom controls can make targeting ambiguous. Elevated windows and secure desktops can block automation. Use a disposable workspace and supervise tasks.
