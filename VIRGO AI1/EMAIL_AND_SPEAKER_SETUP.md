# Virgo email verification and speaker profiles

Email verification needs an SMTP service that supports STARTTLS and authenticated sending. Add these settings to the existing `VIRGO AI1/Backend/.env` using your provider's instructions; never share credentials in chat:

VIRGO_SMTP_HOST=your-smtp-host
VIRGO_SMTP_PORT=587
VIRGO_SMTP_USER=your-smtp-username
VIRGO_SMTP_PASSWORD=your-app-password
VIRGO_SMTP_FROM=your-sender-address

When all required values are configured, restart Virgo. It sends an 8-digit code to the entered email and binds the first successfully verified address to the local workspace. Later starts require a fresh code to that address. An existing owner binding still requires verification even if SMTP configuration is subsequently missing. Until SMTP is configured and no owner has been bound, the current workspace remains accessible; this avoids locking out existing users before email delivery is configured. OTPs expire after five minutes and are accepted once, with up to five attempts and a 60-second resend interval per app session.

This is a local desktop gate, not a secure cloud identity service. Someone with access to the Windows account, local files or SMTP credentials can bypass or alter it. Protect the Windows account and .env. No cloud sync, account recovery, cross-device account or encrypted data storage is implemented.

Speaker matching works only with the Dictate button, not Gemini Live voice. Speak clearly for at least two seconds. If a voice is unknown, Virgo asks whether to save a local profile and then asks for a name. Only save the person's profile with their consent. Disable identification or remove a profile in Settings. Embeddings are stored locally in the Virgo data directory, not encrypted; recordings are not intentionally saved. Matches are tentative, can be wrong, are not calibrated for this room or microphone, and must not authorize sensitive actions. For source installation, `pip install -r Backend/requirements-speaker.txt` and a supported model file in `Database/models/speaker/campplus.onnx` are required. The model and dependency are not in the earlier experimental EXE.
