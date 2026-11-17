"""Live cloud audio + tool roundtrip, without recording the user's microphone."""

import asyncio
import json
import os
import io
import wave
from time import monotonic
from launch import configure, ROOT

configure()


async def run():
    from pathlib import Path
    import uuid
    target = ROOT.parent / ("Virgo-Voice-Test-" + uuid.uuid4().hex[:8])
    actions = []
    from google import genai
    from google.genai import types
    from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action
    from virgo.providers.tts.windows_speech_provider import (
        PowerShellWindowsSpeechBackend,
    )

    backend = PowerShellWindowsSpeechBackend()
    voices = backend.list_voices(15)
    wav = backend.synthesize_wav(
        "Create a folder named Voice Demo in the test workspace. Create a file called note dot txt inside it containing Hello Virgo. Read it, replace Hello with Namaste, copy it to copy dot txt, move the copy to moved dot txt, then delete the entire Voice Demo folder into the Windows Recycle Bin. Never permanently delete anything.",
        voices[0],
        0,
        20,
    )
    with wave.open(io.BytesIO(wav)) as audio:
        pcm = audio.readframes(audio.getnframes())
        rate = audio.getframerate()
        assert audio.getsampwidth() == 2 and audio.getnchannels() == 1
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    result = {
        "connected": False,
        "audio_bytes": 0,
        "transcript": "",
        "tool_executed": False,
        "turn_complete": False,
    }
    try:
        async with asyncio.timeout(150):
            async with client.aio.live.connect(
                model=os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live"),
                config={
                    "response_modalities": ["AUDIO"],
                    "output_audio_transcription": {},
                    "input_audio_transcription": {},
                    "tools": [{"function_declarations": DECLARATIONS}],
                    "system_instruction": f"Speak Hinglish. Complete spoken file operations using file tools. The test workspace is {target}; create it if needed. Only touch paths within this workspace. Use Windows Recycle Bin only. Continue until all requested operations succeed. Read the edited file before deleting. Never permanently delete.",
                },
            ) as session:
                result["connected"] = True
                block = int(rate * 0.02) * 2
                for offset in range(0, len(pcm), block):
                    await session.send_realtime_input(
                        audio=types.Blob(
                            data=pcm[offset : offset + block],
                            mime_type=f"audio/pcm;rate={rate}",
                        )
                    )
                    await asyncio.sleep(0.02)
                await session.send_realtime_input(audio_stream_end=True)
                audio_sent = monotonic()
                while not result["turn_complete"]:
                    async for event in session.receive():
                        if event.tool_call:
                            responses = []
                            for call in event.tool_call.function_calls:
                                assert call.name.startswith("file_")
                                for key in ("path", "destination"):
                                    if key in (call.args or {}):
                                        assert Path(call.args[key]).resolve().is_relative_to(target.resolve())
                                actions.append(call.name)
                                output = execute_action(call.name, call.args or {})
                                result["tool_executed"] = output["ok"]
                                assert output["ok"], output
                                print(call.name + " passed", flush=True)
                                responses.append(
                                    types.FunctionResponse(
                                        id=call.id, name=call.name, response=output
                                    )
                                )
                            await session.send_tool_response(
                                function_responses=responses
                            )
                        content = event.server_content
                        if not content:
                            continue
                        if content.input_transcription:
                            result["input_transcript"] = result.get(
                                "input_transcript", ""
                            ) + (content.input_transcription.text or "")
                        if content.output_transcription:
                            result["transcript"] += (
                                content.output_transcription.text or ""
                            )
                        if content.model_turn:
                            for part in content.model_turn.parts:
                                if part.inline_data:
                                    if not result["audio_bytes"]:
                                        result["first_audio_after_input_seconds"] = (
                                            round(monotonic() - audio_sent, 2)
                                        )
                                    result["audio_bytes"] += len(part.inline_data.data)
                        if content.turn_complete and result["audio_bytes"] > 0:
                            result["turn_complete"] = True
    finally:
        await client.aio.aclose()
        result["actions"] = actions
        result["test_workspace"] = str(target)
        result["audio_source"] = "generated speech, not physical microphone"
        (ROOT / "Backend/voice-file-results.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        print(json.dumps(result), flush=True)
    from virgo.capabilities.tools.recycle_bin import entries
    expected = {"file_mkdir", "file_create", "file_read", "file_edit", "file_copy", "file_move", "file_delete"}
    assert expected <= set(actions), actions
    assert any(Path(e["original_path"]).parent == target for e in entries())
    print("Voice file lifecycle and Windows Recycle Bin entry verified: " + str(target), flush=True)
    assert (
        result["audio_bytes"] > 0
        and result["tool_executed"]
        and result["turn_complete"]
    )


if __name__ == "__main__":
    asyncio.run(run())
