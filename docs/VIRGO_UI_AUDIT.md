# VIRGO UI audit

The production path is Launch-VIRGO.ps1, Frontend/launch.py, apps.desktop.bootstrap.run(), VirgoMainWindow, ShellView, and StageOneScreens. The active chat is the PySide6 ConversationView in stage_one.py. Its shell stylesheet is in shell_view.py. The separate legacy voice presentation classes are outside the active conversation path. The in-use ReferenceOrbWidget switches between the home layout, floating orb, and expanded chat page.

The old Markdown browser froze its maximum width at the last viewport width. Its fixed height was computed from that layout. Together these could prevent reflow and clip content. User rows allocated a large fixed proportion regardless of content, and the User and Copy header added height. Every streaming chunk rebuilt nested rich-text and code widgets. The composer was a single-line QLineEdit.

The controller connects Enter and Send to send_text and retains the existing interruption, voice, microphone, history, project, task, settings and creation surfaces. Attachment opens the existing creation tools entry. StageOneScreens owns sidebar collapse and page navigation.

Git status showed substantial pre-existing changes, including both UI files and protected backend files. Byte-for-byte copies of both edited source files were saved before edits in _test_tmp/ui-upgrade-checkpoint. The focused baseline passed 9 tests with Backend on PYTHONPATH. The full comparison was run later using those checkpoint UI modules and the same backend tree.
