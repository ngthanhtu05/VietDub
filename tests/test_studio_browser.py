"""Kiểm thử Studio với Chrome và Playwright tùy chọn, chỉ dùng dự án tạm."""
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from dub import sync, timeline, web
from dub.utils import read_json, run_ffmpeg, wav_stamp, write_json, write_wav

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def studio_browser(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\n", encoding="utf8")
    for vid in ("A", "B"):
        work = tmp_path / "work" / f"video{vid}"
        write_json(work / "sentences.json", [{"id": 1, "start": 0, "end": 2, "text": "First."}])
        write_json(work / "translated.json", [{"id": 1, "start": 0, "end": 2, "en": "First.", "vi": f"Câu {vid}."}])

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        headers = {"Content-Type": "application/json"}
        if "range" in req.headers:
            headers["Range"] = req.headers["range"]
        try:
            response = client.request(req.method, url.path, params=url.query, content=req.post_data,
                                      headers=headers)
        except Exception:
            route.abort()
            raise
        route.fulfill(status=response.status_code, body=response.content,
                      headers={k: v for k, v in response.headers.items()
                               if k.startswith("x-vietdub-") or k in ("accept-ranges", "content-range", "content-length")},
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


def slider(page, key, value):
    page.locator("#" + key).evaluate("""(el,v) => {
        el.value=v;
        el.dispatchEvent(new Event('input',{bubbles:true}));
    }""", str(value))


@pytest.mark.parametrize("width", [390, 1366])
def test_settings_round_trip_and_restore_after_line_save(studio_browser, tmp_path, width):
    work = tmp_path / "work/videoA"
    saved = {"original_volume": 1.2, "background_volume": 1.73, "weak_background_volume": .47}
    write_json(work / "project.json", saved)
    page = studio_browser(width)
    page.evaluate("switchTab('overview')")
    values = page.evaluate("readAudioCfg()")
    assert all(values[k] == val for k, val in saved.items())
    page.evaluate("saveConfig()")
    assert read_json(work / "project.json") == saved
    slider(page, "cfgBgVol", 135)
    page.locator("#cfgNatural").click()
    assert page.evaluate("hasUnsavedDrafts()")
    page.evaluate("openEditor()")
    page.locator(".vi-edit").fill("Sửa lời, giữ thiết lập.")
    page.evaluate("saveSentences(false)")
    assert page.evaluate("readAudioCfg().background_volume") == 1.35
    assert page.evaluate("byId('cfgNatural').checked")
    assert read_json(work / "project.json") == saved
    reopen(page)
    restore(page)
    assert page.evaluate("state.tab") == "overview"
    assert page.evaluate("readAudioCfg().background_volume") == 1.35
    assert page.evaluate("byId('cfgNatural').checked")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.evaluate("saveConfig()")
    assert read_json(work / "project.json") == {**saved, "background_volume": 1.35, "natural_reading": True}
    assert not page.evaluate("hasUnsavedDrafts()")


def test_settings_merge_or_ask_across_two_windows_and_reload(studio_browser, tmp_path):
    a, b = studio_browser(1366), studio_browser(390)
    path = tmp_path / "work/videoA/project.json"
    for page in (a, b):
        page.evaluate("switchTab('overview')")
    a.locator("#cfgNatural").click()
    a.evaluate("saveConfig()")
    slider(b, "cfgBgVol", 80)
    b.evaluate("saveConfig()")
    assert read_json(path) == {"natural_reading": True, "background_volume": .8}
    assert b.evaluate("byId('cfgNatural').checked")
    a.evaluate("selectProject('videoA')")
    slider(a, "cfgBgVol", 77)
    slider(b, "cfgBgVol", 64)
    a.evaluate("saveConfig()")
    b.evaluate("saveConfig()")
    assert b.locator("#configConflicts").is_visible()
    assert "77%" in b.locator("#configConflicts").inner_text()
    assert read_json(path)["background_volume"] == .77
    reopen(b)
    restore(b)
    assert b.locator("#configConflicts").is_visible()
    b.locator("#configConflicts button").first.click()
    b.evaluate("saveConfig()")
    assert read_json(path)["background_volume"] == .64
    slider(a, "cfgBgVol", 35)
    a.evaluate("saveConfig()")
    a.locator("#configConflicts button").last.click()
    assert a.evaluate("readAudioCfg().background_volume") == .64
    assert not a.evaluate("hasUnsavedDrafts()")


def test_config_input_while_saving_and_project_switch(studio_browser, tmp_path):
    page = studio_browser(390)
    page.evaluate("switchTab('overview')")
    slider(page, "cfgBgVol", 82)
    page.evaluate("""async () => {
        const pending=saveConfig();
        byId('cfgBgVol').value=100;
        byId('cfgBgVol').dispatchEvent(new Event('input'));
        await pending;
    }""")
    assert read_json(tmp_path / "work/videoA/project.json") == {"background_volume": .82}
    assert page.evaluate("state.configEdits.background_volume") == 1
    page.on("dialog", lambda dialog: dialog.accept())
    page.evaluate("chooseProject('videoB')")
    assert not page.evaluate("hasUnsavedDrafts()")
    page.evaluate("chooseProject('videoA')")
    restore(page)
    assert page.evaluate("state.configEdits.background_volume") == 1
    page.evaluate("saveConfig()")
    assert read_json(tmp_path / "work/videoA/project.json") == {"background_volume": 1.0}


def test_case_insensitive_ipa_conflict_stays_until_choice(studio_browser, tmp_path):
    a, b = studio_browser(1366), studio_browser(390)
    w = tmp_path / "work/videoA"
    edit_ipa(a, '{"Sample":"sˈæmpəl"}')
    edit_ipa(b, '{"SAMPLE":"sˈɑːmpəl"}')
    a.evaluate("savePhonemes()")
    b.evaluate("savePhonemes()")
    assert b.locator("#ipaConflicts").is_visible()
    assert read_json(w / "phonemes.json") == {"Sample": "sˈæmpəl"}
    reopen(b)
    restore(b)
    b.locator("#ipaConflicts button").first.click()
    b.evaluate("savePhonemes()")
    assert read_json(w / "phonemes.json") == {"Sample": "sˈɑːmpəl"}
    for text in ['{"Demo":false}', '{"Demo":null}', '{"Demo":"  "}', '{"Demo":"///"}',
                 '{"Demo":"x","DEMO":"y"}']:
        edit_ipa(b, text)
        b.evaluate("savePhonemes()")
        assert b.locator("#ipaJsonState").inner_text() == "IPA chưa hợp lệ"
        assert read_json(w / "phonemes.json") == {"Sample": "sˈɑːmpəl"}


@pytest.mark.parametrize("save", [True, False])
def test_render_explicit_ipa_choice_before_job(studio_browser, tmp_path, save):
    page = studio_browser(390)
    work = tmp_path / "work/videoA"
    page.evaluate("""() => {
        window.jobsSent=[];
        const original=window.api;
        window.api=async (url, opts) => {
            if(url!=='/api/jobs/run') return original(url,opts);
            jobsSent.push(JSON.parse(opts.body));
            return {job_id:'test',project_id:'videoA'};
        };
    }""")
    edit_ipa(page, '{"Demo":"dˈɛmoʊ"}')
    page.evaluate("openEditor(); saveSentences(true)")
    assert page.locator("#renderDialog").is_visible()
    assert "1/1" in page.locator("#renderSummary").inner_text()
    assert "IPA" in page.locator("#renderPending").inner_text()
    assert page.evaluate("jobsSent.length") == 0
    page.locator("#renderDialog .btn-ghost").click()
    assert page.evaluate("jobsSent.length===0 && state.phonemesDirty")
    page.evaluate("saveSentences(true)")
    if save:
        page.locator("#renderSaveIpa").click()
        page.wait_for_function("byId('renderDialog').open && !state.phonemesDirty")
        assert page.evaluate("jobsSent.length") == 0
        assert read_json(work / "phonemes.json") == {"Demo": "dˈɛmoʊ"}
    page.locator("#renderProceed").click()
    page.wait_for_function("jobsSent.length===1")
    assert page.evaluate("jobsSent") == [{"action": "redo-tts-mix", "source": "videoA"}]
    if not save:
        assert page.evaluate("state.phonemesDirty")
        assert not (work / "phonemes.json").exists()


def test_preview_mix_follows_player_then_respects_explicit_start(studio_browser, tmp_path):
    import numpy as np
    work = tmp_path / "work/videoA"
    write_json(work / "meta.json", {"duration": 4})
    write_json(work / "project.json", {"mode": "thuyet_minh"})
    for name in ("audio.wav", "vi_voice.wav"):
        write_wav(work / name, .1 * np.sin(.13 * np.arange(16000 * 4)), 16000)
    (work / "out").mkdir()
    run_ffmpeg(["-f", "lavfi", "-i", "color=c=navy:s=320x180:d=4", "-c:v", "libx264", work / "out/dubbed.mp4"])
    page = studio_browser(390)
    page.evaluate("switchTab('overview')")
    page.wait_for_function("video.readyState>=1")
    assert page.locator("#prevStart").input_value() == "0"
    page.evaluate("seekTo(2)")
    assert page.locator("#prevStart").input_value() == "2"
    page.locator("#prevStart").fill("3")
    page.evaluate("seekTo(1)")
    assert page.locator("#prevStart").input_value() == "3"
    page.locator("#btnPreviewMix").click()
    page.wait_for_function("!byId('btnPreviewMix').disabled")
    assert "1 giây" in page.locator("#mixApprox").inner_text()
    assert "1 giây" in page.locator("#toast").inner_text()
    page.evaluate("() => { byId('previewAudio').play=()=>Promise.reject(new Error('Lỗi phát')); }")
    page.evaluate("previewMix()")
    assert "chưa phát được" in page.locator("#toast").inner_text()
    page.evaluate("chooseProject('videoB')")
    assert page.locator("#prevStart").input_value() == "0"


def snapshot(work):
    return {p.relative_to(work): p.read_bytes() for p in work.rglob("*") if p.is_file()}


def visual_example(work, *, warning=False):
    import numpy as np
    row = {"id": 1, "start": 2, "end": 4, "en": "Click button 3.", "vi": "Bấm nút số 3."}
    write_json(work / "sentences.json", [{"id": 1, "start": 2, "end": 4, "text": row["en"]}])
    write_json(work / "translated.json", [row])
    write_json(work / "meta.json", {"duration": 5})
    run_ffmpeg(["-f", "lavfi", "-i", "color=c=navy:s=320x180:d=5", "-c:v", "libx264", work / "video.mp4"])
    write_wav(work / "tts/0001.wav", .1 * np.sin(np.arange(24000) * .09), 24000)
    write_json(work / "timeline.json", [{"id": 1, "start": 2.45, "orig_start": 2, "orig_end": 4, "duration": 1,
                                         "file": "tts/0001.wav", "spoken_digest": sync.digest(row["vi"])}])
    write_json(work / "anchors.json", {"video_sig": wav_stamp(work / "video.mp4"),
                                          "scene_cfg": timeline.scene_config({}), "scene_times": [2.3]})
    write_json(work / "qc_report.json", {"total": 1, "failed": int(warning), "passed": int(not warning),
                                         "pass_rate": 0 if warning else 100, "segments": [{"id": 1, "passed": not warning}]})


@pytest.mark.parametrize("width", [390, 1366])
def test_visual_marks_absolute_time_and_preserves_draft(studio_browser, tmp_path, width):
    work = tmp_path / "work/videoA"
    visual_example(work)
    before = snapshot(work)
    page = studio_browser(width)
    assert page.evaluate("projectStep(state.proj)") == 5
    assert page.locator("#cnt-flagged").text_content() == "0"
    assert page.locator("#cnt-visual").text_content() == "1"
    page.locator(".vi-edit").fill("Bấm vào đây.")
    page.locator("#filterTitle").click()
    page.locator("#flt-visual").click()
    assert page.locator("#visualNotice").is_visible()
    assert "muộn 450 ms" in page.locator(".visual-flag").inner_text()
    page.locator('[aria-label="Xem hình câu 1"]').click()
    page.wait_for_function("visualSession?.ready && visualPlayer.readyState>=2")
    assert "Bản nháp chưa áp dụng" in page.locator("#visualStatus").inner_text()
    assert page.locator("#visualCaption").inner_text() == "Bấm nút số 3."
    assert page.evaluate("byId('visualDialog').scrollWidth <= byId('visualDialog').clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("#visualSource").inner_text() == "Gốc 00:02.000"
    page.locator("#visualBar").click()
    assert page.evaluate("visualPlayer.paused && !visualPlayer.controls")
    page.locator("#visualScene").click()
    page.locator("#markPicture").click()
    page.locator("#visualVoice").click()
    page.locator("#markSpeech").click()
    assert "muộn 150 ms" in page.locator("#visualReading").inner_text()
    page.locator('[aria-label="Tiến 100 mili giây"]').click()
    page.locator("#markSpeech").click()
    assert "muộn 250 ms" in page.locator("#visualReading").inner_text()
    page.locator("#visualSource").click()
    page.locator("#markSpeech").click()
    assert "sớm 300 ms" in page.locator("#visualReading").inner_text()
    page.locator("#resetVisual").click()
    assert "muộn 450 ms" in page.locator("#visualReading").inner_text()
    page.locator("#visualDialog .modal-head button").click()
    page.wait_for_function("visualSession===null && !visualPlayer.hasAttribute('src')")
    assert page.evaluate("visualPlayer.controls")
    assert page.locator(".vi-edit").input_value() == "Bấm vào đây."
    assert snapshot(work) == before


def test_late_visual_response_cannot_reopen_or_replace_next_clip(studio_browser, tmp_path):
    work = tmp_path / "work/videoA"
    visual_example(work)
    page = studio_browser(1366)
    page.evaluate("""() => {
        const fetchClip = window.fetch;
        window.fetch = (...args) => {
            if (!String(args[0]).endsWith('/preview-visual')) return fetchClip(...args);
            window.fetch = fetchClip;
            return new Promise(resolve => { window.finishOld = () => resolve(new Response('cũ')); });
        };
        window.oldClip = showVisual(1);
        byId('visualDialog').close();
        showVisual(1);
    }""")
    page.wait_for_function("visualSession?.ready")
    active = page.evaluate("visualPlayer.src")
    page.evaluate("finishOld(); oldClip")
    assert page.evaluate("visualPlayer.src") == active
    assert "Thiếu mốc" not in page.locator("#visualStatus").inner_text()
    page.evaluate("chooseProject('videoB')")
    page.wait_for_function("!byId('visualDialog').open && !visualSession")
    assert not page.locator("#visualCount").is_visible()
    assert page.locator("#cnt-visual").text_content() == "—"


@pytest.mark.parametrize("width", [390, 1366])
def test_visual_availability_across_studio_steps(studio_browser, tmp_path, width):
    work = tmp_path / "work/videoA"
    (work / "translated.json").unlink()
    page = studio_browser(width)
    assert page.evaluate("projectStep(state.proj)") == 3
    assert page.locator("#editEmpty").is_visible()
    page.evaluate("chooseProject('videoB')")
    assert page.evaluate("projectStep(state.proj)") == 4
    assert not page.locator("#visualCount").is_visible()
    visual_example(work, warning=True)
    page.evaluate("chooseProject('videoA')")
    assert page.evaluate("projectStep(state.proj)") == 5
    assert page.locator("#cnt-flagged").text_content() == "1"
    (work / "out").mkdir(exist_ok=True)
    (work / "out/dubbed.mp4").write_bytes((work / "video.mp4").read_bytes())
    for warning in (True, False):
        if not warning:
            write_json(work / "qc_report.json", {"total": 1, "failed": 0, "passed": 1, "pass_rate": 100,
                                                 "segments": [{"id": 1, "passed": True}]})
        page.evaluate("selectProject('videoA')")
        assert page.evaluate("projectStep(state.proj)") == 6
        assert page.locator("#cnt-flagged").text_content() == str(int(warning))
        assert page.locator("#cnt-visual").text_content() == "1"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    sync.mark_edited(work, [1])
    page.evaluate("selectProject('videoA')")
    assert page.evaluate("state.proj.flags.needs_export && !state.proj.flags.has_dubbed")
    assert not page.locator('[aria-label="Xem hình câu 1"]').count()
    assert page.locator("#cnt-visual").text_content() == "—"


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
    write_json(work / "sentences.json", [{"id": 1, "start": 0, "end": 2, "text": "Different."}])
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


@pytest.mark.parametrize("width", [390, 1366])
def test_studio_recovers_interrupted_project_from_sidebar(studio_browser, tmp_path, width):
    from dub import translation_transaction

    work_b = tmp_path / "work/videoB"
    original = read_json(work_b / "translated.json")
    backup = work_b / ".translation-999"
    backup.mkdir()
    saved_tr = backup / "translated.json"
    saved_tr.write_bytes((work_b / "translated.json").read_bytes())
    stamp = (work_b / "translated.json").stat().st_mtime_ns
    previous = {name: None for name in translation_transaction._EDIT_FILES}
    previous["translated.json"] = stamp
    write_json(work_b / "translated.json", [{"id": 1, "start": 0.0, "end": 2.0, "en": "Beta.", "vi": "Hỏng."}])
    write_json(work_b / translation_transaction.JOURNAL, {
        "key": 999, "previous": previous, "edit_only": True, "group": "edit",
    })

    page = studio_browser(width)
    if width < 1190:
        page.locator("#libraryToggle").click()
    item = page.locator('.proj-item[data-vid="videoB"]')
    assert "Cần phục hồi" in item.inner_text()
    page.once("dialog", lambda d: d.accept())
    item.locator(".proj-select").click()
    page.wait_for_function("state.curId === 'videoB'")
    if width < 1190:
        assert not page.evaluate("document.body.classList.contains('show-library')")
    assert not (work_b / translation_transaction.JOURNAL).exists()
    assert read_json(work_b / "translated.json") == original


def test_delete_current_project_clears_all_drafts_and_storage(studio_browser, tmp_path):
    page = studio_browser(1366)
    page.locator(".vi-edit").fill("Nháp trước khi xóa.")
    page.locator('[data-tab="overview"]').click()
    page.locator("#cfgNatural").check()
    assert page.evaluate("Object.keys(localStorage).some(k => k.startsWith(draftPrefix))")
    page.locator('.proj-item[data-vid="videoA"] .proj-del-btn').click(force=True)
    page.locator("#btnConfirmDelete").click()
    page.wait_for_function("state.curId === 'videoB'")
    assert not (tmp_path / "work/videoA").exists()
    assert page.evaluate("!hasUnsavedDrafts()")
    assert page.evaluate("!Object.keys(localStorage).some(k => k.startsWith(draftPrefix))")


def test_insert_multiple_empty_ipa_terms_keeps_editing_smooth(studio_browser, tmp_path):
    write_json(tmp_path / "work/videoA/terms_audit.json", {
        "total_terms": 2, "flagged": 2, "preview_path": None,
        "items": [
            {"term": "FooBar", "forms": ["FooBar"], "count": 1, "sids": [1], "g2p_keys": [], "ipas": [], "in_dict": False, "flags": ["bị Việt hóa"]},
            {"term": "BazQux", "forms": ["BazQux"], "count": 1, "sids": [1], "g2p_keys": [], "ipas": [], "in_dict": False, "flags": ["bị Việt hóa"]},
        ],
    })
    page = studio_browser(1366)
    page.locator('[data-tab="manual"]').click()
    assert page.locator("#ipaPanel").evaluate("el => el.open")
    buttons = page.locator("#termsBody button")
    buttons.nth(0).click()
    buttons.nth(1).click()
    raw = page.locator("#phonemesBox").input_value()
    assert '"FooBar": ""' in raw and '"BazQux": ""' in raw
    assert "IPA chưa hợp lệ" in page.locator("#ipaJsonState").inner_text()
