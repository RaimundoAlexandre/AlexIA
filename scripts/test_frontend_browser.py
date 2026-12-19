"""Browser layout regression: real HTML/CSS with simulated long settings.

Run in a development/CI environment with Playwright and Chromium installed.
No model, backend, database, or production dependency is required.
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
VIEWPORTS = ((1920, 1080), (1366, 768), (1280, 600), (1024, 400),
             (768, 600), (701, 600), (390, 844), (360, 480), (320, 360))


def run():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for width, height in VIEWPORTS:
                page = browser.new_page(viewport={"width": width, "height": height})
                try:
                    def serve(route):
                        url = route.request.url.split("?", 1)[0]
                        if url.endswith("/assets/style.css"):
                            route.fulfill(path=str(FRONTEND / "assets" / "style.css"),
                                          content_type="text/css; charset=utf-8")
                        elif url.endswith("/assets/alexia-logo.svg"):
                            route.fulfill(path=str(FRONTEND / "assets" / "alexia-logo.svg"),
                                          content_type="image/svg+xml")
                        elif url.endswith("/assets/python-console.js"):
                            route.fulfill(path=str(FRONTEND / "assets" / "python-console.js"),
                                          content_type="application/javascript; charset=utf-8")
                        elif url.endswith("/assets/app.js"):
                            # Use real frontend logic, but do not connect a live local session.
                            source = (FRONTEND / "assets" / "app.js").read_text(encoding="utf-8")
                            # Disable every session entry point, including pageshow.
                            anchor = "function connectApplicationSession() {"
                            assert source.count(anchor) == 1
                            source = source.replace(anchor, anchor + " return;", 1)
                            route.fulfill(body=source, content_type="application/javascript; charset=utf-8")
                        elif url == "http://alexia.test/":
                            route.fulfill(path=str(FRONTEND / "index.html"),
                                          content_type="text/html; charset=utf-8")
                        else:
                            route.abort()

                    page.route("**/*", serve)
                    page.goto("http://alexia.test/")
                    page.evaluate("""() => {
                        document.getElementById('session-overlay').classList.add('hidden');
                        selectedProvider = 'local';
                        updateProviderNotice({runtime_installed:true, model_installed:true, server_state:'unreachable'});
                        showWelcome(true);
                    }""")
                    assert page.locator("#provider-notice").is_hidden()
                    page.evaluate("updateProviderNotice({runtime_installed:false, model_installed:false})")
                    assert page.locator("#provider-notice").is_visible()
                    page.evaluate("updateProviderNotice({runtime_installed:true, model_installed:true, server_state:'ready'})")
                    assert page.locator("#provider-notice").is_hidden()
                    assert page.locator("#messages").is_hidden()
                    assert page.locator("#welcome").is_visible()
                    # The identity palette is applied by the cascade, not just declared.
                    for selector, prop, expected in (
                        ("body", "backgroundColor", "rgb(16, 23, 32)"),
                        (".sidebar", "backgroundColor", "rgb(25, 35, 47)"),
                        ("#composer", "backgroundColor", "rgb(25, 35, 47)"),
                        ("#new-chat", "backgroundColor", "rgb(40, 104, 189)"),
                        ("#send-button", "backgroundColor", "rgb(40, 104, 189)"),
                        ("#send-button", "color", "rgb(255, 255, 255)"),
                        ("#sinapse-title", "color", "rgb(167, 139, 250)"),
                        ("#learning-settings-title", "color", "rgb(167, 139, 250)"),
                        ("#source-icons-enabled", "accentColor", "rgb(40, 104, 189)"),
                    ):
                        assert page.locator(selector).evaluate(
                            "(el, prop) => getComputedStyle(el)[prop]", prop
                        ) == expected, (width, height, selector, prop)
                    assert page.locator('meta[name="theme-color"]').get_attribute("content") == "#101720"
                    welcome_box = page.locator("#welcome").bounding_box()
                    composer_box = page.locator("#composer").bounding_box()
                    assert composer_box["height"] <= 64, (width, height, composer_box)
                    assert 0 <= composer_box["y"] - (welcome_box["y"] + welcome_box["height"]) <= 24
                    for selector in (".system-telemetry .telemetry-item", ".top-actions .icon-button", "#composer", "#send-button"):
                        for element in page.locator(selector).all():
                            rect = element.bounding_box()
                            assert rect and rect["x"] >= -1 and rect["x"] + rect["width"] <= width + 1, (width, height, selector, rect)
                            assert rect["y"] >= -1 and rect["y"] + rect["height"] <= height + 1, (width, height, selector, rect)
                    assert page.locator(".system-telemetry .telemetry-item").count() == 4
                    if width <= 700:
                        page.locator("#mobile-menu").click()
                        page.locator("#close-sidebar").click()
                        assert page.locator("#mobile-menu").get_attribute("aria-expanded") == "false"
                    # Keep the text field focus visible on the rounded outer composer.
                    textarea = page.locator("#composer textarea")
                    textarea.click()
                    assert textarea.evaluate("el => document.activeElement === el")
                    assert textarea.evaluate("el => getComputedStyle(el).outlineStyle") == "none"
                    page.keyboard.press("Shift+Tab")
                    page.keyboard.press("Tab")
                    assert textarea.evaluate("el => document.activeElement === el && el.matches(':focus-visible')")
                    assert textarea.evaluate("el => getComputedStyle(el).outlineStyle") == "none"
                    assert page.locator("#composer").evaluate(
                        "el => getComputedStyle(el).outlineStyle === 'solid' && getComputedStyle(el).outlineWidth === '2px'"
                    )
                    page.evaluate("showWelcome(false)")
                    assert page.locator("#welcome").is_hidden()
                    assert page.locator("#messages").is_visible()
                    # Actual browser DOM and computed style for colored assistant text.
                    page.evaluate("""() => {
                        addMessage('assistant', '[color=red]Sol[/color] [color=blue]Céu[/color] ' +
                            '[color=green]Folha[/color] [color=yellow]Luz[/color]', 99001);
                        addMessage('user', '[color=red]literal[/color]', 99002);
                        addMessage('assistant', '[color=red]<img src=x onerror=alert(1)>[/color] ' +
                            '`[color=blue]código[/color]`', 99003);
                    }""")
                    color_body = page.locator("#message-99001 .message-body")
                    assert color_body.inner_text() == "Sol Céu Folha Luz"
                    for name, expected in (("red", "rgb(255, 119, 119)"),
                                           ("blue", "rgb(66, 165, 245)"),
                                           ("green", "rgb(102, 187, 106)"),
                                           ("yellow", "rgb(255, 238, 88)")):
                        assert color_body.locator(".message-color-" + name).evaluate(
                            "el => getComputedStyle(el).color"
                        ) == expected
                    assert page.locator("#message-99002 .message-body").inner_text() == "[color=red]literal[/color]"
                    assert page.locator("#message-99002 .message-content").evaluate(
                        "el => getComputedStyle(el).backgroundColor"
                    ) == "rgb(40, 104, 189)"
                    assert page.locator("#message-99001 .message-content").evaluate(
                        "el => getComputedStyle(el).backgroundColor"
                    ) == "rgba(0, 0, 0, 0)"
                    unsafe = page.locator("#message-99003 .message-body")
                    assert unsafe.locator("img").count() == 0
                    assert unsafe.locator("code").inner_text() == "[color=blue]código[/color]"
                    assert unsafe.locator(".message-color-blue").count() == 0
                    page.evaluate("() => [99001, 99002, 99003].forEach(id => document.getElementById('message-' + id).remove())")
                    # Reopen persisted-shaped assistant content through the real
                    # navigation function, while simulating only the API response.
                    page.evaluate("""async () => {
                        const oldApi = api;
                        const oldId = activeId;
                        const content = '| Perspectiva | Texto |\\n| --- | --- |\\n' +
                            '| Química | [color=red]Sinais biológicos[/color] |\\n' +
                            '| Social | [color=green]Vínculos[/color] |\\n' +
                            '| Religiosa | [color=blue]Crenças[/color] |';
                        try {
                            api = async path => path === '/conversations/99010'
                                ? {messages: [{role:'assistant',id:99011,content,
                                               generation_status:'completed'}]}
                                : [];
                            await openConversation(99010);
                            await openConversation(99010);
                        } finally {
                            api = oldApi;
                            activeId = oldId;
                        }
                    }""")
                    reopened = page.locator("#message-99011 .message-body")
                    assert reopened.locator("tbody tr").count() == 3
                    assert reopened.locator("td .message-color-red").inner_text() == "Sinais biológicos"
                    assert reopened.locator("td .message-color-green").evaluate(
                        "el => getComputedStyle(el).color"
                    ) == "rgb(102, 187, 106)"
                    assert reopened.locator("td .message-color-blue").evaluate(
                        "el => getComputedStyle(el).color"
                    ) == "rgb(66, 165, 245)"
                    assert "[color=" not in reopened.inner_text()
                    # Text selection (the source of native copy) retains visible letters.
                    assert reopened.locator("td .message-color-red").evaluate("""el => {
                        const range = document.createRange();
                        range.selectNodeContents(el);
                        const selection = window.getSelection();
                        selection.removeAllRanges();
                        selection.addRange(range);
                        const result = selection.toString();
                        selection.removeAllRanges();
                        return result;
                    }""") == "Sinais biológicos"
                    assert reopened.locator("table").evaluate(
                        "el => el.getBoundingClientRect().right <= window.innerWidth + 1"
                    )
                    page.evaluate("document.getElementById('message-99011').remove()")
                    # Text drawings use the same literal, monospaced code path.
                    art = "  ♥   ♥\n ♥♥♥ ♥♥♥\n  ♥♥♥♥♥\n    ♥"
                    page.evaluate("""art => {
                        addMessage('assistant', '```text\\n' + art + '\\n```', 99012);
                    }""", art)
                    code = page.locator("#message-99012 .message-body pre code")
                    assert code.text_content() == art
                    assert code.evaluate("el => getComputedStyle(el).whiteSpace") == "pre"
                    page.evaluate("document.getElementById('message-99012').remove()")
                    page.evaluate("""art => {
                        addMessage('assistant', '```text-art-coracao-7-outline-red-01\\n' + art + '\\n```', 99013);
                    }""", art)
                    code = page.locator("#message-99013 .message-body pre code")
                    assert code.text_content() == art
                    assert code.evaluate("el => getComputedStyle(el).whiteSpace") == "pre"
                    assert code.evaluate("el => getComputedStyle(el).color") == "rgb(255, 119, 119)"
                    page.evaluate("document.getElementById('message-99013').remove()")
                    # Render real research metadata without network, model or database.
                    page.evaluate("""() => {
                        const wrapper = document.createElement('div');
                        wrapper.id = 'research-test';
                        document.getElementById('messages').append(wrapper);
                        appendResearchMetadata(wrapper, {
                            status: 'ok', provider: 'tavily', sources: [
                                {url:'https://python.org/',title:'Python',citation_number:2,source_role:'official_entity_domain'},
                                {url:'https://docs.python.org/3/',title:'Documentação ' + 'x'.repeat(120),citation_number:7},
                                {url:'https://example.org/hidden',shown_to_model:false}
                            ]
                        });
                        appendResearchMetadata(wrapper, {
                            status:'ok', provider:'google', sources:[{url:'http://example.org/'}]
                        });
                    }""")
                    sources = page.locator("#research-test .message-research")
                    assert sources.count() == 1
                    cards = sources.locator(".message-research-card")
                    assert cards.count() == 2
                    assert sources.locator(".message-research-count").inner_text() == "2 referências"
                    assert cards.nth(0).get_attribute("href") == "https://python.org/"
                    assert cards.nth(0).get_attribute("rel") == "noopener noreferrer"
                    assert cards.nth(0).get_attribute("target") == "_blank"
                    assert cards.nth(0).locator(".message-research-title").inner_text() == "[2] Python"
                    assert cards.nth(1).locator(".message-research-title").inner_text().startswith("[7]")
                    assert sources.locator(".message-source-icon svg").count() == 2
                    assert sources.locator(".message-source-icon").first.evaluate(
                        "el => getComputedStyle(el).color"
                    ) == "rgb(57, 189, 248)"
                    assert cards.nth(0).locator(".message-research-domain").inner_text() == "python.org · Fonte oficial"
                    assert sources.locator("img").count() == 0
                    for card in cards.all():
                        assert card.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                    page.evaluate("""() => {
                        const wrapper = document.createElement('div');
                        wrapper.id = 'recorded-sources-test';
                        document.getElementById('messages').append(wrapper);
                        appendResearchMetadata(wrapper, {
                            status: 'recorded_sources', provider: 'Tavily Search',
                            sources: [{url:'https://example.org/historia?ano=1950',title:'História'}]
                        });
                    }""")
                    recorded = page.locator("#recorded-sources-test .message-research")
                    assert recorded.locator(".message-research-heading").inner_text() == "Fontes registradas · resposta anterior"
                    assert recorded.locator(".message-research-card").get_attribute("href") == "https://example.org/historia?ano=1950"
                    assert recorded.locator(".message-research-domain").inner_text() == "example.org"
                    assert recorded.locator(".message-research-card").get_attribute("title") == "https://example.org/historia?ano=1950"
                    page.evaluate("document.getElementById('recorded-sources-test').remove()")
                    page.evaluate("""() => {
                        const wrapper = document.createElement('div');
                        wrapper.id = 'place-sources-test';
                        document.getElementById('messages').append(wrapper);
                        appendResearchMetadata(wrapper, {
                            status:'ok', provider:'Tavily Search', place_groups:[{key:'a'}, {key:'b'}],
                            sources: ['a','a','b','b'].map((key,i)=>({
                                url:'https://example.org/'+key+'/'+i, title:'Fonte '+i,
                                citation_number:i+1, place_key:key,
                                place_label:key==='a'?'Aracati, CE':'Fortaleza, CE'
                            }))
                        });
                    }""")
                    grouped = page.locator("#place-sources-test .message-research")
                    assert grouped.locator(".message-research-heading").inner_text() == "Fontes por cidade"
                    assert grouped.locator(".message-research-group").all_inner_texts() == ["Aracati, CE", "Fortaleza, CE"]
                    assert grouped.locator(".message-research-card").count() == 4
                    for card in grouped.locator(".message-research-card").all():
                        assert card.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                    page.evaluate("document.getElementById('place-sources-test').remove()")
                    page.evaluate("""() => {
                        const wrapper = document.createElement('div');
                        wrapper.id = 'single-source-format-test';
                        document.getElementById('messages').append(wrapper);
                        renderMarkdown(wrapper, '**Fonte:** [Prefeitura de Fortaleza](https://www.fortaleza.ce.gov.br/a-cidade)');
                    }""")
                    standalone = page.locator("#single-source-format-test .message-research-card")
                    assert standalone.count() == 1
                    assert standalone.get_attribute("href") == "https://www.fortaleza.ce.gov.br/a-cidade"
                    assert page.locator("#single-source-format-test .message-research-heading").inner_text() == "Links sugeridos"
                    page.evaluate("document.getElementById('single-source-format-test').remove()")
                    # Qwen may emit a Markdown list rather than research metadata.
                    page.evaluate("""() => {
                        const wrapper = document.createElement('div');
                        wrapper.id = 'suggested-links-test';
                        wrapper.className = 'message-body';
                        document.getElementById('messages').append(wrapper);
                        renderMarkdown(wrapper, [
                            'Aqui estão dois links de referência:',
                            '',
                            '1. [Python.org – Oficial](https://www.python.org/)',
                            '2. [Real Python – Tutoriais e artigos](https://realpython.com/)',
                            '',
                            '1. Abra [Python](https://python.org/) e instale o programa.',
                            '2. Continue com o próximo passo.',
                            '',
                            'Veja [um link inline](https://python.org/).',
                            '',
                            '- [Mensagem antiga](http://alexia.test/#123)',
                            '',
                            '- [Link HTTP](http://example.org/)'
                        ].join('\\n'));
                    }""")
                    suggested = page.locator("#suggested-links-test .message-suggested-links")
                    assert suggested.count() == 1
                    assert suggested.locator(".message-research-card").count() == 2
                    assert suggested.locator(".message-source-icon svg").count() == 2
                    assert suggested.locator(".message-source-icon img").count() == 0
                    assert suggested.locator(".message-research-heading").inner_text() == "Links sugeridos"
                    assert suggested.locator(".message-research-count").inner_text() == "Verificação não confirmada"
                    assert suggested.locator(".message-research-domain").first.inner_text() == "www.python.org"
                    assert page.locator("#suggested-links-test > ol").count() == 1
                    assert page.locator("#suggested-links-test > ul").count() == 2
                    assert page.locator("#suggested-links-test > p a").count() == 1
                    for card in suggested.locator(".message-research-card").all():
                        assert card.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                    page.evaluate("document.getElementById('suggested-links-test').remove()")
                    page.evaluate("document.getElementById('research-test').remove()")
                    chat_box = page.locator("#composer").bounding_box()
                    assert chat_box["y"] + chat_box["height"] <= height + 1
                    assert height - (chat_box["y"] + chat_box["height"]) <= 45
                    page.evaluate("showWelcome(true)")
                    assert page.locator(".logo img, .welcome-mark img").count() == 2
                    page.wait_for_function("""() =>
                        [...document.querySelectorAll('.logo img, .welcome-mark img')]
                            .every(img => img.complete && img.naturalWidth > 0)
                    """)
                    assert page.locator('link[rel="icon"]').get_attribute("href") == "/assets/alexia-logo.svg"
                    page.evaluate("""() => {
                        const {indicator} = createActivityIndicator();
                        document.body.append(indicator);
                    }""")
                    assert page.locator(".activity-spinner").evaluate(
                        "el => getComputedStyle(el).animationName") == "none"
                    page.locator(".activity-indicator").evaluate(
                        "el => el.classList.add('is-visible')")
                    assert page.locator(".activity-spinner").evaluate(
                        "el => getComputedStyle(el).animationName") == "alexia-brand-breathe"
                    # Memory is violet, every other known activity is cyan.
                    for state, expected in (
                        ("memory_lookup", "rgb(167, 139, 250)"),
                        ("knowledge_lookup", "rgb(167, 139, 250)"),
                        ("web_search", "rgb(57, 189, 248)"),
                        ("source_compare", "rgb(57, 189, 248)"),
                        ("verification", "rgb(57, 189, 248)"),
                        ("analysis", "rgb(57, 189, 248)"),
                        ("finalizing", "rgb(57, 189, 248)"),
                        ("unknown", "rgb(57, 189, 248)"),
                    ):
                        label = page.locator(".activity-label")
                        label.evaluate("(el, state) => updateActivityLabel(el, {state})", state)
                        assert label.evaluate("el => getComputedStyle(el).color") == expected
                        assert label.inner_text().strip()
                    page.emulate_media(reduced_motion="reduce")
                    assert page.locator(".activity-spinner").evaluate(
                        "el => getComputedStyle(el).animationName") == "none"
                    page.locator(".activity-indicator").evaluate("el => el.remove()")
                    page.evaluate("""() => {
                        document.getElementById('session-overlay').classList.add('hidden');
                        document.getElementById('settings-panel').classList.remove('hidden');
                        document.querySelectorAll('#settings-content details').forEach(d => d.open = true);
                        const list = document.getElementById('learning-lessons');
                        for (let i = 0; i < 20; i++) {
                            const item = document.createElement('li');
                            item.textContent = 'Orientação aprendida ' + i + ' — conteúdo adicional';
                            list.append(item);
                        }
                    }""")
                    state = page.evaluate("""() => {
                        const body = document.getElementById('settings-content');
                        const rect = id => {
                            const r = document.getElementById(id).getBoundingClientRect();
                            return {top:r.top, bottom:r.bottom, left:r.left, right:r.right};
                        };
                        const before = rect('save-settings');
                        const closeBefore = rect('close-settings');
                        body.scrollTop = body.scrollHeight;
                        return {before, closeBefore, after:rect('save-settings'),
                            closeAfter:rect('close-settings'), body:rect('settings-content'),
                            last:body.lastElementChild.getBoundingClientRect().bottom,
                            scrollTop:body.scrollTop, scrollHeight:body.scrollHeight,
                            clientHeight:body.clientHeight, scrollWidth:body.scrollWidth,
                            clientWidth:body.clientWidth};
                    }""")
                    label = f"{width}x{height}"
                    for key in ("before", "after", "closeBefore", "closeAfter"):
                        rect = state[key]
                        assert rect["top"] >= 0 and rect["bottom"] <= height, (label, key, state)
                        assert rect["left"] >= 0 and rect["right"] <= width, (label, key, state)
                    assert state["before"] == state["after"], (label, "save moved", state)
                    assert state["closeBefore"] == state["closeAfter"], (label, "close moved", state)
                    assert state["clientHeight"] > 0, (label, state)
                    assert state["scrollHeight"] > state["clientHeight"], (label, state)
                    assert state["scrollTop"] > 0, (label, state)
                    assert state["last"] <= state["body"]["bottom"] + 2, (label, state)
                    assert state["scrollWidth"] <= state["clientWidth"] + 1, (label, state)
                    page.locator("#save-settings").click(trial=True, timeout=3000)
                    page.locator("#close-settings").click(trial=True, timeout=3000)
                    if width in (1366, 390):
                        page.evaluate("""async () => {
                            window.testSettings = {provider: "local", mode: "local",
                                feedback_learning_enabled: "false"};
                            window.api = async (path, options = {}) => {
                                if (path === "/feedback/learning") return {
                                    enabled: window.testSettings.feedback_learning_enabled === "true"};
                                if (path !== "/config") return {};
                                if (options.method === "PUT") {
                                    window.testSettings = Object.fromEntries(
                                        Object.entries(JSON.parse(options.body)).map(
                                            ([key, value]) => [key, String(value)]));
                                }
                                return window.testSettings;
                            };
                            await loadSettings();
                        }""")
                        toggle = page.locator("#sinapse-enabled")
                        assert not toggle.is_checked()
                        assert page.locator("#provider-pill").inner_text() == "MODELO LOCAL"
                        toggle.check()
                        page.locator("#save-settings").click()
                        page.wait_for_function("window.testSettings.sinapse_enabled === 'true'")
                        toggle.uncheck()
                        page.evaluate("loadSettings()")
                        assert toggle.is_checked()
                        assert page.locator("#provider-pill").inner_text() == "SINAPSE · LOCAL"
                        assert "SINAPSE ativado" in page.locator("#settings-feedback").inner_text()
                        assert not page.locator("#learning-enabled").is_checked()
                        feedback = page.evaluate("""async () => {
                            const wrapper = document.createElement('div');
                            const saved = [];
                            const previousApi = window.api;
                            window.api = async (path, request) => {
                                saved.push(JSON.parse(request.body));
                                return {learning: {lesson_count: 0}};
                            };
                            try {
                                attachMessageFeedback(wrapper, 42, -1);
                                const select = wrapper.querySelector("select");
                                const labels = [...select.options].map(option => option.textContent);
                                select.value = "repetitive";
                                wrapper.querySelector(".message-feedback-submit").click();
                                await Promise.resolve();
                                await Promise.resolve();
                                const restored = document.createElement("div");
                                attachMessageFeedback(restored, 42, -1, "", saved[0].category);
                                return {labels, saved, restored: restored.querySelector("select").value};
                            } finally {
                                window.api = previousApi;
                            }
                        }""")
                        assert "Resposta repetitiva" in feedback["labels"]
                        assert "Resposta longa demais" in feedback["labels"]
                        assert feedback["saved"] == [{"rating": -1, "comment": "", "category": "repetitive"}]
                        assert feedback["restored"] == "repetitive"
                        print("PASS feedback categories", label)
                    if width == 1366:
                        times = page.evaluate("""async () => {
                            // The WebSocket is disabled for this fixture. Simulate an
                            // active tab so HTTP recovery can consult persisted history.
                            sessionIsActive = true;
                            const results = {};
                            let serverMs = 0, failed = false, calls = 0;
                            window.api = async (path, options = {}) => {
                                if (path.endsWith('/activity')) return {state: 'analysis'};
                                if (path === '/conversations') return [];
                                if (path === '/conversations/8') return {messages: failed ? [
                                    {role: 'user', content: 'Teste', id: 21, generation_status: 'failed'}
                                ] : [
                                    {role: 'assistant', content: 'Resposta', id: 22}
                                ]};
                                if (options.method === 'POST') {
                                    calls++;
                                    if (failed) throw new Error('falha de teste');
                                    if (serverMs) await new Promise(r => setTimeout(r, serverMs));
                                    return {assistant_message: 'Resposta', user_message_id: 21,
                                            assistant_message_id: 22};
                                }
                                throw new Error(path);
                            };
                            activeId = 8;
                            for (const key of ['fast', 'slow', 'retry', 'error']) {
                                $('messages').replaceChildren();
                                serverMs = key === 'slow' ? 1100 : 0;
                                failed = key === 'error';
                                $('message-input').value = 'Teste';
                                const start = performance.now();
                                const job = key === 'retry' ? retryMessage(21) : sendMessage();
                                if (key === 'slow') {
                                    await new Promise(r => setTimeout(r, 500));
                                    const status = document.querySelector('.pending .activity-indicator.is-visible .activity-label');
                                    if (status?.textContent !== 'Pensando...') {
                                        throw new Error('O indicador de análise não exibiu Pensando...');
                                    }
                                }
                                if (key === 'fast' || key === 'retry') {
                                    await new Promise(r => setTimeout(r, 500));
                                    if (!busy || $('message-22') ||
                                        !document.querySelector('.pending .activity-indicator.is-visible')) {
                                        throw new Error('Resposta exibida antes da pausa mínima');
                                    }
                                }
                                await job;
                                results[key] = performance.now() - start;
                                if (busy || document.querySelector('.pending') ||
                                    (!failed && !$('message-22'))) throw new Error(key);
                            }
                            results.calls = calls;
                            return results;
                        }""")
                        assert times["fast"] >= 999 and times["retry"] >= 999, times
                        assert 1099 <= times["slow"] < 1950 and times["error"] < 950, times
                        assert times["calls"] == 4, times
                        print("PASS reply timing (ms)", times)
                        recovery = page.evaluate("""async () => {
                            let posts = 0, reads = 0;
                            window.api = async (path, options = {}) => {
                                if (path.endsWith('/activity')) return {state: 'analysis'};
                                if (path === '/conversations') return [];
                                if (path === '/conversations/8') {
                                    reads++;
                                    return {messages: [
                                        {role: 'user', content: 'Teste de recuperação', id: 31,
                                         generation_status: reads === 1 ? 'pending' : 'completed'},
                                        ...(reads === 1 ? [] : [{role: 'assistant', content: 'Resposta recuperada',
                                                                 id: 32, generation_status: 'completed'}])
                                    ]};
                                }
                                if (options.method === 'POST') {
                                    posts++;
                                    throw new Error('Resposta HTTP perdida');
                                }
                                throw new Error(path);
                            };
                            activeId = 8;
                            $('messages').replaceChildren();
                            $('message-input').value = 'Teste de recuperação';
                            await sendMessage();
                            return {posts, reads, busy, draft: $('message-input').value,
                                    userCount: document.querySelectorAll('#message-31').length,
                                    answerCount: document.querySelectorAll('#message-32').length};
                        }""")
                        assert recovery == {"posts": 1, "reads": 3, "busy": False, "draft": "",
                                            "userCount": 1, "answerCount": 1}, recovery
                        print("PASS recovery after lost HTTP reply", recovery)
                    print(f"PASS settings layout {label}: actions visible, content scrolls")
                finally:
                    page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    run()
