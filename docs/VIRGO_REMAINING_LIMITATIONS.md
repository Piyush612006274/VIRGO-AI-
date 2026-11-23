# Virgo remaining limitations

- Live Gemini availability depends on valid local configuration and network access. This work did not verify a live provider round trip.
- Hindi voice quality depends on the installed Windows Speech voices.
- Nmap, TShark, OWASP ZAP, Burp Suite, Semgrep, Bandit, OSV-Scanner, YARA and pip-audit are optional. Availability does not imply a supported execution adapter. Only pip-audit and OSV-Scanner received dependency-audit adapters in this change.
- Network scope is localhost-only. No remote host discovery or penetration tests run.
- Static findings require human validation and do not prove exploitability or absence of vulnerabilities.
- Email/social integrations, payment actions, smart-home control, full media generation, PostgreSQL/pgvector, and independent SLM training require additional providers or implementations.
- Physical microphone and speaker hardware were not tested.
