import asyncio

import httpx

from backend import tui_app


def test_screen_opens_and_shows_an_answer(monkeypatch):
    def reply(request):
        if request.url.path == "/knowledge":
            return httpx.Response(200, json={"sources": [{"path": "C:/work/shop", "files": 3}]})
        return httpx.Response(200, json={
            "answer": "At 2:40 am [1]",
            "model_used": "m",
            "elapsed_ms": 1000,
            "provenance": {"cited_indices": [1], "sources": {"1": {"file": "shop/notes.md", "snippet": "[b]x"}}},
        })

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        tui_app.httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(reply), **kwargs)
    )

    async def run():
        app = tui_app.TerminalDashboard()
        async with app.run_test(size=(140, 44)) as pilot:
            await pilot.pause()
            app.query_one("#prompt-input").value = "When do backups happen?"
            await pilot.click("#ask-btn")
            await app.workers.wait_for_complete()
            await pilot.pause()
            return app.export_screenshot()

    picture = asyncio.run(run()).replace("&#160;", " ")
    for text in ("shop (3 files)", "2:40 am", "notes.md"):
        assert text in picture
