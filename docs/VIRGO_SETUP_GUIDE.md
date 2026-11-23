# Virgo setup guide

1. Use the existing Windows launch script or the repository's documented Python environment.
2. Set `GEMINI_API_KEY` in the existing local `VIRGO AI1/Backend/.env` file. Keep it local and never include it in reports.
3. Select Gemini and an installed voice in Settings. Check microphone and speaker devices in Health before starting hands-free voice.
4. Open Security from the sidebar, choose an existing absolute local workspace, attest authorization, choose a defensive objective, and select only log paths that should be reviewed.
5. Choose Analyze read-only. Review each finding's evidence and recommendation. Cancel stops the active analysis. Export report writes JSON to a user-selected path. Assessment history stays under the configured Virgo data directory.
6. Dependency advisories run only if pip-audit or OSV-Scanner is installed and discoverable. Scans may require internet access. Tool discovery does not invoke external scanners.
7. Localhost reachability is a separate explicit action limited to one port on `127.0.0.1`.
