"""Kiểm thử Studio với Chrome và Playwright tùy chọn, chỉ dùng dự án tạm."""
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from dub import web
from dub.utils import read_json, write_json

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def studio_browser(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\n", encoding="utf8")
    for vid in ("A", "B"):
        work = tmp_path / "work" / f"video{vid}"
        write_json(work / "sentences.json", [dict(id=1, start=0, end=2, text="First.")])
        write_json(work / "translated.json", [dict(id=1, start=0, end=2, en="First.", vi=f"Câu {vid}.")])

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        response = client.request(req.method, url.path, params=url.query, content=req.post_data,
                                  headers={"Content-Type": "application/json"})
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type"))

    def open_page(width):
        page = browser.new_page(viewport={"width": width, "height": 850})
        page.route("**/*", serve)
        page.goto("http://studio.test/")
        page.wait_for_function("state.proj !== null", timeout=5000)
        page.evaluate("async () => { await chooseProject('videoA'); openEditor(); }")
        return page

    with TestClient(web.create_app(cfg, root=tmp_path)) as client, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            yield open_page
        finally:
            browser.close()


@pytest.mark.parametrize("selector", ["textarea.vi-edit", "#src-1", "#replyBox", "#phonemesBox", "#reviewReply",
                                      "#qcFixReplyBox", "#sessionBox"])
def test_switch_checks_drafts_typed_while_loading(studio_browser, selector):
    page = studio_browser(1366)
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    # Cùng một lượt JavaScript để bảo đảm gõ sau khi gửi yêu cầu và trước khi nhận kết quả.
    page.evaluate("""async selector => {
        const loading = chooseProject('videoB');
        const field = document.querySelector(selector);
        field.value = 'Nội dung vừa gõ';
        field.dispatchEvent(new Event('input', {bubbles:true}));
        await loading;
    }""", selector)
    assert len(dialogs) == 1
    assert page.evaluate("state.curId") == "videoA"
    assert page.locator(selector).input_value() == "Nội dung vừa gõ"
    assert page.evaluate("hasUnsavedDrafts()")


def test_switch_after_confirmation_and_two_window_conflict(studio_browser, tmp_path):
    first, second = studio_browser(1366), studio_browser(390)
    first.locator("textarea.vi-edit").fill("Đã lưu ở cửa sổ đầu.")
    second.locator("textarea.vi-edit").fill("Bản nháp cửa sổ sau.")
    first.evaluate("saveSentences(false)")
    saved = tmp_path / "work/videoA/translated.json"
    assert read_json(saved)[0]["vi"] == "Đã lưu ở cửa sổ đầu.", first.locator("#toast").inner_text()
    second.evaluate("saveSentences(false)")
    assert second.locator("#lineConflicts").is_visible(), second.locator("#toast").inner_text()
    second.evaluate("switchTab('manual'); switchTab('sentences')")
    assert second.locator("textarea.vi-edit").input_value() == "Bản nháp cửa sổ sau."
    dialogs = []
    second.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
    second.evaluate("chooseProject('videoB')")
    assert len(dialogs) == 1
    assert second.locator("textarea.vi-edit").input_value() == "Câu B."
    assert not second.evaluate("hasUnsavedDrafts()")
    assert read_json(saved)[0]["vi"] == "Đã lưu ở cửa sổ đầu."


def test_obsolete_switch_does_not_prompt_or_clear_existing_edits(studio_browser):
    page = studio_browser(390)
    page.locator("textarea.vi-edit").fill("Nháp trước khi chọn video.")
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
    page.evaluate("Promise.all([chooseProject('videoB'), chooseProject('videoA')])")
    assert not dialogs
    assert page.evaluate("state.curId") == "videoA"
    assert page.locator("textarea.vi-edit").input_value() == "Nháp trước khi chọn video."


def test_failed_fallback_keeps_editor_open_while_typing(studio_browser):
    page = studio_browser(1366)
    message = page.evaluate("""async () => {
        state.projects = [{id:'missing'}];
        const loading = openFirstAvailable();
        const field = document.querySelector('textarea.vi-edit');
        field.value = 'Chưa lưu';
        field.dispatchEvent(new Event('input'));
        return loading.catch(e => e.message);
    }""")
    assert "bản nháp" in message
    assert page.evaluate("state.curId") == "videoA"
    assert page.locator("textarea.vi-edit").is_visible()
    assert page.locator("textarea.vi-edit").input_value() == "Chưa lưu"
