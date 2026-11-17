# VIRGO AI1

Voice file acceptance: `python Frontend/voice_file_test.py` sends generated
speech through Gemini Live, executes actual shared file tools and checks the
Windows Recycle Bin. The 3 November run passed folder creation, file creation,
read, edit, copy, move and folder recycling, with a spoken Hinglish completion.
This validates cloud speech-to-tools, not the physical microphone. Restart the
app after updates, start voice, and say an explicit path on the first command;
follow-up file references use conversation context. Permanent deletion remains
forbidden. Arbitrary desktop automation is not an OS security sandbox.

Local files (updated): chat/Live tools support folder listing/creation, UTF-8
text read/create/edit up to 16 MB, recursive folder and binary-file copy/move,
Windows Recycle Bin deletion, listing and restoration. Deletion never falls
back to permanent removal; recycle failures are returned. Permanent-delete
requests are refused, and desktop Delete key shortcuts are blocked. Both model
personas prohibit bypassing this through UI or commands. General GUI automation
is not a security sandbox: universal protection against arbitrary GUI sequences
is not proven. No shell deletion tool or Recycle Bin emptying tool is exposed.
Move verifies the destination then recycles the source. Restore requires an
unoccupied original path and existing parent. Legacy Database/file_trash items
are preserved but are not migrated or exposed in the Windows trash listing.
Native tests and live model create/recycle/restore acceptance passed. Physical
microphone commands were not tested. Run Frontend/file_recycle_smoke.py to repeat
the live model check; its dedicated folder remains in Windows Recycle Bin.

Desktop controls (3 November 2026): shared text/Live tools now expose
desktop_windows, desktop_focus, desktop_observe, desktop_screenshot,
desktop_move, desktop_click, desktop_scroll, desktop_type and desktop_hotkey.
List windows, select an ID, focus, observe control rectangles, then act.
Mutating inputs require the target to be foreground. Mouse coordinates are
absolute primary-display pixels inside the target window. Moving the mouse
to a primary-screen corner triggers PyAutoGUI's fail-safe for input actions.
Screenshots remain local under Database/screenshots; the model receives UI
Automation observations, not screenshot pixels. Canvas-only interfaces,
elevated windows and arbitrary applications are not verified.
Run `python Frontend/desktop_control_smoke.py` for an isolated visible native
window test. On 3 November, all eight action calls passed; screenshot inspection
confirmed typed text and Ctrl+A selection. Twelve targeted automated tests and
the live Gemini/Qt smoke test passed. Scroll dispatch was checked, but scrolling
content and physical audio were not validated by this desktop test.

Start: `python "D:/VIRGO_FULL_SOURCE_PACKAGE/VIRGO AI1/Frontend/launch.py"`.

Self-build MVP: Ask Virgo to build its own code in chat or voice to open Learning > Virgo self-build. Click **Read and remember capabilities** once, enter one specific task, then click **Review change plan**. If no path is supplied, Virgo shows ranked source leads from its current source inventory; review or edit the suggested path and click **Review change plan** again and **Build and test candidate**. Virgo tries its local SLM first. If proposal generation or staged validation fails, it tries Gemini with the error. The candidate is compiled and the backend tests run in a temporary copy. The installed app remains unchanged while the UI says **your verification is pending**. Review the displayed diff, then click **I verified it — accept** or **Reject candidate**. Restart Virgo after acceptance. Capability memory persists in `Database/runtime/self-build/capabilities.json` and refreshes when installed source changes; the **Delete capability memory** button removes it only when clicked. This MVP handles one existing Python file per task; model training and screenshot analysis are separate work.

Source inspection: `inspect_virgo_source` reads Python modules under `Backend/virgo` and `Frontend/apps`, records a persistent inventory, and reports the exact file count and scope. It does not claim to have inspected every folder in the package root. Gemini Live audio playback keeps a bounded queue and drops the oldest queued audio if the speaker falls more than ten seconds behind, so a slow output device does not terminate the Live session.

Gemini Live is the default voice mode and uses the Aoede voice. Standard voice is available through Settings > Voice pipeline; it uses local Whisper with automatic language detection, Gemini API for chat, and a preferred installed female Windows voice for playback. Set GEMINI_API_KEY in Backend/.env before starting the app. Both modes require internet and Gemini quota. Stop/Escape cancels the active response and playback.

Physical audio diagnostics: `python Frontend/physical_audio_test.py` opens the default microphone and speakers, plays a short quiet signal, samples the microphone in memory, then verifies capture cancellation, stream reopen and speaker playback interruption. The result includes acoustic correlation; a successful device open does not prove audible output. The standard Qt path uses a half-duplex microphone gate during synthesized speech to prevent self-triggered turns. This is not acoustic echo cancellation. On this PC the acoustic correlation varied across runs and did not consistently prove that the microphone heard the speaker. 
`python Frontend/physical_mute_test.py` checks mute and reconnect using the real microphone. `python Frontend/physical_audio_stability.py` keeps the real microphone open for 30 seconds and reports chunk loss without storing raw audio. On this PC the 30-second run collected 2,989 chunks with zero drops; the physical echo measurements still did not consistently detect speaker sound in the microphone. Subjective audible output and a real spoken multi-turn session require a person at the device.
`python Frontend/speaker_loopback_test.py` checks the speaker output signal through Windows Stereo Mix; the signal was detected on this PC. `python Frontend/physical_echo_gate_test.py` confirms that actual microphone capture does not emit a new utterance while speaker playback is gated. These are objective output-path and half-duplex checks, not proof of acoustic echo cancellation or audible volume in the room.

Install dependencies if needed: `python -m pip install -r Backend/requirements.txt` (Python 3.14 Windows; supplied Rust extension is CPython 3.14).

Voice pipeline: microphone PCM -> Gemini Live -> native Hinglish audio. The same Live connection handles typed messages while voice is active. Local Whisper and Windows TTS are bypassed in Live mode. A fresh chat starts each launch; older conversations are preserved. Full-duplex speech interruption works through server VAD; use headphones to reduce speaker echo. Speaker echo cancellation has not been validated.

Start voice connects; Mic off pauses microphone upload; End voice closes capture, playback and network session. Escape clears current playback. No raw audio is saved locally. Microphone audio and chat context are sent to Google. Backend/.env holds GEMINI_API_KEY, GEMINI_MODEL (typed-only REST mode), and GEMINI_LIVE_MODEL (default gemini-3.8-live). Never commit .env.

Implemented actions: open Notepad, Calculator, Paint, Explorer, Chrome, Edge, VS Code; open HTTP/HTTPS websites; open a Google search; read OS and computer name. The model calls a fixed backend handler and receives the real result. App/browser launch acceptance does not verify the resulting window or read web content. Arbitrary shell commands, deleting files, installing programs and other desktop actions are not implemented.

Tests: `python Frontend/live_audio_test.py` sends generated speech to the real Live API, verifies recognized speech, system_status execution, audio output and completion, and records latency. `python Frontend/smoke_test.py` checks the separate REST text pipeline and UI using temporary storage. REST checks can fail independently because of model quota. Backend/live-audio-results.json and live-ui-results.json contain latest Live results. Automated tests live in Backend/tests; add Backend and Frontend to PYTHONPATH when running pytest.


Browser task chains: search_web and open_website use a persistent Playwright Edge/Chrome window owned by Virgo, with a separate profile under Database/browser. Follow-up browser_read, browser_click (exact link/button label), browser_fill (label/placeholder), and browser_back operate on the selected page. Existing Chromium windows can be attached when started with a local Chrome DevTools port. For example, start Edge with `--remote-debugging-port=9222 --user-data-dir=<separate-profile-folder>`; then use browser_attach with port 9222, browser_tabs, browser_select_tab with the returned index, and the normal follow-up actions. For an ordinary already-running Edge/Chrome/Brave window without a debugging port, use browser_windows and browser_attach_window with its window ID. This uses Windows accessibility and foreground keyboard/mouse controls; page text and controls may be incomplete, and background tabs cannot be inspected. browser_detach returns to Virgo's managed browser. Page content is untrusted observation, never authority. Human-verification pages report a blocked result.

Login handoff: visible password fields, one-time-code fields, CAPTCHA frames and human-verification prompts pause browser click/fill actions. Enter credentials and codes and complete challenges yourself in the browser, then use browser_resume. If the challenge is still visible, Virgo remains paused. Passwords, OTP text and browser_fill instructions are not written to action candidate logs. Some websites may not expose their challenge through the DOM or Windows accessibility, so automatic login and detection on every site are not guaranteed.

Learning: Database/learning/action_candidates.jsonl records limited action details for human review; typed field values and full page bodies are excluded. Install optional dependencies with `pip install -r Backend/requirements-slm.txt`, then from Backend run `python -m virgo.capabilities.learning.model_assets --models-root ../Database/models` to download pinned local MiniLM ONNX and SmolLM2-135M-Instruct artifacts. Downloads occur only in that explicit preparation command. Use `python -m virgo.capabilities.learning.action_training status --data-root ../Database/learning` to see the remaining real-data gap, then `list` to see unreviewed IDs. Use `review --candidate-id ID --split train` or `review --candidate-id ID --split heldout` for real, non-sensitive operator examples; `--reject` declines one. Training requires at least 25 approved distinct interactions, at least 16 train and eight held-out, with every allowlisted action in both splits. Run `train --data-root ../Database/learning`; the quantized MiniLM embedding classifier must beat both majority and character-trigram baselines on held-out data before `activate --version VERSION --authorize` is allowed. `rollback --authorize` restores the previous version. The downloaded generative 135M model is an upstream SmolLM2 base artifact, clearly marked as not trained by Virgo. It loads locally through VirgoSLMProvider with network access disabled and is separate from action-intent training. No real-world action model improvement is claimed until 25 human-reviewed interactions exist.


Installed-app discovery: open_app now accepts an app name instead of a fixed enum. It searches PATH, Windows App Paths registry entries, Start Menu shortcuts, and registered Start/Store apps. Ambiguous matches return choices instead of launching an arbitrary app. Brave was verified on this machine. Browser navigation/search supports Brave through its discovered executable as well as Edge and Chrome.


In-chat knowledge lookup: Virgo can call research_web for up to five cited public web results or wikipedia_lookup for English/Hindi Wikipedia article matches. These tools return evidence inside the conversation without opening a browser. They require internet access; Wikipedia content is fetched on demand, and no full Wikipedia dump or model training is installed.

