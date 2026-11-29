# VIRGO UI upgrade report

**PARTIAL**

The desktop remains native PySide6. The implementation uses current-width text layout, content-sized right-aligned user bubbles, plain-text user messages, full-width assistant responses and coalesced streaming updates. The composer expands to six lines, uses Enter to send and Shift+Enter for a newline, and retains the original control signals. The chat adds Jump to latest, assistant and code copy controls, and a user-message copy action in the context menu. The dark palette, 252 logical pixel sidebar, welcome typography and reading width are applied in the active shell.

Native Qt GitHub Markdown renders headings, lists, tables, inline formatting and blockquotes. Raw HTML is disabled, resource loads are blocked, and anchors cannot navigate. Fenced code uses the existing native syntax highlighter and can scroll horizontally. Independent horizontal scrolling for wide Markdown tables and safe interactive hyperlink opening remain incomplete. The welcome composer remains in the shared footer. The existing orb remains in its home, floating and expanded chat positions.

Source changes are limited to Frontend/apps/desktop/views/stage_one.py and shell_view.py. The controller and protected provider, tool, storage, security, audio and launcher sources received no edits for this task. Existing user data and credentials were preserved by the UI implementation. No changes were committed or pushed.

Desktop fixture captures are under [virgo-ui-screenshots](virgo-ui-screenshots/), with ui-baseline and ui-upgrade prefixes where available. The fixture opens the native production window class with injected chat content. Captures cover the empty state, long text, Markdown, orb, collapsed/resized and maximized windows. The orb capture verifies the expanded presentation, not live voice. The complete production-launch visual matrix remains unverified.

To roll back, compare the two current view files with the matching copies in _test_tmp/ui-upgrade-checkpoint. Restore those two copies only if no subsequent edits would be lost. Otherwise reverse just the UI-upgrade differences. Restart Virgo to load the restored files.
