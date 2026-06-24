from __future__ import annotations

from textual import events
from textual.widgets import TextArea


class PromptTextArea(TextArea):
    """Multiline prompt; Ctrl+Enter to send, Enter for newline."""

    def on_key(self, event: events.Key) -> None:
        if event.key not in ("ctrl+j", "ctrl+enter"):
            return
        submit = getattr(self.app, "_handle_prompt_submit", None)
        if not callable(submit):
            return
        event.prevent_default()
        event.stop()
        submit()
