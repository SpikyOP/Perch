# Architecture

Perch is a single Windows Forms process targeting x64 .NET Framework 4.8. The entry point runs an STA message loop and requests system DPI awareness for this process. The UI thread owns the task state. Work is initiated by a button, a shortcut or a submitted draft.

| File | Responsibility |
| --- | --- |
| [App.cs](src/App.cs) | Forms, session state, speech callbacks, task cancellation, global hotkeys and orchestration |
| [Planning.cs](src/Planning.cs) | Shared local and remote execution loop, consent, checkpoints and task watchdog |
| [Rounds.cs](src/Rounds.cs) | Single-task budget, progress, target pin, dispatch record, replay detection and follow-up context |
| [Core.cs](src/Core.cs) | Request routing, bounded command grammar, model payload and response parsing, one-use approval gate |
| [Review.cs](src/Review.cs) | Common controls, read-only review text and optional image preview |
| [Provider.cs](src/Provider.cs) | Fixed provider destinations, model allowlists, transient bearer authorization, time and size limits, error handling |
| [Desktop.cs](src/Desktop.cs) | Capture, PNG encoding, Win32 target and input checks, event construction, SendInput and nonactivating overlay windows |
| [Voice.cs](src/Voice.cs) | Opt-in asynchronous speech using a plain-text prompt and local Windows synthesizer |
| [Tests.cs](tests/Tests.cs) | Standalone console test entry point compiled with the same application sources |

## Request lifecycle

1. Dictation optionally appends one phrase to the editable draft. The speech recognizer is disposed after completion or cancellation.
2. Request.Read resolves a local preview, local plan, text request or image request. Slash-prefixed input cannot fall through to model submission. A valid request consumes the screen checkbox.
3. Local preview and image requests hide the panel before copying the selected display’s pixels. Local preview ends here. For provider requests, the UI locks both selectors and a modal dialog presents the provider, host, upstream for OpenRouter, model ID, text and any captured bitmap. Approval applies to that snapshot. The same bitmap is encoded on a worker thread. Payload.Build rejects unsupported IDs and requires the consent scope to match the presence or absence of an image.
4. Provider.Ask builds one Chat Completions request. All routes receive messages and a model ID. Only direct gpt-4o-mini requests JSON mode and high image detail. Direct Astra and both OpenRouter models rely on the prompt for JSON output. Responses must finish normally and contain an answer string and a commands array with zero to five strings. Request.Plan applies Step.Parse to every command before any action. The optional voice reads only the plain answer. An empty array ends the task. Multi-step plans require a summary review, then the UI awaits each step in order with a fresh gate ticket and the shared cancellation token. A failed or declined step ends the loop. There is no generated code interpreter, shell launcher or automatic follow-up.
5. Crosshairs, arrows and boxes need confirmation and expire after five seconds. Mouse actions resolve the root window underneath the point with the panel hidden. Keyboard actions give the user four seconds to focus a destination. The window identity is displayed with the action for a new approval.
6. The three-second grace period polls GetLastInputInfo every 100 ms. Desktop.Dispatch checks the target and display, checks for held keys and rechecks the input timestamp. Gate.Consume invalidates the approval before the single SendInput call. The app reports delivery or failure, leaving outcome verification to the user.

## Optional bounded task loop

The one-shot selector is consumed by Run. Only a model route can allocate Rounds. A task keeps the original prompt, chosen provider and model and display snapshot. Each round goes through Plan and the same transmission and action reviews. The UI discards session state when the task exits. The current draft and non-sensitive activity events remain in memory.

For task mode only, the JSON object requires a third field, `phase`. The values are `last` (final plan or answer), `more` (nonempty plan followed by a user checkpoint) and `blocked` (no commands). No endpoint or new transport fields are required. Reply.Read rejects conflicting phase and command combinations, refusals, unexpected tool calls, multiple choices or incomplete completions. Request.Plan validates all commands before Rounds.Accept checks for duplicates across the task. Pointer identifiers use parsed coordinates. Key and typing identifiers use the exact command kind and argument. This comparison cannot establish semantic equivalence.

Only a fully processed nonempty plan with phase more and budget remaining may reach a checkpoint. The user supplies an observation. The next prompt includes the original goal, preceding dispatch and annotation summary and observations. Raw previous replies and prior image bytes are not reused. Images are requested independently. Every outbound prompt and image is shown for a new decision. No chained request is sent by the model or a timer.

A Stopwatch, a shared cancellation deadline and a 100 ms UI timer bound three rounds to five minutes including reviews. The UI timer also operates inside modal dialogs. WM_DISPLAYCHANGE aborts the active task. The first input pins the HWND, PID, title and window rectangle. Visible, non-minimized status and identity are rechecked while waiting. The grace period checks the candidate window at each tick in task mode. Last-input timestamps guard the passive capture, encoding, request, pointer lookup and marker intervals. Reviews and keyboard selection deliberately accept user input. These are sampled checks, with race windows between observations. A blocked UI thread can delay feedback. Already accepted input or requests cannot be reversed.

Only a successful full SendInput batch increments the dispatch count. A failed or partial batch stops execution and may still have effects. A user acknowledgment allows a next review and does not constitute automated outcome verification.

## Display geometry and transport

Display.List snapshots device names, bounds and virtual desktop bounds. A selected display supplies local coordinates to parsing and drawing. Capture uses its global origin. WindowFromPoint uses local coordinates translated by that origin. Absolute mouse input uses pixel centers relative to the virtual desktop origin, scaled to 0–65535 with MOUSEEVENTF_VIRTUALDESK. This covers negative origins without allowing coordinates in gaps between displays. The layout is checked before capture, before each step and at dispatch. System DPI awareness does not guarantee uniform behavior at mixed scales.

Service binds each provider to a fixed HTTPS URI and allowed model IDs. The UI clears the password field and undo history on provider changes. Before HTTP dispatch, Provider.Ask checks the model pairing and key format, then adds a bearer header to one request. OpenRouter keys must begin with `sk-or-`. The direct client rejects that prefix. This is a format guard, not remote authentication. The OpenRouter selector defaults to `openai/gpt-4o-mini` and also allows `openai/gpt-6.3-astra`. Both use the same OpenRouter endpoint and approval flow. The OpenRouter payload adds `provider.only = ["openai"]` and `allow_fallbacks = false` inside the provider object. The client rejects error envelopes even if they include choices. HTTP failures show the provider and status code without the server response body.

Provider.Ask uses an injected HttpMessageHandler for offline tests. The fake checks the URI and synthetic bearer header in memory without network transport. The production entry point supplies no handler and requires a runtime key. Smoke builds substitute a synthetic bitmap for display capture, redirect synthesis into memory and add a second dispatch restriction to the test window and two allowed input forms.

## Cancellation and trust boundaries

Stop invalidates the current gate revision, cancels the task token, dismisses review, cancels local playback, releases speech and removes the marker. Pause follows the same path and disables submission until resumed. Callbacks from obsolete speech sessions check the revision. An HTTP cancellation only stops local waiting and requests transport cancellation. Approval does not carry over to a new request.

The operating system and local session are trusted. The model, captured screen text and target title are untrusted. Approval dialogs display plain text. The gate is an in-process guard against stale or repeated actions, not an isolation boundary against other local programs. Target checks cannot detect all changes within an application. The program does not sandbox the effects of synthesized input.

To extend the command set, add validation, review semantics, event generation and negative tests together. Keep all input delivery behind the one-use gate. Adding another provider requires updating the consent dialog, endpoint handling and privacy documentation.
