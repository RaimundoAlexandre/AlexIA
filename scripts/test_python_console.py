"""Teste opcional de ponta a ponta. Usa banco temporário e o navegador de teste."""
from pathlib import Path
import os
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.core import database
from backend.main import app
from backend.tools import browser_python

EXAMPLE = """def sum(a, b):
    return (a + b)

a = int(input('Enter 1st number: '))
b = int(input('Enter 2nd number: '))

print(f'Sum of {a} and {b} is {sum(a, b)}')"""
ORIGIN = "http://127.0.0.1:8765"


def check(browser):
    page = browser.new_page(viewport={"width": 1024, "height": 800})
    page.set_default_timeout(18000)
    errors, requests = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda r: requests.append(r.url))
    page.on("console", lambda msg: print(msg.text[:300]) if msg.type == "error" else None)
    page.goto(ORIGIN)
    page.wait_for_function("() => sessionIsActive && selectedProvider === 'local'")
    page.locator("#message-input").fill(EXAMPLE)
    page.locator("#send-button").click()
    block = page.locator(".py-block").last
    run = block.locator(".py-run")
    output = block.locator(".py-output")
    entry = block.locator(".py-input")
    expect(run).to_be_visible(timeout=10000)
    page.wait_for_function("() => !busy")
    assert not any("/python-runtime/" in url for url in requests)
    expect(page.locator(".py-block")).to_have_count(1)
    assert block.locator("code").text_content() == EXAMPLE
    assert "unexpected indent" not in page.locator(".message.assistant").inner_text()
    expect(block.locator(".py-terminal")).to_be_hidden()
    # A missing runtime must not mark the program as executed. Retry in the same tab.
    print("Simulando cópia incompleta (HTTP 503 esperado).")
    with patch.object(browser_python, "available", return_value=False):
        run.click()
        expect(output).to_contain_text("Aplicativo/Pacotes")
        expect(run).to_have_text("Executar")
    print("Testando os arquivos reais sem preparação prévia.")
    for a, b in [(5, 3), (10, 20), (-7, 3), (0, 0)]:
        start = time.monotonic()
        run.click()
        expect(entry).to_be_visible(timeout=16000)
        print("Até a primeira entrada:", round(time.monotonic() - start, 3), "s")
        assert output.text_content() == "Enter 1st number: "
        block.get_by_text("Código", exact=True).click()
        expect(entry).to_be_hidden()
        block.get_by_text("Console", exact=True).click()
        entry.fill(str(a))
        entry.press("Enter")
        expect(output).to_contain_text("Enter 2nd number:")
        entry.fill(str(b))
        entry.press("Enter")
        expect(run).to_have_text("Reexecutar")
        result = output.text_content()
        print(repr(result))
        assert result == f"Enter 1st number: {a}\nEnter 2nd number: {b}\nSum of {a} and {b} is {a+b}\n"

    page.evaluate("text => addMessage('assistant', text)",
                  "1. Soma\n\n   ```python\n   def f(n):\n       return n + 1\n   print(f(4))\n   ```")
    assert block.locator("code").text_content() == "def f(n):\n    return n + 1\nprint(f(4))"
    run.click()
    expect(run).to_have_text("Reexecutar", timeout=22000)
    assert output.text_content() == "5\n"

    def snippet(source):
        page.evaluate("text => addMessage('assistant', text)", "```python\n" + source + "\n```")
        run.click()
        expect(run).to_have_text("Reexecutar", timeout=22000)
        return output.text_content()

    assert snippet('print("Olá, mundo!")') == "Olá, mundo!\n"
    assert "ZeroDivisionError" in snippet("1/0")
    assert "SyntaxError" in snippet("if True\n    pass")
    assert "limitada" in snippet("print('x' * 100000)")
    assert snippet("print('<b>texto</b>')") == "<b>texto</b>\n"
    assert not output.locator("b").count()
    assert snippet("import js\nprint(hasattr(js,'fetch'))") == "False\n"
    assert "Tempo de execução excedido" in snippet("while True: pass")
    assert snippet("print(6*7)") == "42\n"
    assert snippet("print('Depois da interrupção')") == "Depois da interrupção\n"
    page.set_viewport_size({"width": 360, "height": 740})
    assert block.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.locator(".py-run").first.click()
    expect(page.locator(".py-input").first).to_be_visible(timeout=16000)
    page.locator(".py-run").first.click()
    assert not page.evaluate("pythonConsole.running")
    assert not any("/tools/python/run" in url or not url.startswith(ORIGIN + "/") for url in requests)
    assert not errors, errors
    with database.connect() as db:
        rows = db.execute("SELECT content FROM messages ORDER BY id").fetchall()
        assert len(rows) == 2 and all("Sum of 10 and 20 is 30" not in row[0] for row in rows)
    print("Console OK. Sem execução automática, gravação da saída ou pedidos externos.")


def main():
    with (tempfile.TemporaryDirectory() as tmp, socket.socket() as listener,
          patch.object(database, "DB_PATH", Path(tmp) / "test.sqlite3"),
          patch("backend.api.routes.generate_local_reply", side_effect=AssertionError("Qwen")),
          patch("backend.api.routes.execute_research", side_effect=AssertionError("Rede")),
          patch("backend.api.routes.get_local_status", return_value={})):
        listener.bind(("127.0.0.1", 8765))
        database.initialize_database()
        with database.connect() as db:
            db.execute("UPDATE settings SET value='local' WHERE key IN ('provider', 'mode')")
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=os.environ.get("ALEXIA_TEST_CHROMIUM"))
                try:
                    check(browser)
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=8)


if __name__ == "__main__":
    main()
