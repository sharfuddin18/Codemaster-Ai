# Codemaster-AI

A private coding assistant that runs on your own computer. It writes, fixes, reviews and explains code, answers questions about your files, and remembers your conversation. Nothing you type or teach it leaves the computer.

Created by [Sharfuddin Ahmed](https://github.com/sharfuddin18).

## Start and stop

In PowerShell, from this project's folder:

```powershell
.\start.ps1
```

The first time on a new computer, install [Python 3.12](https://www.python.org/downloads/) and [Ollama](https://ollama.com/download), then run `.\setup.ps1`.

No administrator window and no Docker. When you finish: `.\stop.ps1`

## Use it

| What you want | Command |
|---|---|
| Ask a question | `.\ai.ps1 ask "how does my login work?"` |
| Write code | `.\ai.ps1 "write a python csv reader"` |
| Save the code to a file | `.\ai.ps1 "write a python csv reader" > reader.py` |
| Fix a file (shows the change first) | `.\ai.ps1 fix app.py "handle empty lists"` |
| Make that change (keeps `app.py.bak`) | `.\ai.ps1 fix app.py "handle empty lists" --apply` |
| Review or explain a file | `.\ai.ps1 review app.py` / `.\ai.ps1 explain app.py` |
| Teach it a folder | `.\ai.ps1 learn C:\path\to\project` |
| See what it has learned | `.\ai.ps1 files` |
| Remember something for good | `.\ai.ps1 remember "I use Python 3.12"` |
| Start a fresh conversation | `.\ai.ps1 new` |
| Use the quick, less accurate model | `.\ai.ps1 --fast ask "what is a closure?"` |
| Full terminal screen | `.\ai.ps1 screen` |
| Check that everything is running | `.\ai.ps1 status` |
| All commands | `.\ai.ps1 --help` |

It is also a web service. Open http://127.0.0.1:8000/docs to try every function in the browser. The older `curl` commands (`/health`, `/activate-agent`, `/generate-code`) work the same way.

## Know its limits

- **Always read the code before you use it.** The model is small enough for a laptop, so it can get logic wrong. The automatic check only finds Python syntax errors and undefined names.
- **It is slow on a laptop without a graphics card.** Expect roughly 15 seconds to 2 minutes. The first answer after a pause is slower because the model has to load.
- **It reads text and code files**, not PDF, Word or Excel. Files over 1 MB and files named like passwords or keys are skipped. A password written inside an ordinary file is not detected, so choose the folders you teach it with care.
- After you change files in a learned folder, run `.\ai.ps1 files` to refresh them.

## Where everything is

```text
codemaster-ai/
├── start.ps1, stop.ps1    Start and stop
├── ai.ps1                 The command line
├── setup.ps1              First-time setup on a new computer
├── backend/app/           The program
│   ├── routes/            Web functions: ask, generate, fix, review, library, memory
│   ├── services/          File library (RAG), search, memory, patches
│   ├── llm/               Choosing and running the model
│   └── agents/            Instructions sent to the model
├── backend/tui_app.py     The terminal screen
├── backend/tests/, tests/ Automatic tests
├── scripts/, benchmarks/  Speed and quality measurements
└── data/                  YOUR data: learned folders, memory, logs. Not sent to GitHub
```

To back up your data, copy the `data` folder. To move to another computer, copy the project without `.venv` and run `.\setup.ps1`.

## Settings

Create a file named `.env` in this folder. Every setting and its default is in `backend/app/config.py`. For example:

```text
CODE_MODEL=qwen2.5-coder:7b
PORT=8010
```

Keep `HOST` at `127.0.0.1`. If you ever open it to other computers, set an `API_KEY` too.

## Connect it to other tools (MCP)

Editors and assistants that support MCP over HTTP can use `http://127.0.0.1:8000/mcp-protocol/`. It offers search, generate, fix, review and explain.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest --import-mode=importlib backend tests
```

More: [ARCHITECTURE.md](ARCHITECTURE.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md). License: MIT.
