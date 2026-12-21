# Perch

A small, always-on-top Windows 11 assistant for typed requests, local dictation and speech output, screen questions and reviewed desktop plans. This is an independent implementation inspired by the visible experience described for GPT Skydive. Proprietary behavior and parity are unverified.

**Emergency stop — Ctrl + Alt + F9.** Move the mouse or press a key during the three-second input countdown to cancel. Stop cannot recall a request already transmitted or undo input Windows has accepted.

## [Download Perch for Windows 11 x64](https://github.com/SpikyOP/Perch/releases/tag/portable-0a849a6)

Sign in to GitHub with access to this private repository. Save the [portable ZIP](https://github.com/SpikyOP/Perch/releases/download/portable-0a849a6/Perch-Windows11-x64-0a849a6.zip) and [SHA-256 checksum](https://github.com/SpikyOP/Perch/releases/download/portable-0a849a6/Perch-Windows11-x64-0a849a6.zip.sha256) in the same folder.

**Verify before extracting.** Open PowerShell in that folder and run

```powershell
& {
    $zip = '.\Perch-Windows11-x64-0a849a6.zip'
    $expected = (Get-Content -LiteralPath "$zip.sha256" -Raw -ErrorAction Stop).Split(' ')[0]
    $actual = (Get-FileHash -LiteralPath $zip -Algorithm SHA256 -ErrorAction Stop).Hash
    if ($actual -ne $expected) { throw 'SHA-256 mismatch. Do not open the ZIP.' }
    "Verified SHA-256: $actual"
}
```

Continue only if verification succeeds. If it fails, download both files again from the same release.

1. Right-click the ZIP in File Explorer and choose **Extract All**.
2. Open the extracted **Perch** folder and double-click **Perch.exe**. Keep **Perch.exe.config** beside it.
3. Try `/mark 200 200` in **Ask** without an API key. See **SETUP.txt** for more options.

The portable app is unsigned and requires .NET Framework 4.8 or later. No installer or compiler is needed.

## What runs where

Perch runs as a single C# Windows Forms process in your signed-in Windows 11 x64 desktop session. You can build it and use local commands offline. There is no Perch server to deploy, database to maintain or local language model to install.

| Component | What it uses |
| --- | --- |
| Build and runtime | [build.cmd](build.cmd) compiles the C# sources for x64 with the installed .NET Framework compiler. [Perch.exe.config](src/Perch.exe.config) targets .NET Framework 4.8. The build uses framework assemblies and downloads no packages. |
| Screen and input | [Desktop.cs](src/Desktop.cs) uses Windows Forms for display selection and overlays, System.Drawing for screen capture and PNG encoding, and Win32 APIs for hotkeys, window checks and mouse or keyboard input. It needs an interactive desktop. |
| Speech | System.Speech is required to build. Dictation uses the default microphone and an installed Windows desktop recognizer for the current language. [Spoken replies](src/Voice.cs) use an installed voice and the default audio output. Both run locally. |
| Model requests | [Provider.cs](src/Provider.cs) uses .NET `HttpClient` to call OpenAI directly or through OpenRouter over HTTPS. Natural-language planning and image questions require internet access, your own API key and access to the selected model. See [model setup and billing](#optional-model-requests). |

## Build and run

Use .NET Framework 4.8 or later with its Framework64 C# compiler. Local commands require no provider account, installer or administrator privileges. The test suite also needs working Windows speech synthesis.

From PowerShell in the repository root, with any running copy closed, run

```powershell
.\build.cmd test
.\build\Perch.exe
```

Use `.\build.cmd` for just the app. PowerShell users who can run scripts can also use `.\build.ps1 -Test`. Both paths use the same compiler command, write into `build\` and perform no downloads. Keep `Perch.exe.config` beside the executable. If the compiler or System.Speech assembly is missing, the build fails. Windows PowerShell may block scripts on some machines. Use the batch command without changing policy.

## How a request works

1. **Draft and route.** [App.cs](src/App.cs) keeps the editable draft and task state in memory. Dictation appends one phrase. When you submit, [Core.cs](src/Core.cs) routes `/screen` to a local preview and other slash commands to the local parser. Invalid slash commands stop there.
2. **Review what leaves the computer.** For a model request, [Planning.cs](src/Planning.cs) shows the provider, destination host, model and prompt. If you selected **Screen once**, Perch hides the panel, captures one display and previews that image. Only after approval does it encode the same snapshot as a PNG and include it in the request. Text-only calls still include display dimensions and the allowed commands.
3. **Validate the plan locally.** Perch expects a JSON answer and a list of zero to five commands. It checks every proposed command with the same parser used for local input before running any step. The model has no direct desktop access. [Review.cs](src/Review.cs) presents separate decisions for sending data and performing actions.
4. **Dispatch and check.** An approved annotation draws a temporary overlay. For input, Perch waits three seconds, rechecks the target, display and user activity, then consumes a one-use approval before calling Windows `SendInput`. Windows accepting the input does not establish that the intended change occurred. You check the result.

By default a model request ends after one reply and any approved steps. In [multi-round mode](#continue-a-model-task-across-rounds), [Rounds.cs](src/Rounds.cs) tracks the budget and prior steps. A follow-up requires your observation and a new transmission review. See [Architecture](ARCHITECTURE.md) for the response format, cancellation rules and display coordinate calculations.

## First session

1. In **Ask**, enter `/mark 500 300`. Click **Review request** or press **Ctrl + Enter**. Approve the five-second crosshair. Choose a display in the dropdown above the request. It defaults to the primary display. Coordinates are local to that display.
2. Try `/screen`. Perch hides briefly, captures the selected display locally and shows a scaled preview. Hover over the image for approximate pixel coordinates. Close the preview to discard it.
3. To try typing, open an empty disposable document. Enter `/type Hello from Perch` and select the target. Focus the intended field during the four-second selection countdown. Check the proposed input and window title before approving. Keep your hands off the controls during the next three seconds. Perch returns to the foreground afterward.
4. Choose **Dictate** for one utterance. Check or edit the transcript in the draft before submitting. **Stop** cancels listening. Speech input by itself never submits a request.
5. **Activity** shows the last 200 status events grouped by task number, newest first. Clear it at any time. The draft and latest result stay in Ask. Closing the app ends the session.

**Ctrl + Alt + F10** brings the panel forward. If it is hidden in the middle of capture, target selection or execution, summoning cancels that task. **Pause** suspends new work and cancels active work, retaining the draft. Resume and explicitly resubmit to retry. During modal review use Cancel or Esc. **Stop** clears pending approvals and allows a fresh request. If Windows denies registration of the stop shortcut, mouse and keyboard dispatch are disabled. Check the initial Activity event for shortcut conflicts.

## Reviewed plans and speech

Enter one to five local commands, one per line. For example, try this annotation sequence on a display at least 501 × 301 pixels.

```text
/box 100 100 500 300
/arrow 120 250 350 150
/mark 350 150
```

A model can also propose up to five steps in a single reply. Perch validates all steps before showing the plan. **Start reviews** opens individual reviews. Every annotation and input needs its own approval. Check the results before approving each next step. A refusal, error, pause, stop or interruption during an input countdown abandons the remaining steps. Completed effects remain. Resubmitting runs a fresh plan from the beginning, so remove already completed commands first. There is no automatic feedback capture. By default a model task ends after one reply.

## Continue a model task across rounds

Check **Model task · 3 rounds / 5 min** in Ask before submitting a natural-language request. This applies once, with either provider. Slash commands always stay local and retain the five-command limit.

- The budget is **three model transmissions, five actions per round and five minutes total**, whichever limit applies first. Review and target selection time count. The panel and review dialogs show the current round, remaining time and number of dispatched inputs. Each approved call may be billed.
- Review the prompt before every call. **Screen once** requests a preview for the first call only. Each later checkpoint starts with image sharing off. Selecting a fresh preview still requires the separate send decision. Nothing is sent just because the model requests another round.
- Review the plan and every action separately. Before another step follows a dispatched input, check the actual result. A submitted input is **unverified**. Perch cannot tell whether an application performed the intended operation. Cancel if unsure. Verify any recipients, contents and effects before authorizing a click, paste, Enter or other submission.
- If the model requests another round, inspect the result and describe what happened in the checkpoint (up to 500 characters). **Review next request** prepares a new prompt. It includes the original request, an ordered activity summary and your observations. Prior type actions omit the typed payload from the summary. Text already present in the goal, observations or an approved screenshot can still be shared. Check the full scrollable prompt before sending.
- **Cancel** or Esc ends the task in a dialog. **Pause** discards pending work and blocks new submissions until Resume. Resume never replays a step or resends a request. Start a new request with only unfinished work. **Stop** or **Ctrl + Alt + F9** cancels pending work. Already transmitted data and dispatched inputs cannot be recalled.
- A final answer or plan, explicit uncertainty, unsupported or malformed response, repeated command, changed target, display change, interrupted input countdown or error ends the task. In task mode, new input during capture, provider waiting, pointer lookup or annotation also cancels. User interaction is expected during reviews and the four-second keyboard target picker. Keep the mouse still after approving.

The first input pins a single visible, titled top-level window for the rest of the task. Changes in its handle, process, title or rectangle can end a task, even for legitimate changes such as an editor marking a document modified. Repeated parsed commands are rejected, including intentional repeats like pressing Tab twice. Perch cannot detect every equivalent action or change within a window. It does not independently validate a model's interpretation or your observation.

Choose **Speak replies locally** to read model answers aloud with an installed Windows voice. It defaults off. People nearby may hear sensitive content. Uncheck it, pause, stop or start a new request to silence playback. No voice data goes to a provider. Dictation and playback require working local Windows speech components.

The dropdown refreshes on opening. Choose one display per task. Screenshots, annotations, countdowns and pointer positions use that display. Keyboard input follows the separately reviewed target window, even on another display. If the selected display or desktop bounds change, refresh the list and start again.

## Local command reference

| Input | Effect after review |
| --- | --- |
| `/screen` | Local preview only, immediately on request |
| `/mark X Y` | Temporary click-through crosshair |
| `/box X Y X2 Y2` | Outline a rectangle between opposite corners for five seconds |
| `/arrow X Y X2 Y2` | Point from the first pixel to the second for five seconds |
| `/move X Y` | Move the pointer |
| `/click X Y` | Move and left-click once |
| `/type text` | Send up to 160 single-line BMP characters as Unicode input |
| `/key name` | Send a single allowed key or chord |

Use lowercase commands and single spaces between arguments. X and Y are zero-based selected-display pixels from the upper left. Supported keys are `enter`, `tab`, `escape`, `space`, `backspace`, `left`, `right`, `up`, `down`, `home`, `end`, `ctrl+a`, `ctrl+c`, `ctrl+v`, `ctrl+z`, `ctrl+f` and `ctrl+s`. Local slash commands ignore screen sharing. Unknown slash commands fail locally.

## Optional model requests

### Choose a provider in Connect

Start with **Provider**, then **Model**. The app opens with direct OpenAI and `gpt-4o-mini`. The choices last for this session. Switching providers clears the masked API key and its undo history, then selects the new provider's default model.

| Provider | Available model IDs | Key to enter | HTTPS POST destination |
| --- | --- | --- | --- |
| OpenAI | `gpt-4o-mini`, `gpt-6.3-astra` | Your OpenAI API key | `https://api.openai.com/v1/chat/completions` |
| OpenRouter | `openai/gpt-4o-mini`, `openai/gpt-6.3-astra` | Your OpenRouter API key | `https://openrouter.ai/api/v1/chat/completions` |

1. For GPT-6.3 Astra through OpenRouter, choose **Provider → OpenRouter**, then **Model → `openai/gpt-6.3-astra`**. Mini remains the default when switching to OpenRouter. Enter the key only in the masked OpenRouter field. Perch requires the `sk-or-` prefix on this route and rejects that prefix on the direct route. This local check cannot establish validity or access. Never put a key in a prompt.
2. Return to **Ask** and enter a question. For example, “Which button opens the sidebar? Mark it if you're confident.” Select **Screen once** only if needed.
3. Check the provider, host, model, prompt and any scaled screenshot before sending. **OpenRouter → OpenAI** means OpenRouter receives the approved content and routes it to OpenAI. Cancel if the destination or content is unexpected. Provider and model stay locked during a task. Each transmission and each action need separate approval.

**Billing and access.** Use an account with access to the selected model and sufficient credits or quota at the chosen provider. Text and images may incur charges on every approved round. Check your provider's account settings and current pricing before sending. See OpenRouter’s [Mini pricing](https://openrouter.ai/openai/gpt-4o-mini), [Astra pricing](https://openrouter.ai/openai/gpt-6.3-astra) and [data collection policies](https://openrouter.ai/docs/guides/privacy/data-collection).

**Routing and limits.** Perch uses [Chat Completions](https://learn.openrouter.ai/courses/first-request/make-a-request) with optional [inline PNG input](https://openrouter.ai/blog/tutorials/send-image-to-llm/). For OpenRouter, Perch requests [OpenAI as the only upstream provider](https://openrouter.ai/docs/guides/routing/provider-selection) and disables fallback. A missing route or incompatible account policy can cause failure. Perch never retries with another provider, model or key. It rejects malformed or incomplete replies and does not follow redirects. Each call has a 60-second timeout within the remaining task budget.

**Offline use.** Slash commands, including `/screen` and local plans, bypass both providers and require no key or network. Dictation and speech synthesis use installed Windows components. A failed model request cannot trigger a new desktop action.

**Availability and verification.** OpenRouter [lists GPT-6.3 Astra](https://openrouter.ai/openai/gpt-6.3-astra?view=api). Its [endpoint catalog](https://openrouter.ai/api/v1/models/openai/gpt-6.3-astra/endpoints) lists OpenAI as an upstream and supports text and image input. Perch uses the provider-specific model ID for each route, including [direct OpenAI Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra). We tested both integrations with an in-memory fake only. Live account access, routing, billing, request acceptance and reply compatibility remain unverified.

### Privacy and safety limits

- Each approved model call includes the current draft, instructions with display dimensions and allowed commands, and optionally the single previewed image. The key is sent in the authorization header. Only opted-in model tasks add the reviewed within-task context described above. No separate activity log, target title or raw audio is attached. Speech uses System.Speech locally. There is no audio upload implementation.
- Perch does not save keys, images, transcripts or activity to disk. **Forget key** clears the field and undo history. It cannot revoke a key, erase managed memory immediately or recall an in-flight request. Windows, clipboard history, diagnostics and provider retention are outside the app's control.
- The full selected display may reveal other windows or notifications. There is no redaction. The preview is scaled. An encoded PNG above 15 MB is rejected locally. Protected surfaces can appear black.
- Review every action, including suggestions influenced by malicious on-screen text. A click or Enter can submit a form. Typing can execute commands in some contexts. Paste uses the current clipboard without inspecting it. Avoid terminals, privileged windows, password fields and sensitive workflows.
- Windows input checks use the top-level window handle, process ID and title, display size, held keys and buttons (excluding latched media transport controls) and last input timestamp. They cannot guarantee the same child field, unchanged content or correct model coordinates. A target can change between checking and dispatch. A single SendInput batch can be partially blocked and cannot be interrupted once submitted. No outcome is inferred from successful dispatch.
- Run as a normal user. Focus restrictions, elevated targets, virtual desktops, games, remote sessions, mixed DPI, speech languages and global shortcut conflicts can affect behavior. Verify pointer positions with a marker before clicking, especially on mixed-scale displays.

## Scope and verification

A task uses a single selected display for coordinates and capture. There is no stitched desktop capture, unattended agent loop, continuous listening, streaming, persistent history, screen recording, freehand drawing, drag or scroll. The panel has fixed pixel sizing. No startup registration, tray service, installer or signed release is included.

See [architecture](ARCHITECTURE.md) and [verification](TESTING.md) for implementation boundaries and the unrun manual checks. Source and tests are intended for local use and review. No license has been selected.
