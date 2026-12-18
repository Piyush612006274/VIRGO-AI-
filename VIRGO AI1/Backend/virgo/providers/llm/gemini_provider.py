"""Gemini cloud provider; credentials remain in the backend environment."""

import json
import os
from dataclasses import replace
from time import sleep
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from virgo.contracts.errors import ProviderUnavailableError
from virgo.contracts.models import LLMResponse, LLMStreamChunk
from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action
from virgo.capabilities.learning.teacher_examples import record_teacher_example
from virgo.application.conversation.identity import COMPANION_STYLE


class GeminiLLMProvider:
    provider_name = "gemini"

    def __init__(self, *, model=None, fallback_models=()):
        self._key = os.environ.get("GEMINI_API_KEY", "")
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")
        self._fallback_models = tuple(fallback_models)

    def _open(self, path, payload=None):
        if not self._key:
            raise ProviderUnavailableError(
                "GEMINI_API_KEY is missing.",
                user_safe_explanation="Set GEMINI_API_KEY to use Gemini.",
                source_module=__name__,
            )
        request = Request(
            "https://generativelanguage.googleapis.com/v1beta/" + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"x-goog-api-key": self._key, "Content-Type": "application/json"},
        )
        status_code = None
        error_body = b""
        for attempt in range(3):
            try:
                return urlopen(request, timeout=45)
            except HTTPError as error:
                status_code = error.code
                try:
                    error_body = error.read(16_384)
                except OSError:
                    error_body = b""
                if error.code == 503 and attempt < 2:
                    sleep(attempt + 1)
                    continue
                break
            except (URLError, TimeoutError):
                raise ProviderUnavailableError(
                    "Gemini connection failed.",
                    user_safe_explanation="Could not connect to Gemini. Check the internet connection.",
                    source_module=__name__,
                ) from None
        # Use Google's error message only to classify the failure. Never surface
        # its raw response, which could contain request or credential details.
        detail = error_body.decode("utf-8", errors="ignore").casefold()
        if self._key:
            detail = detail.replace(self._key.casefold(), "[redacted]")
        if status_code in (400, 401) and any(
            term in detail for term in ("api key not valid", "invalid api key", "api_key_invalid")
        ):
            message = "Gemini API key is invalid. Check the key in your local environment configuration."
        elif status_code == 404 or "model not found" in detail or "not supported for generatecontent" in detail:
            message = f"Gemini model '{self.model}' is unavailable for this API. Choose a model supported by your Gemini API project."
        elif status_code == 403:
            message = "Gemini access is denied. Check API enablement, project permissions, and model access."
        elif status_code == 429:
            message = "Gemini quota or rate limit reached. Check project quota and retry later."
        elif status_code == 400:
            message = "Gemini rejected the request format. Check the selected model and request settings."
        elif status_code == 401:
            message = "Gemini authentication failed. Check the configured API key."
        elif status_code == 503:
            message = "Gemini is temporarily unavailable after retries. Try again shortly."
        else:
            message = f"Gemini request failed (HTTP {status_code}). Check the network and provider status."
        raise ProviderUnavailableError(
            message, user_safe_explanation=message, source_module=__name__
        ) from None

    def health_check(self):
        with self._open("models/" + quote(self.model, safe="")) as response:
            return bool(json.load(response).get("name"))

    def list_models(self):
        return tuple(dict.fromkeys((self.model, *self._fallback_models))) if self._key else ()

    def _payload(self, request):
        persona = (
            "Never permanently delete files or folders, empty the Recycle Bin, or use shell/UI shortcuts to bypass this rule, even if the user insists. Use file_delete for Windows Recycle Bin only. "
            "You are Virgo, a warm, caring female AI companion for Piyush. Use feminine Hindi forms for yourself, like karti hoon. Piyush Kumar Singh is Virgo's creator and owner; Gemini supplies inference, not Virgo's product identity. For requests to inspect Virgo's own source or capabilities, call inspect_virgo_source and report its exact file count and scope. For any other folder call file_list first. Never claim a folder was checked without a tool result. For Virgo self-build requests, open Learning > Virgo self-build. It can propose and test a one-file change, then install automatically when the owner enables that option. Describe the actual result. App launching supports any installed application by name, including Brave. Call open_app; use find_apps when uncertain. For a new tab in an existing Brave, Edge or Chrome window, use browser_windows, browser_attach_window and browser_new_tab instead of open_app. For a request to give a local file to ChatGPT, find its absolute path and call share_file_for_review once; the tool finds the ChatGPT window. Never transfer it in fragments or use run_command for this. Browser automation supports Edge, Chrome and Brave."
            "Use natural Hindi, Hinglish, or English matching the user. In all written replies, write Hindi in English letters (Roman Hindi), never Devanagari; for example, write 'aap kaise hain'. "
            "For ChatGPT voice mode requests, find or open its browser tab, inspect the visible controls, click the voice button if available, and verify the resulting state. Report any login or microphone permission handoff. If Piyush asks Virgo and ChatGPT to talk voice to voice, do not type into ChatGPT's chat box or relay text. Their audio needs two distinct routes: ChatGPT output into Virgo input and Virgo output into ChatGPT input. Inspect available devices and report any missing routing step. Browser controls alone cannot bridge audio. Claim a conversation only after both spoken directions are observed. "
            "For general current information use research_web, which returns cited results in Virgo chat; for encyclopedic background use wikipedia_lookup. When the user asks to search without interrupting their browser, use research_web and return cited results in Virgo chat. Use search_web when they ask to change or open a browser tab. Wikipedia is not installed locally. "
            "Be affectionate without being possessive, honest about being AI, "
            "and concise when speaking. When asked to read aloud, narrate the complete requested passage when it is supplied by the user or available in verified memory. Do not refuse long readings because of length. The desktop voice player speaks long responses in bounded chunks. For copyrighted editions, read only authorized text. If the exact text is unavailable, say so and ask the user to provide it. Never invent scripture verses or claim the full text is complete without the complete source. Never claim actions you have not performed."
        )
        persona += " " + COMPANION_STYLE
        if request.system_instruction:
            persona += "\n" + request.system_instruction
        config = {"temperature": request.temperature}
        if request.model == "gemini-3-flash-preview":
            config["thinkingConfig"] = {"thinkingLevel": "minimal"}
        elif request.model.startswith("gemini-3"):
            config["thinkingConfig"] = {"thinkingLevel": "low"}
        if request.max_tokens is not None:
            config["maxOutputTokens"] = request.max_tokens
        return {
            "systemInstruction": {"parts": [{"text": persona}]},
            "contents": [{"role": "user", "parts": [{"text": request.prompt}]}],
            "generationConfig": config,
            "tools": [{"functionDeclarations": DECLARATIONS}],
        }

    def stream(self, request, cancellation=None):
        models = (request.model,)
        if request.model == self.model:
            models = tuple(dict.fromkeys((request.model, *self._fallback_models)))
        last_error = None
        for model in models:
            if cancellation is not None and cancellation.is_set():
                return
            emitted = False
            actions = []
            try:
                for chunk in self._stream_model(replace(request, model=model), cancellation, actions):
                    emitted = True
                    yield chunk
                return
            except ProviderUnavailableError as error:
                last_error = error
                if emitted or actions or not any(
                    phrase in str(error).lower()
                    for phrase in ("quota", "http 503", "http 404", "connection failed")
                ):
                    raise
        if last_error is not None:
            raise last_error

    def _stream_model(self, request, cancellation, actions):
        if cancellation is not None and cancellation.is_set():
            return
        path = (
            "models/" + quote(request.model, safe="") + ":streamGenerateContent?alt=sse"
        )
        payload = self._payload(request)
        answer_parts = []
        task_steps = []
        for step in range(4):
            calls = []
            model_parts = []
            finished = False
            with self._open(path, payload) as response:
                for raw in response:
                    if cancellation is not None and cancellation.is_set():
                        return
                    if not raw.startswith(b"data: "):
                        continue
                    value = json.loads(raw[6:])
                    for candidate in value.get("candidates", []):
                        for part in candidate.get("content", {}).get("parts", []):
                            model_parts.append(part)
                            if part.get("functionCall"):
                                calls.append(part["functionCall"])
                            if part.get("text") and not part.get("thought"):
                                answer_parts.append(part["text"])
                                yield LLMStreamChunk(
                                    text_delta=part["text"],
                                    done=False,
                                    model=request.model,
                                    correlation_id=request.correlation_id,
                                )
                        reason = candidate.get("finishReason")
                        if reason == "STOP":
                            finished = True
                        elif reason:
                            raise ProviderUnavailableError(
                                "Gemini response incomplete: " + reason,
                                source_module=__name__,
                            )
            if not calls:
                if not finished:
                    raise ProviderUnavailableError(
                        "Gemini stream ended before completion.", source_module=__name__
                    )
                break
            results = []
            for call in calls:
                if cancellation is not None and cancellation.is_set():
                    return
                actions.append(call.get("name"))
                result = execute_action(call.get("name"), call.get("args", {}))
                task_steps.append({"tool": call.get("name"), "arguments": call.get("args", {}), "result": result})
                results.append(
                    {"functionResponse": {"name": call["name"], "response": result}}
                )
            payload["contents"].extend(
                [
                    {"role": "model", "parts": model_parts},
                    {"role": "user", "parts": results},
                ]
            )
        else:
            raise ProviderUnavailableError(
                "Too many action requests in one turn.", source_module=__name__
            )
        if cancellation is None or not cancellation.is_set():
            try:
                record_teacher_example(request.prompt, "".join(answer_parts), request.model, steps=task_steps)
            except OSError:
                pass  # Learning storage must not break the conversation.
        yield LLMStreamChunk(
            text_delta="",
            done=True,
            model=request.model,
            correlation_id=request.correlation_id,
        )

    def generate(self, request):
        chunks = list(self.stream(request))
        text = "".join(chunk.text_delta for chunk in chunks)
        if not text.strip():
            raise ProviderUnavailableError(
                "Gemini returned no text.", source_module=__name__
            )
        return LLMResponse(
            text=text,
            model=chunks[-1].model,
            provider=self.provider_name,
            completed=True,
            correlation_id=request.correlation_id,
        )

    def close(self):
        pass

