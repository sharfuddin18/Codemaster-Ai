"""Codemaster on the command line. Run it with .\\ai.ps1"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Sequence, TextIO

import httpx

PROJECT_DIR = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 600

USAGE = """Codemaster-AI

Ask and write
  ai ask "how does my login work?"      Answer a question, using your files and memory
  ai "write a python csv reader"        Write code
  ai --file prompt.txt                  Write code from a prompt saved in a file
  ai --fast ...                         Quicker answer from the small model, less accurate

Work on a file
  ai fix app.py ["what to change"]      Show the proposed change
  ai fix app.py ["what"] --apply        Make the change (the original is kept as app.py.bak)
  ai review app.py                      Find problems
  ai explain app.py                     Explain it in plain words

Your files
  ai learn C:\\path\\to\\project          Learn a folder (run again after changes)
  ai files                              Show what it has learned
  ai unlearn C:\\path\\to\\project        Forget a folder. Your files are not touched

Memory
  ai remember "I use Python 3.12"       Always keep this in mind
  ai memory                             Show remembered facts and the conversation
  ai forget 1                           Forget fact number 1
  ai new                                Start a fresh conversation

Other
  ai status                             Is everything running?
  ai screen                             Open the full terminal screen
"""


FAST = False  # set by --fast


class CliError(Exception):
    """A problem to show the user without a traceback."""


def base_url() -> str:
    """Use the same port as start.ps1: the PORT variable, then .env, then 8000."""
    if os.getenv("CODEMASTER_API_BASE_URL"):
        return os.environ["CODEMASTER_API_BASE_URL"].rstrip("/")
    port = os.getenv("PORT")
    env_file = PROJECT_DIR / ".env"
    if not port and env_file.is_file():
        found = re.findall(r"^\s*PORT\s*=\s*(\d+)", env_file.read_text(encoding="utf-8"), flags=re.MULTILINE)
        port = found[-1] if found else None
    return f"http://127.0.0.1:{port or 8000}"


def call(method: str, path: str, **kwargs) -> dict:
    key = os.getenv("CODEMASTER_API_KEY")
    try:
        response = httpx.request(
            method,
            f"{base_url()}{path}",
            headers={"x-api-key": key} if key else {},
            timeout=TIMEOUT_SECONDS,
            **kwargs,
        )
    except httpx.ConnectError:
        raise CliError("Codemaster is not running. Start it with: .\\start.ps1") from None
    except httpx.HTTPError as exc:
        raise CliError(f"Request failed: {exc or type(exc).__name__}") from exc
    try:
        data = response.json()
    except ValueError:
        raise CliError(f"Unexpected reply (HTTP {response.status_code})") from None
    if response.is_error:
        detail = data.get("detail", data)
        if isinstance(detail, list):  # validation errors
            detail = "; ".join(str(item.get("msg", item)) for item in detail)
        raise CliError(str(detail))
    return data


def resolve_prompt(argv: Sequence[str], *, stdin: TextIO | None = None) -> str:
    """Return the prompt exactly as given: as arguments, from a file or from stdin."""
    args = list(argv)
    if not args:
        if stdin is not None and not stdin.isatty():
            return stdin.read()
        raise ValueError("No prompt supplied")
    if args[0] == "--stdin":
        if len(args) != 1:
            raise ValueError("--stdin cannot be combined with other arguments")
        return (stdin or sys.stdin).read()
    if args[0] == "--file":
        if len(args) != 2:
            raise ValueError("--file requires exactly one path")
        return Path(args[1]).read_text(encoding="utf-8")
    if args[0] == "--prompt":
        if len(args) < 2:
            raise ValueError("--prompt requires a prompt")
        args = args[1:]
    elif args[0].startswith("-"):
        raise ValueError(f"Unknown option: {args[0]}")
    return args[0] if len(args) == 1 else " ".join(args)


def _text(args: list[str], what: str) -> str:
    text = " ".join(args).strip()
    if not text:
        raise ValueError(f"Add {what}")
    return text


def _model() -> dict:
    return {"model": "fast"} if FAST else {}


def _note(text: str) -> None:
    """Extra information goes to stderr, so '> file.py' saves only the code."""
    print(text, file=sys.stderr)


def _sources(provenance: dict | None) -> None:
    """Show the files that were quoted, or else the ones that were read."""
    if not provenance:
        return
    cited = [str(number) for number in provenance["cited_indices"]]
    for number, source in provenance["sources"].items():
        if number in cited or not cited:
            _note(f"  [{number}] {source['file']}{'' if cited else '  (read, not quoted)'}")


def _about(data: dict) -> None:
    _sources(data.get("provenance"))
    parts = [data.get("explanation"), data.get("check"), data.get("note"), f"{data['elapsed_ms'] / 1000:.0f} s"]
    _note("-- " + " | ".join(part for part in parts if part))


def generate(args: list[str]) -> None:
    prompt = resolve_prompt(args, stdin=sys.stdin)
    if not prompt.strip():
        raise ValueError("prompt is empty")
    data = call("POST", "/generate-code", json={"prompt": prompt, **_model()})
    print(data["code"])
    _about(data)


def ask(args: list[str]) -> None:
    data = call("POST", "/ask", json={"question": _text(args, "a question"), **_model()})
    print(data["answer"])
    _about(data)


def _read(args: list[str]) -> tuple[Path, str, list[str]]:
    path = Path(_text(args[:1], "the file to work on"))
    if not path.is_file():
        raise CliError(f"File not found: {path}")
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            return path, handle.read(), args[1:]
    except UnicodeDecodeError:
        raise CliError(f"{path} is not a UTF-8 text file") from None


def fix(args: list[str]) -> None:
    apply = "--apply" in args
    path, original, rest = _read([arg for arg in args if arg != "--apply"])
    code = original.replace("\r\n", "\n")
    payload = {"file_code": code, "file_path": path.name}
    if rest:
        payload["instructions"] = " ".join(rest)
    data = call("POST", "/fix-code", json=payload)
    if not data.get("patch"):
        print("No change suggested.")
        _about(data)
        return
    print(data["patch"])
    _about(data)
    if not apply:
        _note(f"Nothing was changed. To make this change, run it again with --apply ({path})")
        return
    if (data.get("check") or "").startswith("Python error"):
        raise CliError("Not applied: the suggested code is not valid Python")
    backup = path.with_name(path.name + ".bak")
    number = 1
    while backup.exists():  # never overwrite an earlier backup
        backup, number = path.with_name(f"{path.name}.{number}.bak"), number + 1
    backup.write_bytes(path.read_bytes())
    ending = "\r\n" if "\r\n" in original else "\n"
    path.write_text(data["code"], encoding="utf-8", newline=ending)
    _note(f"Changed {path}. The original is in {backup.name}")


def review(args: list[str]) -> None:
    _, code, rest = _read(args)
    payload = {"code": code, **({"focus": " ".join(rest)} if rest else {})}
    print(call("POST", "/review-code", json=payload)["result"])


def explain(args: list[str]) -> None:
    _, code, _ = _read(args)
    print(call("POST", "/explain-code", json={"code": code, "audience": "beginner"})["result"])


def _show_files(data: dict) -> None:
    if not data["sources"]:
        print("Nothing learned yet. Try: ai learn C:\\path\\to\\your\\project")
        return
    for source in data["sources"]:
        state = f"{source['files']} files, {source['chunks']} parts" if source["found"] else "FOLDER NOT FOUND"
        print(f"{source['path']}  ({state})")
    for item in data["skipped"]:
        _note(f"  skipped: {item}")


def learn(args: list[str]) -> None:
    folder = str(Path(_text(args, "the folder to learn")).expanduser().resolve())
    _note("Reading files. The first time can take a few minutes for a large folder...")
    data = call("POST", "/knowledge", json={"path": folder})
    _show_files(data)
    _note(f"-- {data['files_read']} new or changed files read")


def unlearn(args: list[str]) -> None:
    folder = str(Path(_text(args, "the folder to forget")).expanduser().resolve())
    _show_files(call("POST", "/knowledge/remove", json={"path": folder}))


def files(_: list[str]) -> None:
    _show_files(call("POST", "/knowledge/refresh"))


def _show_facts(facts: list[dict]) -> None:
    print("Remembered facts:" if facts else "No remembered facts.")
    for fact in facts:
        print(f"  {fact['id']}. {fact['text']}")


def remember(args: list[str]) -> None:
    _show_facts(call("POST", "/memory/facts", json={"text": _text(args, "what to remember")})["facts"])


def forget(args: list[str]) -> None:
    number = _text(args, "the number shown by 'ai memory'")
    if not number.isdigit():
        raise ValueError("forget needs the number shown by 'ai memory'")
    _show_facts(call("DELETE", f"/memory/facts/{number}")["facts"])


def show_memory(_: list[str]) -> None:
    data = call("GET", "/memory")
    _show_facts(data["facts"])
    print(f"\nLast {len(data['turns'])} messages:")
    for turn in data["turns"]:
        for who, text in (("You", turn["user"]), ("Codemaster", turn["ai"])):
            line = " ".join(text.split())
            print(f"  {who}: {line[:150]}{'...' if len(line) > 150 else ''}")


def new(_: list[str]) -> None:
    print(f"Fresh conversation started ({call('DELETE', '/memory')['removed']} messages cleared).")


def status(_: list[str]) -> None:
    health = call("GET", "/health")
    library = call("GET", "/knowledge")
    print(f"Codemaster: {health['status']}{'' if health['activated'] else ', switched off'}")
    print(f"Model:      {health['active_agent']}")
    for name in health.get("missing_models", []):
        print(f"Missing:    {name}  (run: ollama pull {name})")
    if health["details"].get("last_error"):
        print(f"Ollama:     {health['details']['last_error']}")
    print(f"Your files: {library['files']} files in {len(library['sources'])} folders")


def screen(_: list[str]) -> None:
    from backend.tui_app import TerminalDashboard

    TerminalDashboard(base_url()).run()


COMMANDS = {
    "ask": ask, "fix": fix, "review": review, "explain": explain, "learn": learn, "unlearn": unlearn,
    "files": files, "remember": remember, "forget": forget, "memory": show_memory, "new": new,
    "status": status, "screen": screen,
}
FILE_COMMANDS = {"fix", "review", "explain"}


def _is_command(args: list[str]) -> bool:
    """Tell 'fix app.py' from an unquoted request such as 'fix a race condition in python'."""
    if not args or args[0] not in COMMANDS:
        return False
    if args[0] in FILE_COMMANDS and len(args) > 1:
        return Path(args[1]).exists() or bool(Path(args[1]).suffix)
    return not (args[0] in {"files", "memory", "new", "status", "screen"} and len(args) > 1)


def main(argv: Sequence[str] | None = None) -> int:
    global FAST
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = list(sys.argv[1:] if argv is None else argv)
    FAST = args[:1] == ["--fast"]
    if FAST:
        args = args[1:]
    if args[:1] in (["-h"], ["--help"], ["help"]) or (not args and sys.stdin.isatty()):
        print(USAGE)
        return 0
    try:
        if _is_command(args):
            COMMANDS[args[0]](args[1:])
        else:
            generate(args)
    except (OSError, ValueError) as exc:
        print(f"Input error: {exc}. For help: ai --help", file=sys.stderr)
        return 2
    except CliError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(PROJECT_DIR))
    raise SystemExit(main())
