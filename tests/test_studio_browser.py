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
        try:
            response = client.request(req.method, url.path, params=url.query, content=req.post_data,
                                      headers={"Content-Type": "application/json"})
        except Exception:
            route.abort()
            raise
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type"))

    def open_page(width):
        # Nhiều trang của cùng hồ sơ phải dùng chung kho nháp, kể cả khi đã đóng trang đầu.
        page = context.new_page()
        page.set_viewport_size({"width": width, "height": 850})
        page.set_default_timeout(5000)
        page.route("**/*", serve)
        page.goto("http://studio.test/")
        page.wait_for_function("state.proj !== null", timeout=5000)
        page.evaluate("async () => { await chooseProject('videoA'); openEditor(); }")
        return page

    with TestClient(web.create_app(cfg, root=tmp_path)) as client, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        context = browser.new_context()
        try:
            yield open_page
        finally:
            context.close()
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


def reopen(page):
    page.reload()
    page.wait_for_function("state.proj !== null")
    page.evaluate("openEditor()")


def restore(page):
    page.locator("#showDrafts").click()
    assert page.locator("#restoreDraft").is_enabled(), page.locator("#draftHint").inner_text()
    page.locator("#restoreDraft").click()
    page.wait_for_function("!byId('draftDialog').open && hasUnsavedDrafts()")


def edit_ipa(page, text):
    page.evaluate("jumpToIpa()")
    page.locator("#phonemesBox").fill(text)


def snapshot(work):
    return {p.relative_to(work): p.read_bytes() for p in work.rglob("*") if p.is_file()}


@pytest.mark.parametrize("width,close", [(390, False), (1366, True)])
def test_restore_editor_fields_only_on_request(studio_browser, tmp_path, width, close):
    work = tmp_path / "work/videoA"
    before = snapshot(work)
    page = studio_browser(width)
    page.locator(".vi-edit").fill("Xin chào Việt Nam.")
    page.locator(".delivery-select").select_option("calm")
    page.locator(".vi-edit").evaluate("el=>el.setSelectionRange(9,17)")
    page.locator('[aria-label="Nhấn cụm câu 1"]').click()
    edit_ipa(page, '{"Demo": "dˈɛmoʊ"}')
    if close:
        page.close()
        page = studio_browser(width)
    else:
        reopen(page)
    assert page.evaluate("state.curId") == "videoA"
    assert page.locator(".vi-edit").input_value() == "Câu A."
    assert not page.evaluate("hasUnsavedDrafts()")
    posts = []
    page.on("request", lambda req: posts.append(req.url) if req.method != "GET" else None)
    restore(page)
    assert page.locator(".vi-edit").input_value() == "Xin chào Việt Nam."
    assert page.locator(".delivery-select").input_value() == "calm"
    assert page.evaluate("state.focusEdits[1]") == "Việt Nam"
    assert page.locator("#phonemesBox").input_value() == '{"Demo": "dˈɛmoʊ"}'
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert snapshot(work) == before and not posts

    page.evaluate("saveSentences(false)")
    saved = read_json(work / "translated.json")[0]
    assert (saved["vi"], saved["delivery"], saved["emphasis"]) == ("Xin chào Việt Nam.", "calm", "Việt Nam")
    assert not (work / "phonemes.json").exists()
    reopen(page)
    restore(page)
    assert page.evaluate("state.phonemesDirty && !editedCount()")
    page.evaluate("savePhonemes()")
    assert read_json(work / "phonemes.json") == {"Demo": "dˈɛmoʊ"}
    reopen(page)
    assert page.locator("#draftBar").is_hidden()


def test_saved_elsewhere_requires_explicit_choice_even_after_another_reload(studio_browser, tmp_path):
    work = tmp_path / "work/videoA"
    page = studio_browser(1366)
    page.locator(".vi-edit").fill("Nháp của tôi.")
    edit_ipa(page, '{"Demo":"dˈɛmoʊ"}')
    page.close()
    other = studio_browser(390)
    other.locator(".vi-edit").fill("Bản đã duyệt.")
    other.evaluate("saveSentences(false)")
    edit_ipa(other, '{"Demo":"dˈiːmoʊ", "Keep":"kˈiːp"}')
    other.evaluate("savePhonemes()")
    before = snapshot(work)
    page = studio_browser(1366)
    for _ in range(2):
        restore(page)
        assert "Bản đã duyệt." in page.locator("#lineConflicts").inner_text()
        assert "dˈiːmoʊ" in page.locator("#ipaConflicts").text_content()
        assert "Keep" in page.locator("#phonemesBox").input_value()
        page.evaluate("saveSentences(false)")
        page.evaluate("savePhonemes()")
        assert snapshot(work) == before
        reopen(page)
    restore(page)
    page.locator("#lineConflicts button").last.click()
    page.evaluate("jumpToIpa()")
    page.locator("#ipaConflicts button").last.click()
    assert not page.evaluate("hasUnsavedDrafts()")
    assert snapshot(work) == before
    assert page.locator("#draftBar").is_hidden()


def test_independent_window_drafts_undo_and_explicit_discard(studio_browser):
    first, second = studio_browser(390), studio_browser(1366)
    first.locator(".vi-edit").fill("Nháp thứ nhất.")
    second.locator(".vi-edit").fill("Nháp thứ hai.")
    second.locator("[data-undo]").click()
    second.locator("#showDrafts").click()
    assert second.locator("#draftPicker option").count() == 1
    assert "Nháp thứ nhất." in second.locator("#draftText").input_value()
    second.locator("#draftDialog .modal-head button").click()
    second.locator(".vi-edit").fill("Nội dung thứ hai.")
    first.close()
    reopen(second)
    second.locator("#showDrafts").click()
    assert second.locator("#draftPicker option").count() == 2
    second.locator("#draftPicker").select_option(index=1)
    assert "Nháp thứ nhất." in second.locator("#draftText").input_value()
    second.once("dialog", lambda dialog: dialog.accept())
    second.locator("#discardDraft").click()
    reopen(second)
    restore(second)
    assert second.locator(".vi-edit").input_value() == "Nội dung thứ hai."
    second.locator("[data-undo]").click()
    assert second.locator("#draftBar").is_hidden()


def test_wrong_source_is_copy_only_and_cannot_save_after_other_window_changed_source(studio_browser, tmp_path):
    work = tmp_path / "work/videoA"
    page = studio_browser(1366)
    page.locator(".vi-edit").fill("Giữ lại để sao chép.")
    edit_ipa(page, '{"Demo":"dˈɛmoʊ"}')
    write_json(work / "sentences.json", [dict(id=1, start=0, end=2, text="Different.")])
    before = snapshot(work)
    page.evaluate("saveSentences(false)")
    page.evaluate("savePhonemes()")
    assert snapshot(work) == before
    reopen(page)
    page.locator("#showDrafts").click()
    assert page.locator("#restoreDraft").is_disabled()
    assert "sao chép" in page.locator("#draftHint").inner_text()
    assert "Giữ lại để sao chép." in page.locator("#draftText").input_value()
    assert "Demo" in page.locator("#draftText").input_value()
    assert snapshot(work) == before


def test_partial_ipa_can_be_recovered_only_for_matching_revision(studio_browser, tmp_path):
    page = studio_browser(390)
    edit_ipa(page, '{"Chưa xong":')
    reopen(page)
    restore(page)
    assert page.locator("#phonemesBox").input_value() == '{"Chưa xong":'
    assert page.locator("#ipaJsonState").inner_text() == "Lỗi cú pháp JSON"
    write_json(tmp_path / "work/videoA/phonemes.json", {"Approved": "əprˈuːvd"})
    reopen(page)
    page.locator("#showDrafts").click()
    assert page.locator("#restoreDraft").is_disabled()
    assert "Chưa xong" in page.locator("#draftText").input_value()


@pytest.mark.parametrize("with_own_focus", [False, True])
def test_recovery_cannot_silently_drop_a_newly_approved_emphasis(studio_browser, tmp_path, with_own_focus):
    page = studio_browser(1366)
    page.locator(".vi-edit").fill("Lời mới.")
    if with_own_focus:
        page.locator(".vi-edit").evaluate("el=>el.setSelectionRange(0,3)")
        page.locator('[aria-label="Nhấn cụm câu 1"]').click()
    work = tmp_path / "work/videoA"
    approved = read_json(work / "translated.json")
    approved[0]["emphasis"] = "Câu"
    write_json(work / "translated.json", approved)
    page.evaluate("saveSentences(false)")
    assert read_json(work / "translated.json") == approved
    reopen(page)
    page.locator("#showDrafts").click()
    assert page.locator("#restoreDraft").is_disabled()
    assert "cụm nhấn" in page.locator("#draftHint").inner_text()
    assert "Lời mới." in page.locator("#draftText").input_value()


def test_empty_ipa_draft_does_not_clear_approved_dictionary(studio_browser, tmp_path):
    work = tmp_path / "work/videoA"
    write_json(work / "phonemes.json", {"Demo": "dˈɛmoʊ"})
    page = studio_browser(1366)
    edit_ipa(page, "")
    reopen(page)
    restore(page)
    before = snapshot(work)
    page.evaluate("savePhonemes()")
    assert snapshot(work) == before
    assert page.locator("#ipaJsonState").inner_text() == "Lỗi cú pháp JSON"
    write_json(work / "phonemes.json", {"Demo": "dˈɛmoʊ", "Keep": "kˈiːp"})
    reopen(page)
    page.locator("#showDrafts").click()
    assert page.locator("#restoreDraft").is_disabled()


def test_ipa_typing_during_conflict_reload_is_not_auto_submitted(studio_browser, tmp_path):
    work = tmp_path / "work/videoA"
    page = studio_browser(1366)
    edit_ipa(page, '{"Demo":"dˈɛmoʊ"}')
    write_json(work / "phonemes.json", {"Keep": "kˈiːp"})
    before = snapshot(work)
    # Gõ thêm sau phản hồi 409, trong lúc chờ GET để đối chiếu phiên bản.
    page.evaluate("""async () => {
        const original = window.api;
        window.api = async (url, opts) => {
            const result = original(url, opts);
            if (url === '/api/project/videoA' && !opts) {
                window.api = original;
                byId('phonemesBox').value = '{"Demo":"dˈɛmoʊ","New":"njuː"}';
                editPhonemes();
            }
            return result;
        };
        await savePhonemes();
    }""")
    assert snapshot(work) == before
    reopen(page)
    restore(page)
    assert page.evaluate("JSON.parse(byId('phonemesBox').value)") == {
        "Keep": "kˈiːp", "Demo": "dˈɛmoʊ", "New": "njuː"}


def test_independent_ipa_edits_still_merge_when_retrying(studio_browser, tmp_path):
    work = tmp_path / "work/videoA"
    page = studio_browser(390)
    edit_ipa(page, '{"Demo":"dˈɛmoʊ"}')
    write_json(work / "phonemes.json", {"Keep": "kˈiːp"})
    page.evaluate("savePhonemes()")
    assert read_json(work / "phonemes.json") == {"Keep": "kˈiːp", "Demo": "dˈɛmoʊ"}
    assert page.locator("#draftBar").is_hidden()


def test_pending_ipa_cannot_be_reassigned_to_edited_source(studio_browser, tmp_path):
    page = studio_browser(1366)
    edit_ipa(page, '{"Demo":"dˈɛmoʊ"}')
    before = snapshot(tmp_path / "work/videoA")
    page.evaluate("state.sourceEdits[1] = 'Edited.'")
    page.evaluate("saveSource()")
    assert "IPA" in page.locator("#toast").text_content()
    assert snapshot(tmp_path / "work/videoA") == before
    reopen(page)
    restore(page)
    assert "Demo" in page.locator("#phonemesBox").input_value()


def test_discard_after_quota_failure_cannot_drop_text_missing_from_preview(studio_browser):
    page = studio_browser(390)
    page.locator(".vi-edit").fill("Lần lưu thành công.")
    page.evaluate("""() => {
        Storage.prototype.setItem = () => { throw new DOMException('Hết chỗ', 'QuotaExceededError'); };
    }""")
    page.locator(".vi-edit").fill("Nội dung mới chưa lưu được.")
    page.locator("#showDrafts").click()
    assert "Lần lưu thành công." in page.locator("#draftText").input_value()
    assert page.locator("#discardDraft").is_disabled()
    page.locator("#draftDialog .modal-head button").click()
    assert page.locator(".vi-edit").input_value() == "Nội dung mới chưa lưu được."


def test_switch_keeps_local_draft_separate_from_new_project(studio_browser):
    page = studio_browser(390)
    page.locator(".vi-edit").fill("Chỉ dành cho A.")
    page.once("dialog", lambda dialog: dialog.accept())
    page.evaluate("chooseProject('videoB')")
    assert page.locator("#draftBar").is_hidden()
    assert page.locator(".vi-edit").input_value() == "Câu B."
    page.evaluate("chooseProject('videoA')")
    restore(page)
    assert page.locator(".vi-edit").input_value() == "Chỉ dành cho A."


def test_storage_refusal_keeps_editor_and_explicit_save_available(studio_browser, tmp_path):
    page = studio_browser(1366)
    page.evaluate("""() => {
        Storage.prototype.setItem = () => { throw new DOMException('Hết chỗ', 'QuotaExceededError'); };
    }""")
    page.locator(".vi-edit").fill("Lưu trực tiếp.")
    assert "Không thể" in page.locator("#draftStatus").inner_text()
    page.evaluate("saveSentences(false)")
    assert read_json(tmp_path / "work/videoA/translated.json")[0]["vi"] == "Lưu trực tiếp."
    assert page.locator("#draftBar").is_hidden()


def test_input_during_save_and_unsuccessful_save_survive_reload(studio_browser, tmp_path):
    page = studio_browser(1366)
    page.locator(".vi-edit").fill("Bản gửi đi.")
    page.evaluate("""async () => {
        const saving = saveSentences(false);
        const input = document.querySelector('.vi-edit');
        input.value = 'Phần vừa gõ thêm.';
        input.dispatchEvent(new Event('input'));
        await saving;
    }""")
    saved = tmp_path / "work/videoA/translated.json"
    assert read_json(saved)[0]["vi"] == "Bản gửi đi."
    reopen(page)
    restore(page)
    assert page.locator(".vi-edit").input_value() == "Phần vừa gõ thêm."
    page.locator(".vi-edit").fill("")
    page.evaluate("saveSentences(false)")
    assert read_json(saved)[0]["vi"] == "Bản gửi đi."
    reopen(page)
    restore(page)
    assert page.locator(".vi-edit").input_value() == ""


def test_broken_record_does_not_block_editing_or_leak_into_another_video(studio_browser):
    page = studio_browser(390)
    page.locator(".vi-edit").fill("Lời chưa gửi.")
    page.evaluate("localStorage.setItem(activeDraft, '{broken')")
    reopen(page)
    page.locator("#showDrafts").click()
    assert page.locator("#restoreDraft").is_disabled()
    assert page.locator("#draftText").input_value() == "{broken"
    page.once("dialog", lambda d: d.accept())
    page.locator("#discardDraft").click()
    assert page.locator("#draftBar").is_hidden()
    assert page.locator(".vi-edit").input_value() == "Câu A."


def test_draft_modified_by_another_window_while_viewing_cannot_be_deleted(studio_browser):
    first = studio_browser(1366)
    first.locator(".vi-edit").fill("Bản ban đầu.")
    second = studio_browser(390)
    second.locator("#showDrafts").click()
    first.locator(".vi-edit").fill("Bản mới nhất.")
    second.once("dialog", lambda d: d.accept())
    second.locator("#discardDraft").click()
    assert second.locator("#draftDialog").is_visible()
    assert "đã thay đổi" in second.locator("#draftHint").inner_text()
    assert second.locator("#discardDraft").is_disabled()
    first.close()
    reopen(second)
    restore(second)
    assert second.locator(".vi-edit").input_value() == "Bản mới nhất."


def test_active_draft_discard_does_not_discard_other_edits(studio_browser, tmp_path):
    page = studio_browser(1366)
    before = snapshot(tmp_path / "work/videoA")
    page.locator(".vi-edit").fill("Nháp lời.")
    edit_ipa(page, '{"A":"ɐ"}')
    page.evaluate("byId('replyBox').value='JSON chưa nhập'; state.replyDirty=true")
    page.locator("#showDrafts").click()
    page.once("dialog", lambda d: d.accept())
    page.locator("#discardDraft").click()
    assert page.locator("#replyBox").input_value() == "JSON chưa nhập"
    assert page.locator("#phonemesBox").input_value() == "{}"
    assert page.locator(".vi-edit").input_value() == "Câu A."
    assert page.locator("#draftBar").is_hidden()
    assert snapshot(tmp_path / "work/videoA") == before
