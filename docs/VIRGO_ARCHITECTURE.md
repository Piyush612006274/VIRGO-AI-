# Virgo architecture notes

The desktop controller in `VIRGO AI1/Frontend/apps/desktop/controller.py` composes the PySide UI, model router, voice services, session repository, and knowledge repository. The `ModelRouter` resolves explicit model names to provider implementations. The default reasoning path now advertises Gemini only; `VirgoSLMProvider` remains an independent adapter for future explicit use. Gemini Live voice has its own path.

SQLite remains the local default for sessions, settings, knowledge, evidence, and preferences. Retrieved claims and preferences are runtime context, not trained model weights. Future SLM deployment should require an explicit user selection and a versioned artifact manifest. Benchmark a quantized CPU build on representative low-memory laptops and phones using peak RSS, model load time, first-token latency, tokens/second, battery draw, and task quality. No SLM training or mobile benchmark was performed here.

Browser automation has an isolated persistent profile path but also personal-session attach functions. Personal attach should be gated by a scoped permission before use. Tool policy should centralize schemas, risk, timeout, evidence verification, and audit logging across all action modules; the current Creation Engine registry is narrower than the full dispatcher.
