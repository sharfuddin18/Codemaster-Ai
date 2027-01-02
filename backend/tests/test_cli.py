import io
from pathlib import Path

import httpx
import pytest

from app.models import CodeRequest
from cli_tools import ai
from cli_tools.ai import main, resolve_prompt


def test_multiline_prompt_is_preserved():
    prompt = 'Write Python code\n- read a CSV\n- validate it\nprint("hello")'
    assert resolve_prompt([prompt]) == prompt


def test_markdown_and_cplusplus_are_preserved():
    prompt = '# C++ task\n\n```cpp\n#include <iostream>\nint main() {\n    std::cout << "Hello";\n}\n```\n'
    assert resolve_prompt([prompt]) == prompt


def test_python_source_with_quotes_and_indentation_is_preserved():
    prompt = 'Fix this Python:\n\n    message = "hello"\n    if message:\n        print("quoted text")\n'
    assert resolve_prompt([prompt]) == prompt


def test_multiple_arguments_are_joined():
    assert resolve_prompt(["write", "Python", "code"]) == "write Python code"


def test_prompt_option_accepts_one_argument():
    prompt = "line one\nline two"
    assert resolve_prompt(["--prompt", prompt]) == prompt


def test_file_input_preserves_multiline_prompt(tmp_path: Path):
    prompt = "# pasted source\n\nint main() {\n    return 0;\n}\n"
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text(prompt, encoding="utf-8", newline="")
    assert resolve_prompt(["--file", str(prompt_file)]) == prompt


def test_stdin_preserves_multiline_input():
    prompt = "line one\n- line two\nline three\n"
    assert resolve_prompt(["--stdin"], stdin=io.StringIO(prompt)) == prompt


def test_no_arguments_reads_piped_stdin():
    prompt = "# pasted source\nprint('hello')\n"
    assert resolve_prompt([], stdin=io.StringIO(prompt)) == prompt


def test_stdin_rejects_extra_arguments():
    try:
        resolve_prompt(["--stdin", "extra"], stdin=io.StringIO("prompt"))
    except ValueError as exc:
        assert "cannot be combined" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_unknown_option_is_rejected():
    try:
        resolve_prompt(["--unknown"])
    except ValueError as exc:
        assert "Unknown option" in str(exc)
    else:
        raise AssertionError("expected ValueError")


@pytest.fixture
def sent(monkeypatch):
    """Record requests and answer them from the 'replies' dictionary."""
    log = {"requests": [], "replies": {}}

    def fake_request(method, url, **kwargs):
        log["requests"].append((method, url, kwargs))
        path = httpx.URL(url).path
        body = log["replies"].get(path, {"code": "print('ok')", "elapsed_ms": 5})
        return httpx.Response(200, json=body)

    monkeypatch.setattr(ai.httpx, "request", fake_request)
    monkeypatch.delenv("CODEMASTER_API_BASE_URL", raising=False)
    monkeypatch.delenv("CODEMASTER_API_KEY", raising=False)
    monkeypatch.setenv("PORT", "8000")
    return log


def test_main_sends_prompt_unchanged_to_generate_code(sent):
    prompt = 'Write C++ code\n\n#include <iostream>\nint main() {\n    std::cout << "Hello";\n}\n'
    assert main([prompt]) == 0
    method, url, kwargs = sent["requests"][0]
    assert (method, url) == ("POST", "http://127.0.0.1:8000/generate-code")
    assert kwargs["json"] == {"prompt": prompt}


def test_main_uses_configured_address_and_key(sent, monkeypatch):
    monkeypatch.setenv("CODEMASTER_API_BASE_URL", "http://127.0.0.1:9000/")
    monkeypatch.setenv("CODEMASTER_API_KEY", "test-key")
    assert main(["hello"]) == 0
    _, url, kwargs = sent["requests"][0]
    assert url == "http://127.0.0.1:9000/generate-code"
    assert kwargs["headers"] == {"x-api-key": "test-key"}


def test_main_rejects_empty_prompt_without_http_request(sent):
    assert main([""]) == 2
    assert sent["requests"] == []


def test_a_request_that_starts_like_a_command_is_still_a_request(sent):
    assert main(["fix", "a", "race", "condition", "in", "python"]) == 0
    assert main(["new", "python", "class"]) == 0
    assert [httpx.URL(url).path for _, url, _ in sent["requests"]] == ["/generate-code"] * 2


def _fix_reply(code, check=None):
    return {"/fix-code": {"code": code, "patch": "--- a\n+++ b", "elapsed_ms": 5, "check": check}}


def test_fix_changes_nothing_without_apply(sent, tmp_path):
    target = tmp_path / "app.py"
    target.write_text("x = 1\n", encoding="utf-8")
    sent["replies"] = _fix_reply("x = 2\n")
    assert main(["fix", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == "x = 1\n"


def test_fix_apply_keeps_backups_and_line_endings(sent, tmp_path):
    target = tmp_path / "app.py"
    target.write_bytes(b"x = 1\r\n")
    sent["replies"] = _fix_reply("x = 2\n")
    assert main(["fix", str(target), "make it 2", "--apply"]) == 0
    assert sent["requests"][0][2]["json"]["instructions"] == "make it 2"
    assert target.read_bytes() == b"x = 2\r\n"
    assert main(["fix", str(target), "--apply"]) == 0
    assert (tmp_path / "app.py.bak").read_bytes() == b"x = 1\r\n"
    assert (tmp_path / "app.py.1.bak").read_bytes() == b"x = 2\r\n"


def test_fix_refuses_to_apply_broken_python(sent, tmp_path):
    target = tmp_path / "app.py"
    target.write_text("x = 1\n", encoding="utf-8")
    sent["replies"] = _fix_reply("x = (", "Python error, line 1")
    assert main(["fix", str(target), "--apply"]) == 1
    assert target.read_text(encoding="utf-8") == "x = 1\n"


def test_server_that_is_not_running_gives_a_clear_message(monkeypatch, capsys):
    def refuse(*_args, **_kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(ai.httpx, "request", refuse)
    assert main(["status"]) == 1
    assert "start.ps1" in capsys.readouterr().err


def test_api_accepts_long_prompt_supported_by_phase_1():
    prompt = "x" * 10000
    request = CodeRequest(prompt=prompt)
    assert len(request.prompt) == 10000


def test_api_rejects_prompt_above_phase_1_limit():
    prompt = "x" * 20001
    try:
        CodeRequest(prompt=prompt)
    except ValueError:
        return
    except Exception as exc:
        assert "string_too_long" in str(exc) or "20000" in str(exc)
        return
    raise AssertionError("expected validation failure for prompt over 20000 characters")
