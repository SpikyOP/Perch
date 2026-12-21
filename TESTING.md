# Offline verification

Run from the repository root on a Windows x64 interactive desktop. Both commands compile the app and a separate runner with warnings treated as errors. The second command is an opt-in integration test that moves the real cursor and types one character. Leave the mouse and keyboard idle during that run.

```powershell
.\build.cmd test
.\build.cmd smoke
```

## Automated suite — 201 checks passed

The final batch test ran with the installed Framework compiler and Windows speech components. The initial sandboxed run could not initialize the default Windows speech output device even with an in-memory destination. The same synthesis test passed outside the sandbox. There was no audible playback or device setting change. The suite requires a functioning local speech installation and does not skip this check.

| Checks | Coverage |
| ---: | --- |
| 7 | Request routing, opt-in images, empty, unknown and oversized requests |
| 21 | Coordinate limits, Unicode, whitespace, overflow, unsupported keys, control characters and malformed commands |
| 7 | x64 INPUT layout and event counts, marker dispatch rejection |
| 5 | Gate approval, stale ticket, changed target, interruption and single use |
| 4 | Consent denial and escaped text or synthetic PNG payloads |
| 5 | Synthetic provider reply parsing including incomplete, unsupported and embedded multiline proposals |
| 3 | Hidden form construction and review default behavior |
| 1 | Held-key policy for latched media controls versus modifiers, letters and mouse buttons |
| 4 | Ordered local plans, five-step boundary, sixth step and invalid tail rejection |
| 5 | Synthetic negative and offset monitor coordinates, stale display rejection and actual primary snapshot verification |
| 5 | Box and arrow validation plus rendering into an in-memory bitmap |
| 7 | In-process HTTP fake with synthetic PNG, text-only request, denied consent, pre-cancellation, zero calls for blocked requests, oversized plan and HTTP failure |
| 1 | Real Windows plain-text synthesis to an in-memory WAV stream |
| 76 | [Model tests](tests/Models.cs) run 19 checks per route (Mini and Astra through each provider) covering exact text and image payloads, parsed plans, scope enforcement, cancellation before and during transport, HTTP 403, no fallback or retry, malformed or incomplete responses and invalid plans |
| 4 | OpenRouter text and image calls for both models restrict upstream routing to OpenAI with fallback disabled |
| 17 | Both providers reject missing, mismatched and invalid key inputs, unsupported pairings, mixed error/choice replies and redirects. Task-mode routing, sanitized HTTP 402 errors and zero transport calls for invalid inputs are checked. |
| 2 | Direct endpoint rejects the OpenRouter Astra ID and the routed Astra task request uses the expected ID and phase protocol |
| 2 | Unknown model rejection before transport |
| 25 | [Round tests](tests/RoundChecks.cs) cover task and one-shot reply formats, both models, ambiguous states, sequence checks, observations, context minimization, duplicate detection, 15 simulated dispatch records, round and time bounds, display mismatch and target identity |

No account, configured keys or live service is needed. The fake checks the POST method, exact HTTPS URI, JSON media type and provider-specific synthetic bearer marker on every received request. The test markers must never appear in the JSON body. The injected handler has no network transport. These checks establish the local request shape, not acceptance by either service.

## Visible integration suite — 52 checks passed

[Smoke.cs](tests/Smoke.cs) runs the actual Windows Forms UI with a local fake and a second process hosting a disposable text field. It invokes UI controls programmatically, checks window state and exercises native SendInput. The test build refuses other target handles and permits only pointer movement and typing a single q. It does not capture any pixels, inspect other window titles, open the microphone or send network traffic. It leaves the cursor at the test position. The target closes on exit and has a fallback timeout.

1. Confirm the owned disposable window.
2. Check for blocking held keys and buttons.
3. Show the panel, verify emergency shortcut registration and speech off by default.
4. Deny transmission and verify zero fake calls.
5. Approve text and observe a fake reply in the real UI.
6. Enable speech, synthesize the fake answer to memory and decline the first step of a two-step model plan. Verify the plan ends.
7. Verify the arrow overlay is visible.
8. Pause during the arrow, clearing it and abandoning the next step.
9. Resume without replay.
10. Stop a box overlay and verify cleanup.
11. Inject a zero-displacement mouse event during the grace period. Verify interruption cancels the remaining plan.
12. Post WM_HOTKEY for the emergency stop during countdown and verify cancellation.
13. Approve a two-step local plan and verify the pointer reaches (180, 200) on the disposable window.
14. Select and approve the keyboard target. Verify the child reports exactly q and the app reports two completed steps.

Eight additional UI checks covered the fixed list and default, the actual Mini request, switching to Astra, the locked selection and named preview, cancelling image transmission, approving one image, returning to text only and keeping slash plans offline with Astra selected. The smoke build substitutes a 96 × 64 synthetic bitmap for desktop capture.

[SmokeRounds.cs](tests/SmokeRounds.cs) adds 17 visible checks, including two assertions each for completed checkpoints and follow-up request scopes.

- Check visible round progress and single-use opt-in. Pause an open review and resume without replay.
- Shorten the cancellation deadline during a modal review. Post display-change and emergency-stop messages to Perch in separate tasks. Check that all three reviews close without transmission.
- Interrupt a pending fake request using a zero-displacement mouse event.
- Verify that a checkpoint requires an observation, offers no preselected screenshot and does not send. Check the synthetic preview and dispatch caveat. Cancel the second request before transmission.
- Dispatch six real pointer moves over three separately approved fake Astra plans, two per round. Check observations, independent image choice, one synthetic image in round two and text only in round three. Confirm the final cursor position, unverified status and absence of a fourth call.
- Reject a repeated second-round move before another action. Change the disposable target title at a checkpoint and verify cancellation without a new request.

Nine additional checks in [Smoke.cs](tests/Smoke.cs) cover the locked direct destination, switching to OpenRouter with a cleared key and undo history, local rejection of a mismatched key, the OpenRouter host and model in a synthetic preview, image cancellation, approved image routing, separate text and action decisions, offline slash commands and switching back to direct OpenAI.

Four OpenRouter Astra UI checks cover switching models within the provider, fitting the locked provider and model heading above a synthetic screenshot, cancelling that image before transmission and approving text without authorizing an image or the proposed action.

An earlier run blocked delivery because Windows reported MediaPlayPause as continuously held. The held-state check now exempts the four media transport keys. New input still cancels through GetLastInputInfo. The final run passed with the modified guard.

## Untested or limited

- The test suites used no real API, credential, external network, microphone, live screenshot or speaker playback. Public OpenRouter documentation, model metadata and OpenAI documentation were checked separately from the offline suites. Provider access, billing, dictation, actual capture and audible output remain unverified. PNG tests use synthetic graphics.
- Deadline boundary tests use a controllable clock and an accelerated UI cancellation deadline. No five-minute wall-clock wait was performed. The 15-step limit was exercised in memory. Six actions were dispatched in the continuous UI task. Window movement and minimization were not separately exercised.
- Monitor offsets and virtual coordinates were tested with synthetic geometry. No physical secondary-screen interaction, display hot-plug or mixed-DPI accuracy test was performed.
- The hotkey handler received a posted message. No physical shortcut or human interruption was performed. Mouse clicks, keyboard chords, clipboard operations, elevated windows and actual target changes during dispatch were not exercised. Click and chord event counts were checked.
- Overlay visibility and bitmap drawing were checked programmatically. Visual quality, click-through behavior and timing on different display configurations were not manually assessed. No end-to-end parity comparison was made.
