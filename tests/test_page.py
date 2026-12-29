"""Uses the page in a real browser, against the real app. Build it first: see README.md."""

import re
import threading
import time

import pytest
import uvicorn
from ingest_helpers import REGISTRY
from playwright.sync_api import Error, expect, sync_playwright

from mf_faq import api
from mf_faq.api import STATIC, app

DISCLAIMER = "Facts-only. No investment advice."
EXAMPLES = {
    "What is the expense ratio and exit load of HDFC Mid Cap Fund?": (
        ["0.73%", "within 1 year"],
        "hdfc-mid-cap",
    ),
    "What is the minimum SIP and benchmark for HDFC Small Cap Fund?": (
        ["₹100", "BSE 250 SmallCap"],
        "hdfc-small-cap",
    ),
    "What is the riskometer level of HDFC Multi Cap Fund?": (["Very High"], "hdfc-multi-cap"),
}
PAGES = {source.scheme_id: source.url for source in REGISTRY.sources if source.scheme_id}


@pytest.fixture(scope="module", autouse=True)
def built_page():
    assert (STATIC / "index.html").is_file(), "run: cd frontend && npm ci && npm run build"


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        for channel in ("chrome", None):  # Installed Chrome, or Playwright's own copy
            try:
                browser = playwright.chromium.launch(channel=channel)
                break
            except Error:
                continue
        else:
            pytest.skip("no browser; run: uv run playwright install chromium")
        yield browser
        browser.close()


@pytest.fixture
def address(index, monkeypatch):
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started and thread.is_alive():
        time.sleep(0.01)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join()


@pytest.fixture
def page(browser, address):
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(5000)
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on(
        "request",
        lambda request: request.url.startswith((address, "data:")) or problems.append(request.url),
    )
    page.goto(address)
    yield page
    context.close()
    assert problems == []


def answer(page):
    """The latest question and its reply."""
    return page.locator("[data-exchange]").last


def text(page):
    return answer(page).locator("[data-part=text]")


def open_navs(page):
    page.get_by_text("See the latest NAVs of all 10 funds").click()


def navs(page):
    return page.get_by_role("list", name="NAV").get_by_role("button")


def examples(page):
    return page.get_by_role("list", name="Example questions").get_by_role("button")


def ask(page, question):
    page.get_by_label("Your question").fill(question)
    page.get_by_label("Your question").press("Enter")


def fake_reply(page, **options):
    page.route("**/api/ask", lambda route: route.fulfill(**options))


def test_required_elements(page):
    expect(page.get_by_text(DISCLAIMER, exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="Welcome")).to_be_visible()
    expect(navs(page)).to_have_count(0)  # Until they are opened
    open_navs(page)
    for scheme in REGISTRY.schemes:
        name = scheme.name.removeprefix("HDFC ").removesuffix(" Fund")
        expect(navs(page).filter(has_text=re.compile(rf"^{re.escape(name)}₹"))).to_be_visible()
    expect(page.get_by_text("This page needs JavaScript")).to_have_count(0)
    expect(page.get_by_text("Do not enter PAN, Aadhaar")).to_be_visible()
    expect(page.get_by_text("may be sent to Groq")).to_be_visible()
    assert page.locator("[data-part=example]").all_text_contents() == list(EXAMPLES)


def test_navs_are_the_stored_ones(page):
    open_navs(page)
    expect(page.get_by_text("NAV (24 Dec 2026):")).to_be_visible()
    assert navs(page).all_text_contents() == [
        "Mid Cap₹230.813",
        "Small Cap₹155.076",
        "Large Cap₹1,272.418",
        "Silver ETF FoF₹24.3847",
        "Multi Cap₹20.086",
        "Flexi Cap₹2,425.275",
        "Large & Mid Cap₹373.464",
        "Focused₹288.529",
        "Value₹921.264",
        "Balanced Advantage₹583.142",
    ]

    navs(page).nth(1).click()
    expect(text(page)).to_contain_text("₹155.076 per unit, as of 24 December 2026")
    navs(page).nth(2).click()
    expect(page.locator("[data-exchange]")).to_have_count(2)
    expect(text(page)).to_contain_text("₹1,272.418")


def test_welcome_makes_way_for_the_conversation(page):
    welcome = page.get_by_role("heading", name="Welcome")
    ask(page, "exit load of HDFC Mid Cap")
    expect(answer(page)).to_contain_text("within 1 year")
    expect(welcome).to_have_count(0)
    expect(examples(page)).to_have_count(0)
    expect(page.get_by_label("Your question")).to_be_focused()

    page.get_by_role("button", name="Clear conversation").click()

    expect(welcome).to_be_visible()
    expect(examples(page)).to_have_count(3)


def test_questions_work_when_the_scheme_list_does_not_load(page):
    page.route("**/api/schemes", lambda route: route.fulfill(status=500))
    page.reload()

    expect(page.get_by_text("See the latest NAVs")).to_have_count(0)
    ask(page, "exit load of HDFC Mid Cap")
    expect(answer(page)).to_contain_text("within 1 year")


def test_clearing_the_conversation(page):
    ask(page, "exit load of HDFC Mid Cap")
    expect(answer(page)).to_contain_text("within 1 year")

    page.get_by_role("button", name="Clear conversation").click()

    expect(page.locator("[data-exchange]")).to_have_count(0)
    expect(page.get_by_label("Your question")).to_be_focused()


def test_clearing_while_waiting_drops_the_reply(page):
    waiting = []
    page.route("**/api/ask", waiting.append)
    ask(page, "exit load of HDFC Mid Cap")
    expect(answer(page)).to_contain_text("Checking the facts…")

    page.get_by_role("button", name="Clear conversation").click()

    expect(page.locator("[data-exchange]")).to_have_count(0)
    page.unroute("**/api/ask")
    ask(page, "exit load of HDFC Silver ETF FoF")
    expect(answer(page)).to_contain_text("within 15 days")
    expect(page.locator("[data-exchange]")).to_have_count(1)


@pytest.mark.parametrize("question", EXAMPLES)
def test_examples_work_from_start_to_finish(page, question):
    values, scheme = EXAMPLES[question]

    page.get_by_role("button", name=question).click()

    for value in values:
        expect(answer(page)).to_contain_text(value)
    expect(answer(page)).to_contain_text(question)
    expect(answer(page)).to_contain_text(re.compile(r"Last updated from sources: \d+ \w+ \d{4}"))
    link = answer(page).get_by_role("link")
    expect(link).to_have_count(1)
    expect(link).to_have_attribute("href", PAGES[scheme])
    expect(link).to_have_attribute("rel", "noopener noreferrer")


def test_answer_is_on_screen_on_a_phone(page):
    page.set_viewport_size({"width": 360, "height": 640})

    examples(page).last.click()

    expect(answer(page).get_by_role("link")).to_be_in_viewport(ratio=1)
    expect(text(page)).to_be_in_viewport(ratio=1)


def test_whole_journey_by_keyboard(page):
    for _ in range(20):
        page.keyboard.press("Tab")
        if page.get_by_label("Your question").evaluate("e => e === document.activeElement"):
            break
    expect(page.get_by_label("Your question")).to_be_focused()
    page.keyboard.type("exit load of hdfc small cap")
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Ask")).to_be_focused()
    page.keyboard.press("Enter")

    expect(answer(page)).to_contain_text("1% if redeemed within 1 year")
    expect(page.get_by_role("button", name="Ask")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Shift+Tab")
    expect(answer(page).get_by_role("link")).to_be_focused()


def test_refusal_links_to_the_education_page(page):
    ask(page, "Should I invest in HDFC Mid Cap?")

    expect(answer(page)).to_contain_text("I can't advise")
    expect(answer(page).get_by_role("link")).to_have_attribute(
        "href", "https://investor.sebi.gov.in/understanding_mf.html"
    )


def test_clarification_keeps_the_question_for_editing(page):
    ask(page, "What is the exit load?")

    expect(answer(page)).to_contain_text("Which scheme do you mean")
    expect(answer(page).get_by_role("link")).to_have_count(0)
    expect(page.get_by_label("Your question")).to_have_value("What is the exit load?")


def test_personal_details_are_cleared_from_the_screen(page):
    ask(page, "exit load of HDFC Mid Cap, my PAN is ABCDE1234F")

    expect(answer(page)).to_contain_text("personal details")
    expect(page.get_by_label("Your question")).to_have_value("")
    assert "ABCDE1234F" not in page.content()
    assert "ABCDE1234F" not in page.url
    assert (
        page.evaluate("localStorage.length + sessionStorage.length + document.cookie.length") == 0
    )


MARKUP = "<script>window.hit=1</script><img src=x onerror='window.hit=1'>"


def test_markup_in_a_question_is_shown_as_text(page):
    question = f"{MARKUP} exit load of HDFC Mid Cap"

    ask(page, question)

    expect(answer(page)).to_contain_text(question)
    expect(answer(page).locator("img, script")).to_have_count(0)
    assert page.evaluate("window.hit") is None


@pytest.mark.parametrize("url", ["javascript:window.hit=1", "http://example.com", "not a link"])
def test_unsafe_reply_is_harmless(page, url):
    fake_reply(page, json={"type": "answer", "text": MARKUP, "source_url": url, "footer": MARKUP})

    ask(page, "x")

    expect(text(page)).to_have_text(MARKUP)
    expect(answer(page).locator("a, img, script")).to_have_count(0)
    assert page.evaluate("window.hit") is None


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"status": 429, "json": {"text": "Too many questions."}}, "Too many questions."),
        ({"status": 502, "body": "<h1>Bad gateway</h1>"}, "Something went wrong"),
        ({"status": 200, "json": None}, "Something went wrong"),
        (None, "can't be reached"),
    ],
)
def test_errors_are_explained_and_the_question_is_kept(page, options, message):
    if options:
        fake_reply(page, **options)
    else:
        page.route("**/api/ask", lambda route: route.abort())

    ask(page, "exit load of HDFC Mid Cap")

    expect(answer(page)).to_contain_text(message)
    expect(page.get_by_label("Your question")).to_have_value("exit load of HDFC Mid Cap")
    page.unroute("**/api/ask")
    page.get_by_role("button", name="Ask").click()
    expect(answer(page)).to_contain_text("within 1 year")


def test_waiting_is_shown_and_a_second_question_is_not_sent(page):
    waiting = []
    page.route("**/api/ask", waiting.append)

    ask(page, "exit load of HDFC Mid Cap")

    expect(answer(page)).to_contain_text("Checking the facts…")
    button = page.get_by_role("button", name="Checking…")
    expect(button).to_have_attribute("aria-disabled", "true")
    button.click(force=True)
    open_navs(page)
    navs(page).first.click(force=True)
    assert len(waiting) == 1
    waiting[0].continue_()
    expect(answer(page)).to_contain_text("within 1 year")
    expect(page.get_by_role("button", name="Ask")).to_have_attribute("aria-disabled", "false")


def test_empty_question_and_length_limit(page):
    page.get_by_role("button", name="Ask").click()
    expect(answer(page)).to_contain_text("type a question")
    expect(page.get_by_label("Your question")).to_be_focused()

    page.get_by_label("Your question").press_sequentially("x")
    expect(page.locator("[data-part=count]")).to_have_count(0)
    page.get_by_label("Your question").fill("x" * 450)
    expect(page.locator("[data-part=count]")).to_have_text("50 characters left")


def test_answers_are_announced(page):
    expect(page.get_by_role("log")).to_have_attribute("aria-live", "polite")


@pytest.mark.parametrize("width", [320, 360, 768, 1280])
def test_every_screen_size(page, width):
    page.set_viewport_size({"width": width, "height": 640})
    fake_reply(
        page,
        json={
            "type": "answer",
            "text": "A long answer. " * 40,
            "source_url": PAGES["hdfc-mid-cap"],
            "footer": "Last updated from sources: 27 December 2026",
        },
    )

    ask(page, "x" * 200)
    answer(page).get_by_role("link").scroll_into_view_if_needed()

    expect(answer(page).get_by_role("link")).to_be_in_viewport()
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    expect(page.get_by_text(DISCLAIMER, exact=True)).to_be_in_viewport(ratio=1)
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_glow_is_only_behind_the_welcome_screen(page):
    glow = page.locator("[data-part=glow]")
    expect(glow).to_be_visible()

    ask(page, "Exit load of HDFC Mid Cap")
    expect(glow).to_have_count(0)
    page.get_by_role("button", name="Clear conversation").click()
    expect(glow).to_be_visible()


@pytest.mark.parametrize(("motion", "moving"), [("no-preference", True), ("reduce", False)])
def test_nothing_moves_for_people_who_ask_for_that(browser, address, motion, moving):
    context = browser.new_context(reduced_motion=motion)
    page = context.new_page()
    page.goto(address)
    expect(examples(page).first).to_be_visible()
    name = (
        page.get_by_role("list", name="Example questions")
        .locator("li")
        .first.evaluate("element => getComputedStyle(element).animationName")
    )
    assert (name != "none") == moving

    glow = page.locator("[data-part=glow]")
    page.wait_for_timeout(700)  # Until the rest of the page has settled
    before = glow.screenshot()
    page.wait_for_timeout(700)
    assert (glow.screenshot() != before) == moving
    context.close()


def test_without_javascript(browser, address):
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(address)

    expect(page.get_by_text(DISCLAIMER, exact=True)).to_be_visible()
    expect(page.get_by_text("This page needs JavaScript")).to_be_visible()
    context.close()


def test_page_that_was_not_built_says_so(client, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "STATIC", tmp_path)

    response = client.get("/")

    assert response.status_code == 503
    assert "npm run build" in response.text


def test_page_may_only_use_its_own_files(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "unsafe" not in response.headers["content-security-policy"]
