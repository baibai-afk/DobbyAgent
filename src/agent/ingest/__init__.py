from agent.ingest.inbox import Attachment, copy_to_inbox, infer_kind

__all__ = [
    "Attachment",
    "copy_to_inbox",
    "infer_kind",
    "attach_files",
    "format_attachments_summary",
]


def __getattr__(name: str):
    if name == "attach_files":
        from agent.ingest.attach import attach_files

        return attach_files
    if name == "format_attachments_summary":
        from agent.ingest.attach import format_attachments_summary

        return format_attachments_summary
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
