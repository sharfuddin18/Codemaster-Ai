import os
from typing import Any

import httpx
from rich.markdown import Markdown
from rich.markup import escape
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    RichLog,
    Static,
    TextArea,
    Tree,
)

API_HEADERS = (
    {"x-api-key": os.environ["CODEMASTER_API_KEY"]}
    if os.getenv("CODEMASTER_API_KEY")
    else {}
)


class CodeOutputView(Static):
    """Shows generated or fixed code, or an answer."""

    def update_code(self, code: str, language: str = "python"):
        if not code:
            self.update(Panel("No code output yet.", title="Code Output"))
            return

        if language == "answer":
            self.update(Panel(Markdown(code), title="Answer"))
            return

        syntax = Syntax(code, language, theme="monokai", line_numbers=True)
        self.update(Panel(syntax, title="Code Output"))


class ProvenanceView(Static):
    """Displays provenance metadata and retrieved source chunks."""

    def update_provenance(self, provenance: dict[str, Any] | None):
        if not provenance:
            self.update(Panel("No provenance metadata available.", title="Provenance"))
            return

        table = Table(show_header=True, header_style="bold cyan")
        table.add_column("Index", justify="center", width=6)
        table.add_column("File", min_width=20)
        table.add_column("Snippet", min_width=40, overflow="fold")

        cited = provenance.get("cited_indices", [])
        for idx, source in provenance.get("sources", {}).items():
            snippet = source.get("snippet", "").replace("\n", " ")
            if len(snippet) > 120:
                snippet = snippet[:117] + "..."
            table.add_row(f"{idx}{' *' if int(idx) in cited else ''}", escape(source.get("file", "unknown")), escape(snippet))

        subtitle = "* quoted in the answer" if cited else "read, but not quoted in the answer"
        self.update(Panel(table, title="Files used", subtitle=subtitle))


class TerminalDashboard(App):
    """Interactive terminal dashboard for Codemaster-AI."""

    CSS = """
    Screen { layout: grid; grid-size: 3 2; grid-columns: 1fr 2fr 3fr; grid-rows: 3fr 2fr; }
    #sidebar { row-span: 2; padding: 1; border: solid green; }
    #control-pane { row-span: 2; padding: 1; border: solid blue; }
    #output-pane { padding: 0 1; border: solid yellow; }
    #provenance-pane { padding: 0 1; border: solid magenta; }
    #code-input { height: 1fr; }
    #activity-log { height: 1fr; margin-top: 1; }
    #buttons { height: 3; }
    #buttons Button { width: 1fr; min-width: 8; }
    """

    TITLE = "Codemaster-AI"

    def __init__(self, backend_url: str = "http://127.0.0.1:8000"):
        super().__init__()
        self.backend_url = backend_url

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)

        with Container(id="sidebar"):
            yield Static("Codemaster-AI", classes="bold")
            tree = Tree("Learned files", id="files-tree")
            tree.root.expand()
            yield tree

        with Vertical(id="control-pane"):
            yield Static("Ask a question, or describe the code you want.", classes="bold")
            yield Input(placeholder="Your question or request...", id="prompt-input")
            yield Input(placeholder="Language (optional)", id="language-input")
            yield TextArea(placeholder="Paste code to fix here...", id="code-input")
            yield Input(placeholder="Fix instructions (optional)", id="instructions-input")
            with Horizontal(id="buttons"):
                yield Button("Ask", id="ask-btn", variant="success")
                yield Button("Generate", id="generate-btn", variant="primary")
                yield Button("Fix", id="fix-btn", variant="warning")
            yield RichLog(id="activity-log", markup=True, wrap=True)

        with VerticalScroll(id="output-pane"):
            yield Static("Result", classes="bold")
            yield CodeOutputView(id="code-view")

        with VerticalScroll(id="provenance-pane"):
            yield Static("Your files used for this answer", classes="bold")
            yield ProvenanceView(id="provenance-view")

        yield Footer()

    async def on_mount(self) -> None:
        log = self.query_one("#activity-log", RichLog)
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                library = (await client.get(f"{self.backend_url}/knowledge", headers=API_HEADERS)).json()
            tree = self.query_one("#files-tree", Tree)
            for source in library["sources"]:
                tree.root.add_leaf(f"{os.path.basename(source['path'])} ({source['files']} files)")
            if not library["sources"]:
                tree.root.add_leaf("None yet. Use: ai learn <folder>")
            log.write("Ready.")
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            log.write(f"[bold red]Codemaster is not answering. Run start.ps1 first.[/bold red] {escape(str(exc))}")
        self.query_one("#provenance-view", ProvenanceView).update_provenance(None)
        self.query_one("#code-view", CodeOutputView).update_code("", language="text")

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ask-btn":
            await self.handle_ask()
        elif event.button.id == "generate-btn":
            await self.handle_generate()
        elif event.button.id == "fix-btn":
            await self.handle_fix()

    async def handle_ask(self) -> None:
        question = self.query_one("#prompt-input", Input).value.strip()
        log = self.query_one("#activity-log", RichLog)
        if not question:
            log.write("[bold red]Type a question first.[/bold red]")
            return
        log.write("Thinking...")
        self.run_worker(self.send_request("/ask", {"question": question}, "answer"), exclusive=True)

    async def handle_generate(self) -> None:
        prompt_widget = self.query_one("#prompt-input", Input)
        lang_widget = self.query_one("#language-input", Input)
        log = self.query_one("#activity-log", RichLog)

        prompt = prompt_widget.value.strip()
        language = lang_widget.value.strip()
        if not prompt:
            log.write("[bold red]Provide a prompt before generating code.[/bold red]\n")
            return

        payload = {"prompt": prompt, **({"language": language} if language else {})}
        log.write("Writing code...")
        self.run_worker(self.send_request("/generate-code", payload, language or "python"), exclusive=True)

    async def handle_fix(self) -> None:
        code_widget = self.query_one("#code-input", TextArea)
        instructions_widget = self.query_one("#instructions-input", Input)
        log = self.query_one("#activity-log", RichLog)

        file_code = code_widget.value.strip()
        instructions = instructions_widget.value.strip()
        if not file_code:
            log.write("[bold red]Paste code to fix before submitting.[/bold red]\n")
            return

        payload = {"file_code": file_code, **({"instructions": instructions} if instructions else {})}
        log.write("Fixing code...")
        self.run_worker(self.send_request("/fix-code", payload, "python"), exclusive=True)

    async def send_request(self, path: str, payload: dict[str, Any], language: str) -> None:
        log = self.query_one("#activity-log", RichLog)
        code_view = self.query_one("#code-view", CodeOutputView)
        provenance_view = self.query_one("#provenance-view", ProvenanceView)

        try:
            async with httpx.AsyncClient(timeout=600.0) as client:
                response = await client.post(f"{self.backend_url}{path}", headers=API_HEADERS, json=payload)
                response.raise_for_status()
                result = response.json()

            code = result.get("code") or result.get("answer", "")
            provenance = result.get("provenance")
            log.write(escape(" | ".join(filter(None, [
                result.get("explanation"), result.get("check"), result.get("note"),
                f"{result.get('model_used')}, {result.get('elapsed_ms', 0) / 1000:.0f} s",
            ]))))
            code_view.update_code(code, language)
            provenance_view.update_provenance(provenance)
        except httpx.HTTPStatusError as exc:
            log.write(f"[bold red]HTTP error:[/bold red] {exc.response.status_code} {escape(exc.response.text)}")
            code_view.update_code("", language="text")
            provenance_view.update_provenance(None)
        except Exception as exc:
            log.write(f"[bold red]Request failed:[/bold red] {escape(str(exc))}")
            code_view.update_code("", language="text")
            provenance_view.update_provenance(None)


if __name__ == "__main__":
    app = TerminalDashboard()
    app.run()
