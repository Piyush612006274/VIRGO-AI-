# Virgo security architecture

## Trust boundaries

The security analyzer accepts an existing canonical local directory, an explicit ownership attestation, and bounded read-only scope. `SecurityAnalysisCoordinator` walks only recognized text files within limits, excludes caches/build/model/data folders, skips sensitive credential filenames, and requires selected paths for log files. Tool-generated commands never bypass these checks.

Localhost network visibility is a separate operation, limited by typed scope to `127.0.0.1`, one target, one port in the UI, and a short timeout. A separate explicit permission gate is required. General external host scans are not enabled. Remediation is previewed and goes through the creation permission/journal workflow.

## Optional scanners

The registry reports whether Nmap, TShark, ZAP, Burp, Semgrep, Bandit, pip-audit, OSV-Scanner, and YARA are discoverable. This is availability metadata only. Current execution integrates pip-audit for requirements files and OSV-Scanner for npm lockfiles when installed. Commands are argv-based with `shell=False`, bounded timeouts, and structured JSON parsing. Other tools require a reviewed adapter before execution.

## Reporting and audit

Findings carry severity, deterministic category, source check, evidence summary, confidence, and remediation guidance. Reports export as JSON and assessment records are stored under the configured data directory in `security/audit.sqlite3`. Static detections are potential findings until independently validated.

## Limitations

The local static analyzer does not establish exploitability. External vulnerability and malware reputation databases are not bundled. Scope ownership is user-attested. Privileged system state, network ranges, exploit validation, credential testing, stealth, persistence, and destructive operations are not supported.
