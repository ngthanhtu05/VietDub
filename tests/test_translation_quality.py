"""Đối chứng nghĩa và cách đọc ở lượt ②, trên cả câu đúng và sai."""
import pytest

from dub import bilingual, cli, fidelity, mix, preview, sync, translate, tts
from dub.textnorm import normalize_bilingual
from dub.utils import write_json


@pytest.mark.parametrize("text,expected", [
    ("Tỷ lệ khung hình 16:10.", "Tỷ lệ khung hình mười sáu trên mười."),
    ("Tỉ lệ là 16:9.", "Tỉ lệ là mười sáu trên chín."),
    ("Lúc 16:10.", "Lúc mười sáu giờ mười."),
    ("Lúc 10:05.", "Lúc mười giờ lẻ năm phút."),
    ("Lúc 12:03:15.", "Lúc mười hai giờ ba phút mười lăm giây."),
    ("Tỷ lệ 1:1000.", "Tỷ lệ một trên một nghìn."),
    ("Máy chủ chạy 24/7.", "Máy chủ chạy hai mươi tư trên bảy."),
    ("Ngày 24/7.", "Ngày hai mươi tư tháng bảy."),
    ("Phân số 24/7.", "Phân số hai mươi tư phần bảy."),
    ("Cần 1/2 kg.", "Cần một phần hai ki lô gam."),
    ("100 Mbps và 10 MB/s", "một trăm mê ga bít trên giây và mười mê ga bai trên giây"),
    ("1,5 Gb/s", "một phẩy năm gi ga bít trên giây"),
    ("2 GBps", "hai gi ga bai trên giây"),
    ("1/2 MB/s", "một phần hai mê ga bai trên giây"),
    ("10–20 Mb/s", "mười đến hai mươi mê ga bít trên giây"),
    ("60 FPS", "sáu mươi khung hình trên giây"),
    ("2 kg,5 km", "hai ki lô gam, năm ki lô mét"),
])
def test_spoken_context(text, expected):
    assert normalize_bilingual(text) == expected


@pytest.mark.parametrize("en,vi,kind", [
    ("The distance is 5 km.", "Khoảng cách là 5 kg.", "unit"),
    ("Download at 100 Mbps.", "Tải ở 100 MB/s.", "unit"),
    ("10 MB/s", "10 Mb/s", "unit"),
    ("8 Mb", "8 MB", "unit"),
    ("2 gigabytes per second", "2 GB", "unit"),
    ("60 km/h", "60 m/s", "unit"),
    ("Half a degree at 10°C.", "Nửa độ ở 10°F.", "unit"),
    ("The service is enabled.", "Dịch vụ không được bật.", "negation"),
    ("The server is online.", "Máy chủ không trực tuyến.", "negation"),
    ("A 50% drop.", "Tăng 50%.", "direction"),
    ("A 10 percent increase.", "Giảm 10%.", "direction"),
    ("Temperatures rose from 10°C to 20°C.", "Nhiệt độ giảm từ 10°C xuống 20°C.", "direction"),
    ("Prices dropped from $20 to $10.", "Giá tăng từ 20 lên 10 đô la.", "direction"),
    ("Use a 16:10 aspect ratio.", "Dùng tỷ lệ 10:16.", "ratio"),
    ("Use SQLite and PostgreSQL.", "Dùng MySQL và PostgreSQL.", "technical"),
    ("Connect to Redis.", "Kết nối với RabbitMQ.", "technical"),
    ("Use GraphQL.", "Dùng SQL.", "technical"),
    ("Unless it fails, continue.", "Nếu có lỗi thì tiếp tục.", "condition"),
])
def test_dangerous_changes_are_visible(en, vi, kind):
    row = dict(id=7, start=0, end=3, en=en, vi=vi)
    result = translate.validate_translation([row])
    assert any(i["kind"] == kind and i["id"] == 7 for i in result["fidelity_issues"])


@pytest.mark.parametrize("en,vi", [
    ("5 kilometers.", "5 km."),
    ("Use 1/2 kilogram.", "Dùng 0,5 kg."),
    ("100 megabits per second.", "100 Mb/s."),
    ("Use 10 MBps.", "Dùng 10 MB/s."),
    ("100 MB/s", "100 MB mỗi giây"),
    ("10°C", "10 độ C"),
    ("10 degrees Fahrenheit", "10 độ F"),
    ("The server is down.", "Máy chủ không hoạt động."),
    ("Prices dropped from $20 to $10.", "Giá giảm từ 20 xuống 10 đô la."),
    ("Use 1 Gbps.", "Dùng 1 Gb/s."),
    ("A 50% drop.", "Giảm 50%."),
    ("A 10 percent increase.", "Tăng 10%."),
    ("The service is disabled.", "Dịch vụ không được bật."),
    ("The app is free.", "Ứng dụng không mất phí."),
    ("The feature is optional.", "Tính năng này không bắt buộc."),
    ("Is the server running?", "Máy chủ có chạy không?"),
    ("It only takes 2 seconds.", "Chỉ mất 2 giây."),
    ("Unless it fails, continue.", "Trừ khi xảy ra lỗi, hãy tiếp tục."),
    ("Unless it fails, continue.", "Nếu không có lỗi, hãy tiếp tục."),
    ("Imagine if I had a server.", "Hãy hình dung mình có một máy chủ."),
    ("Whatever that might be.", "Bất kể đó là gì."),
    ("Use a 16:10 aspect ratio.", "Dùng tỷ lệ 16:10."),
    ("24/7 support.", "Hỗ trợ 24 giờ mỗi ngày, 7 ngày mỗi tuần."),
    ("Open 24 hours a day, 7 days a week.", "Mở cửa 24/7."),
    ("One more thing.", "Thêm một điều nữa."),
    ("Use SQLite and PostgreSQL.", "Dùng SQLite và PostgreSQL."),
    ("Use Postgres for storage.", "Dùng PostgreSQL để lưu trữ."),
])
def test_correct_translations_do_not_trigger_warnings(en, vi):
    assert not fidelity.check(en, vi)


def test_preview_render_and_subtitles_keep_their_respective_forms(tmp_path):
    text = "Dùng SQLite với tốc độ 100 Mbps và 10 MB/s."
    row = dict(id=4, start=0., end=5., vi=text, en="Use SQLite at 100 Mbps and 10 MB/s.")
    write_json(tmp_path / "translated.json", [row])
    cfg = cli.load_config(cli.ROOT / "config.yaml", None)
    draft = preview.VoicePreview().render(tmp_path, cli.ROOT, cfg, {
        "id": 4, "kind": "text", "revision": sync.digest([row])})
    synth = tts.Synth(cfg["tts"], cli.ROOT, tmp_path)
    job, = tts.build_jobs(synth, [row], {}, {})
    assert draft["lines"][0]["tts"] == job["text"]
    assert "mê ga bít trên giây" in job["text"] and "mê ga bai trên giây" in job["text"]
    assert "SQLite" in bilingual.readings(job["text"], synth.engine.phoneme_dict)
    terms = {item["term"] for item in tts.audit_terms(tmp_path, cli.ROOT, cfg["tts"])["items"]}
    assert "SQLite" in terms and not terms.intersection({"MB", "Mbps"})
    tl = [dict(id=4, file="tts/0004.wav", start=0., duration=5., orig_end=5.)]
    entry, = mix.subtitle_entries(tl, {4: row}, {4: tts.effective_text(row, {})})
    assert entry[2] == text


def test_new_ipa_preserves_project_override_and_cache_scope(tmp_path):
    rows = [dict(id=1, vi="Dùng SQLite."), dict(id=2, vi="Dùng Redis."), dict(id=3, vi="Đọc 50 Mbps.")]
    write_json(tmp_path / "translated.json", rows)
    custom = {"SQLite": "sˈiːkwəl lˈaɪt"}
    assert tts.affected_ipa_ids(tmp_path, cli.ROOT, {}, custom) == [1]
    edited = tts.Synth({}, cli.ROOT, tmp_path, ipa=custom)
    default = tts.Synth({}, cli.ROOT, tmp_path)
    assert bilingual.readings("SQLite", edited.engine.phoneme_dict) == custom
    jobs = tts.build_jobs(default, rows, {}, {})
    assert [job["id"] for job in jobs
            if default._key(job["text"], 1) != edited._key(job["text"], 1)] == [1]


def test_normalization_change_only_invalidates_affected_audio(tmp_path):
    import numpy as np
    from dub.utils import wav_stamp, write_wav

    rows = [dict(id=1, vi="Tỷ lệ 16:10."), dict(id=2, vi="Lúc 16:10.")]
    cfg = {"tts": {"qc": {"whisper": False}}}
    index = {}
    for row in rows:
        path = tmp_path / f"tts/{row['id']:04d}.wav"
        write_wav(path, np.ones(tts.SR, dtype=np.float32) * .05, tts.SR)
        index[str(row["id"])] = dict(text=row["vi"].replace("16:10", "mười sáu giờ mười"),
                                     duration=1., wav_stamp=wav_stamp(path))
    write_json(tmp_path / "tts/index.json", index)
    assert cli.tts_changes(tmp_path, cfg, rows) == {1}
