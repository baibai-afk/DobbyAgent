from agent.prompts.client_context import format_client_context_block


def test_format_client_context_block_full():
    block = format_client_context_block(
        {
            "window_title": "api.py - backend - Visual Studio Code",
            "process_name": "Code",
            "exe_path": r"C:\Programs\Code.exe",
            "open_file_hint": "api.py",
            "app_label": "Visual Studio Code",
        }
    )
    assert block is not None
    assert "Desktop context" in block
    assert "api.py" in block
    assert "Visual Studio Code" in block
    assert "tailor answers" in block


def test_format_client_context_block_empty():
    assert format_client_context_block(None) is None
    assert format_client_context_block({}) is None


def test_format_client_context_block_title_only():
    block = format_client_context_block({"window_title": "Untitled - Notepad"})
    assert block is not None
    assert "Untitled - Notepad" in block
