
# Virgo remaining issues

Priority order:

1. Gate `browser_attach` and `browser_attach_window` behind explicit personal-session authorization; verify page content after actions. Existing attach support is present but permission enforcement has not been established.
2. Remove or explicitly label automatic Gemini model fallback in the self-build path; test API errors and saved model selection in the UI.
3. Test voice endpointing, interruptions, complete transcript capture, and first-response latency with real devices. Record resource usage.
4. Extend the tool registry beyond Creation Engine, persist scoped decisions, and add separate approval for deletion, sending messages, and pushing code.
5. Test source-tree discovery, bounded reads, and indexing across installed and source layouts.
6. Exercise SQLite schema migration, integrity, user-scope separation, preference consent, feedback, and provenance retrieval.
7. Run the required live Qt smoke test, broader Python suite, UI accessibility checks, and any located Rust tests. No Rust crate was found in the inspected `VIRGO AI1` tree.
8. Define optional PostgreSQL/pgvector only after a measured retrieval or multi-user scale need; retain SQLite by default.
