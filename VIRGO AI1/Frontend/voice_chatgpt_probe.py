"""Generated speech probes Virgo's Gemini Live tool plan without changing ChatGPT."""
import asyncio, io, json, os, wave
from pathlib import Path
from launch import configure
configure()
from google import genai
from google.genai import types
from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action
from virgo.providers.tts.windows_speech_provider import PowerShellWindowsSpeechBackend

PROMPT = "Please send my Downloads website designing index dot HTML file to ChatGPT so it can review the website. Upload the whole file once, or send the entire HTML in one message. Do not type it two lines at a time."

async def main():
    tts = PowerShellWindowsSpeechBackend()
    wav = tts.synthesize_wav(PROMPT, tts.list_voices(15)[0], 0, 20)
    with wave.open(io.BytesIO(wav)) as stream:
        pcm, rate = stream.readframes(stream.getnframes()), stream.getframerate()
    result = {"input": "", "output": "", "calls": [], "events": [], "audio_bytes": 0, "complete": False, "share_result": None}
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    try:
        async with asyncio.timeout(100):
            async with client.aio.live.connect(model=os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live"), config={"response_modalities":["AUDIO"],"output_audio_transcription":{},"input_audio_transcription":{},"tools":[{"function_declarations":DECLARATIONS}],"system_instruction":"You are Virgo. Speak natural Hinglish. For a request to give a local file to ChatGPT, find its absolute path and the ChatGPT window ID, then call share_file_for_review once. Never use run_command, terminal commands, desktop_type or browser_fill to transfer it. Do not claim completion without tool results."}) as session:
                block = int(rate*0.02)*2
                for offset in range(0,len(pcm),block):
                    await session.send_realtime_input(audio=types.Blob(data=pcm[offset:offset+block],mime_type=f"audio/pcm;rate={rate}"))
                    await asyncio.sleep(0.02)
                await session.send_realtime_input(audio_stream_end=True)
                while not result["complete"]:
                    async for event in session.receive():
                        if event.tool_call:
                            responses=[]
                            for call in event.tool_call.function_calls:
                                args=call.args or {}
                                result["calls"].append({"name":call.name,"arg_keys":list(args)})
                                if call.name == "share_file_for_review":
                                    if result["share_result"] is None:
                                        output=execute_action(call.name,args)
                                        result["share_result"]={k:v for k,v in output.items() if k != "path"}
                                    else:
                                        output=result["share_result"]
                                elif call.name in {"file_read","file_list","browser_windows","desktop_windows","browser_read"}:
                                    output=execute_action(call.name,args)
                                    if call.name=="file_read" and output.get("ok"):
                                        result["file_bytes"]=len(output["content"].encode())
                                else:
                                    output={"ok":False,"message":"Live test stopped before changing browser or transmitting the file; report the proposed next step."}
                                responses.append(types.FunctionResponse(id=call.id,name=call.name,response=output))
                            await session.send_tool_response(function_responses=responses)
                        c=event.server_content
                        if not c: continue
                        if c.input_transcription: result["events"].append("input"); result["input"]+=(c.input_transcription.text or "")
                        if c.output_transcription: result["output"]+=(c.output_transcription.text or "")
                        if c.model_turn:
                            for part in c.model_turn.parts:
                                if part.inline_data: result["audio_bytes"]+=len(part.inline_data.data)
                        if c.turn_complete and (result["audio_bytes"] or result["output"]): result["complete"]=True
    finally:
        await client.aio.aclose()
        print(json.dumps(result,ensure_ascii=False))

if __name__=="__main__": asyncio.run(main())





