"""Đối chứng nghĩa và cách đọc ở lượt ②, trên cả câu đúng và sai."""
import pytest

from dub import bilingual, cli, fidelity, mix, preview, qc, sync, translate, tts
from dub.textnorm import normalize_bilingual
from dub.utils import read_json, write_json


@pytest.mark.parametrize("text,expected", [
    ("Tỷ lệ khung hình 16:10.", "Tỷ lệ khung hình mười sáu trên mười."),
    ("Tỉ lệ là 16:9.", "Tỉ lệ là mười sáu trên chín."),
    ("Tỷ lệ 16:9 hoặc 16:10.", "Tỷ lệ mười sáu trên chín hoặc mười sáu trên mười."),
    ("Tỉ lệ 4:3, 16:10 và 21:10.", "Tỉ lệ bốn trên ba, mười sáu trên mười và hai mươi mốt trên mười."),
    ("Tỷ lệ 16:9 lúc 16:10.", "Tỷ lệ mười sáu trên chín lúc mười sáu giờ mười."),
    ("Tỷ lệ 16:10 tối ưu.", "Tỷ lệ mười sáu trên mười tối ưu."),
    ("Màn hình hiển thị 10:05 sáng.", "Màn hình hiển thị mười giờ lẻ năm phút sáng."),
    ("Màn hình 16:10.", "Màn hình mười sáu trên mười."),
    ("10:05 hoặc 16:10.", "mười giờ lẻ năm phút hoặc mười sáu giờ mười."),
    ("Thời lượng 01:30.", "Thời lượng một phút ba mươi giây."),
    ("Video dài 00:05.", "Video dài năm giây."),
    ("Thời lượng 90:00.", "Thời lượng chín mươi phút."),
    ("Thời lượng 01:30:05.", "Thời lượng một giờ ba mươi phút năm giây."),
    ("01:30.", "một giờ ba mươi."),
    ("Hẹn gặp vào 24/7/2026.", "Hẹn gặp vào ngày hai mươi tư tháng bảy năm hai nghìn không trăm hai mươi sáu."),
    ("Ngày 01/02/2026.", "Ngày một tháng hai năm hai nghìn không trăm hai mươi sáu."),
    ("192.168.1.1:8080", ("một trăm chín mươi hai chấm một trăm sáu mươi tám chấm một chấm một "
                         "cổng tám nghìn không trăm tám mươi")),
    ("Mở 127.0.0.1:22.", "Mở một trăm hai mươi bảy chấm không chấm không chấm một cổng hai mươi hai."),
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
    ("You can log in.", "Bạn không đăng nhập được.", "negation"),
    ("It is safe.", "Điều này không an toàn.", "negation"),
    ("Sign in now.", "Đừng đăng nhập ngay.", "negation"),
    ("Log into the app.", "Đừng đăng nhập vào ứng dụng.", "negation"),
    ("You can log in.", "Bạn không hề đăng nhập được.", "negation"),
    ("Sign in now.", "Đừng bao giờ đăng nhập.", "negation"),
    ("This works.", "Cách này chẳng hề hoạt động.", "negation"),
    ("This option is available.", "Tùy chọn này không khả dụng.", "negation"),
    ("The file is available.", "Tệp không có sẵn.", "negation"),
    ("You are allowed to edit it.", "Bạn không được phép chỉnh sửa.", "negation"),
    ("The service is enabled.", "Dịch vụ chưa bao giờ được bật.", "negation"),
    ("This is required.", "Điều này không bắt buộc.", "negation"),
    ("None of the files were saved.", "Các tệp đã được lưu.", "negation"),
    ("Nobody can access it.", "Ai cũng truy cập được.", "negation"),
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
    row = {"id": 7, "start": 0, "end": 3, "en": en, "vi": vi}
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
    ("You can log in.", "Bạn đăng nhập được."),
    ("You cannot log in.", "Bạn không đăng nhập được."),
    ("Can you log in?", "Bạn đăng nhập được không?"),
    ("It is safe.", "Điều này an toàn."),
    ("Is it safe?", "Điều này có an toàn không?"),
    ("It is unsafe.", "Điều này không an toàn."),
    ("It is dangerous.", "Điều này không an toàn."),
    ("It isn't safe.", "Điều này không an toàn."),
    ("Stay signed out.", "Đừng đăng nhập."),
    ("Use it as a guest.", "Dùng mà không đăng nhập."),
    ("This option is unavailable.", "Tùy chọn này không khả dụng."),
    ("Is this available?", "Tùy chọn này có sẵn không?"),
    ("You are not allowed to edit.", "Bạn không được phép chỉnh sửa."),
    ("This has never worked.", "Cách này chưa bao giờ hoạt động."),
    ("Nobody has logged in.", "Chưa có ai đăng nhập."),
    ("The function returns None.", "Hàm trả về None."),
    ("It is optional.", "Điều này không bắt buộc."),
    ("The account is inactive.", "Tài khoản không hoạt động."),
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


@pytest.mark.parametrize("en,wrong,correct,kind", [
    ("You can log in.", "Bạn đăng nhập không được.", "Bạn đăng nhập được.", "negation"),
    ("You can sign in.", "Bạn đăng nhập chẳng được.", "Bạn có thể đăng nhập.", "negation"),
    ("It is safe.", "Điều này không hề an toàn.", "Điều này an toàn.", "negation"),
    ("You can save the file.", "Bạn lưu không được.", "Bạn có thể lưu tệp.", "negation"),
    ("You can log in without a password.", "Bạn không đăng nhập được nếu không có mật khẩu.",
     "Không cần mật khẩu vẫn đăng nhập được.", "negation"),
    ("You cannot log in without a password.", "Bạn vẫn đăng nhập được mà không cần mật khẩu.",
     "Bạn không thể đăng nhập nếu không có mật khẩu.", "negation"),
    ("You can log in, but you cannot edit.", "Bạn không thể đăng nhập, nhưng có thể chỉnh sửa.",
     "Bạn không thể chỉnh sửa, nhưng vẫn đăng nhập được.", "negation"),
    ("You can't edit but you can save.", "Bạn có thể chỉnh sửa nhưng không thể lưu.",
     "Bạn có thể lưu nhưng không thể chỉnh sửa.", "negation"),
    ("You can view but not edit.", "Bạn không được xem nhưng có thể sửa.",
     "Bạn có thể xem nhưng không được sửa.", "negation"),
    ("If you have a password, log in.", "Nếu không có mật khẩu, hãy đăng nhập.",
     "Hãy đăng nhập nếu bạn có mật khẩu.", "condition"),
    ("If you don't have a key, don't continue.", "Nếu có khóa thì đừng tiếp tục.",
     "Nếu không có khóa thì đừng tiếp tục.", "condition"),
    ("Unless you have a key, do not continue.", "Nếu có khóa thì không được tiếp tục.",
     "Nếu không có khóa thì không được tiếp tục.", "condition"),
    ("If it fails, retry.", "Nếu không có lỗi thì thử lại.", "Nếu không thành công thì thử lại.", "condition"),
    ("If it works, continue.", "Nếu nó không hoạt động thì tiếp tục.",
     "Nếu nó hoạt động thì tiếp tục.", "condition"),
    ("If it fails, don't continue.", "Nếu thành công, đừng tiếp tục.",
     "Nếu có lỗi, đừng tiếp tục.", "condition"),
    ("If you don't log in, you can't edit.", "Nếu bạn đăng nhập, bạn không thể sửa.",
     "Nếu bạn không đăng nhập, bạn không thể sửa.", "condition"),
    ("If you are not logged in, you cannot edit.", "Nếu đã đăng nhập thì không được sửa.",
     "Nếu chưa đăng nhập thì không được sửa.", "condition"),
    ("If the service is enabled, log in.", "Nếu dịch vụ bị tắt thì đăng nhập.",
     "Nếu dịch vụ đang bật, hãy đăng nhập.", "condition"),
    ("Unless you can log in, restart.", "Nếu bạn đăng nhập được thì khởi động lại.",
     "Nếu bạn không đăng nhập được thì khởi động lại.", "condition"),
    ("You can log in without a password.", "Bạn chỉ đăng nhập được khi có mật khẩu.",
     "Không có mật khẩu, bạn vẫn đăng nhập được.", "negation"),
    ("You cannot log in without a password.", "Bạn chỉ đăng nhập được khi không có mật khẩu.",
     "Bạn chỉ đăng nhập được khi có mật khẩu.", "negation"),
    ("You cannot edit unless you log in.", "Bạn chỉ được chỉnh sửa khi chưa đăng nhập.",
     "Bạn chỉ được chỉnh sửa khi đã đăng nhập.", "negation"),
    ("You cannot edit unless you log in.", "Bạn chỉ được chỉnh sửa khi đã đăng xuất.",
     "Chỉ khi đăng nhập bạn mới được chỉnh sửa.", "negation"),
    ("You cannot log in without a password.", "Bạn chỉ đăng nhập được khi quên mật khẩu.",
     "Chỉ khi có mật khẩu, bạn mới đăng nhập được.", "negation"),
    ("You can log in and edit.", "Bạn đăng nhập được nhưng chỉnh sửa không được.",
     "Bạn đăng nhập và chỉnh sửa được.", "negation"),
    ("If you cannot log in, restart.", "Trừ khi bạn không đăng nhập được, hãy khởi động lại.",
     "Trừ khi bạn đăng nhập được, hãy khởi động lại.", "condition"),
    ("If you can log in, restart.", "Trừ khi đăng nhập được, hãy khởi động lại.",
     "Trừ khi không đăng nhập được, hãy khởi động lại.", "condition"),
    ("If you don't have a key, don't continue.", "Trừ khi có khóa, hãy tiếp tục.",
     "Trừ khi có khóa, đừng tiếp tục.", "negation"),
    ("If you can log in but cannot edit, try again.", "Nếu đăng nhập và chỉnh sửa được, hãy thử lại.",
     "Nếu đăng nhập được nhưng không chỉnh sửa được, hãy thử lại.", "negation"),
    ("If you have a password and cannot log in, reset it.", "Nếu có mật khẩu và đăng nhập được, hãy đặt lại.",
     "Nếu có mật khẩu nhưng không đăng nhập được, hãy đặt lại.", "negation"),
    ("A takes 5 ms and B takes 10 ms.", "A mất 10 ms và B mất 5 ms.",
     "B mất 10 ms và A mất 5 ms.", "number"),
    ("A: 5 ms, B: 10 ms.", "B: 5 ms, A: 10 ms.", "A: 5 ms, B: 10 ms.", "number"),
    ("A takes 5 ms and B takes 10 ms.", "A mất 10 ms, còn B 5 ms.", "B mất 10 ms, A 5 ms.", "number"),
    ("A takes only 5 ms and B takes 10 ms.", "A mất 10 ms, B chỉ mất 5 ms.",
     "B mất 10 ms, A chỉ mất 5 ms.", "number"),
    ("Server A uses 1.5 GB and server B uses 2 GB.", "Máy chủ A dùng 2 GB, máy chủ B dùng 1,5 GB.",
     "Máy chủ B dùng 2 GB, máy chủ A dùng 1,5 GB.", "number"),
    ("Redis takes 5 milliseconds and Docker takes 8 ms.", "Redis mất 8 ms và Docker mất 5 ms.",
     "Docker mất 8 ms còn Redis mất 5 mili giây.", "number"),
    ("X: 5 ms, Y: 10 ms, Z: 5 ms.", "X: 10 ms, Y: 5 ms, Z: 5 ms.",
     "Z: 5 ms, Y: 10 ms, X: 5 ms.", "number"),
])
def test_meaning_tracks_the_action_condition_or_label(en, wrong, correct, kind):
    row = {"id": 12, "start": 0, "end": 5, "en": en, "vi": wrong}
    issues = translate.validate_translation([row])["fidelity_issues"]
    assert any(i["id"] == 12 and i["kind"] == kind and i["reason"] for i in issues)
    assert not fidelity.check(en, correct)


@pytest.mark.parametrize("en,vi", [
    ("Can you log in?", "Bạn đăng nhập được không?"),
    ("You can't log in.", "Bạn đăng nhập không được."),
    ("You can log in without a password.", "Bạn đăng nhập không cần mật khẩu."),
    ("You can log in without a password.", "Bạn không cần mật khẩu để đăng nhập."),
    ("You can log in without a password.", "Bạn không cần đăng nhập bằng mật khẩu."),
    ("You can log in without a password.", "Dù không có mật khẩu, bạn vẫn đăng nhập được."),
    ("You cannot log in without a password.", "Phải có mật khẩu mới đăng nhập được."),
    ("You cannot log in without a password.", "Bạn cần mật khẩu mới đăng nhập được."),
    ("You cannot edit unless you log in.", "Bạn chỉ có thể chỉnh sửa khi đã đăng nhập."),
    ("You cannot edit unless you log in.", "Bạn phải đăng nhập mới chỉnh sửa được."),
    ("You can use it without logging in.", "Bạn dùng được mà không cần đăng nhập."),
    ("You can log in, but you cannot edit.", "Bạn đăng nhập được nhưng chỉnh sửa không được."),
    ("You can log in at home but cannot log in here.", "Ở nhà bạn đăng nhập được, ở đây thì không."),
    ("If you have no key, don't continue.", "Nếu không có khóa, đừng tiếp tục."),
    ("If you have a password, you cannot log in.", "Nếu có mật khẩu bạn không thể đăng nhập."),
    ("If you can't log in, try again.", "Nếu đăng nhập không được, hãy thử lại."),
    ("Unless it fails, continue.", "Trừ khi có lỗi, hãy tiếp tục."),
    ("Unless it fails, continue.", "Nếu thành công thì tiếp tục."),
    ("If you don't have a key, wait.", "Trừ khi có khóa, hãy đợi."),
    ("If you can log in, save the file.", "Nếu đăng nhập được, hãy lưu tệp."),
    ("If we look at the chart, sales rose in May.", "Nhìn vào biểu đồ, doanh số tăng trong tháng 5."),
    ("If we look at the last six months, at May we had an event.",
     "Nhìn lại 6 tháng qua, hồi tháng 5 chúng tôi có một sự kiện."),
    ("A takes 5 ms and B takes 5 ms.", "B mất 5 ms và A mất 5 ms."),
    ("A takes 5 ms then A takes 10 ms.", "Sau lần A mất 5 ms, A mất 10 ms."),
    ("A and B take 5 ms and 10 ms respectively.", "B mất 10 ms, A mất 5 ms."),
    ("In May it returned None.", "Tháng 5 nó trả về None."),
])
def test_meaning_keeps_equivalent_wording_and_ambiguous_labels(en, vi):
    assert not fidelity.check(en, vi)


def test_mixed_duration_units_need_clarification_without_replacing_values():
    en = "The film lasts one hour and thirty minutes, the clip lasts one minute and thirty seconds."
    vi = "Video dài 01:30, clip dài 01:30."
    issues = fidelity.check(en, vi)
    assert len(issues) == 1 and issues[0]["kind"] == "unit"
    assert "ghi rõ" in issues[0]["reason"] and "01:30" in issues[0]["reason"]
    assert not fidelity.check(en, "Video dài 1 giờ 30 phút, clip dài 1 phút 30 giây.")
    assert any(i["kind"] == "number" for i in fidelity.check(en, "Video dài 01:30, clip dài 01:35."))
    assert any(i["kind"] == "number" for i in fidelity.check(en, "Video dài 01:35, clip dài 01:35."))
    assert tts.speech_input({"id": 1, "en": en, "vi": vi}, {}) == vi


def test_new_meaning_warnings_preserve_manual_import_and_qc_selection(tmp_path):
    source = [{"id": 1, "start": 0, "end": 4, "text": "You can log in without a password."},
              {"id": 2, "start": 4, "end": 8, "text": "A takes 5 ms and B takes 10 ms."}]
    write_json(tmp_path / "sentences.json", source)
    _, reply = translate.export_manual_prompt(tmp_path, cli.ROOT)
    lines = ["Bạn không đăng nhập được nếu không có mật khẩu.", "A mất 10 ms, B mất 5 ms."]
    write_json(reply, {"source_id": read_json(tmp_path / "manual/source.json")["source"],
                       "sentences": [{"id": i, "vi": vi} for i, vi in enumerate(lines, 1)]})
    result = translate.import_manual_reply(tmp_path, cli.ROOT)
    rows = read_json(tmp_path / "translated.json")
    assert result["ok"] and [r["vi"] for r in rows] == lines
    assert {i["id"] for i in result["validation"]["fidelity_issues"]} == {1, 2}
    timeline = [{"id": r["id"], "start": r["start"], "duration": 4} for r in rows]
    write_json(tmp_path / "timeline.json", timeline)
    report = qc.evaluate_timeline(timeline, rows)
    write_json(tmp_path / "qc_report.json", report)
    assert report["passed"] == 2 and not report["flagged_ids"]
    assert not any(s["manual_review"] for s in report["segments"])
    assert report["fidelity_issues"] == result["validation"]["fidelity_issues"]
    assert translate.export_qc_fix_prompt(tmp_path, cli.ROOT)["count"] == 0
    selected = translate.export_qc_fix_prompt(tmp_path, cli.ROOT, content_ids=[1])
    assert selected["flagged_ids"] == [1]
    assert "1 câu do người biên tập chọn thêm" in selected["prompt_text"]
    assert "bị hệ thống QC gắn cờ" not in selected["prompt_text"]
    report = qc.evaluate_timeline(timeline, rows, {"2": {"cer": .8, "duration": 4}})
    write_json(tmp_path / "qc_report.json", report)
    assert report["flagged_ids"] == [2]
    assert translate.export_qc_fix_prompt(tmp_path, cli.ROOT)["flagged_ids"] == [2]


@pytest.mark.parametrize("en,expected", [
    ("Duration: 01:30 (mm:ss).", "một phút ba mươi giây"),
    ("Duration: 1 minute 30 seconds.", "một phút ba mươi giây"),
    ("Duration: 01:30 (hh:mm).", "một giờ ba mươi phút"),
    ("Duration: 1 hour 30 minutes.", "một giờ ba mươi phút"),
    ("One hour and thirty minutes.", "một giờ ba mươi phút"),
    ("Duration: 01:30 (one hour and thirty minutes).", "một giờ ba mươi phút"),
    ("An hour, thirty minutes.", "một giờ ba mươi phút"),
    ("One hour and 30 minutes.", "một giờ ba mươi phút"),
    ("An hour and a half.", "một giờ ba mươi phút"),
    ("One and a half hours.", "một giờ ba mươi phút"),
    ("One minute and thirty seconds.", "một phút ba mươi giây"),
])
def test_duration_respects_source_units(en, expected):
    row = {"id": 1, "en": en, "vi": "Thời lượng 01:30."}
    assert normalize_bilingual(tts.speech_input(row, {})) == f"Thời lượng {expected}."
    assert tts.effective_text(row, {}) == row["vi"]
    assert not fidelity.check(en, row["vi"])


def test_duration_mismatch_preserves_translated_values():
    row = {"id": 1, "en": "Duration: 1 minute 30 seconds.", "vi": "Thời lượng 01:35."}
    assert normalize_bilingual(tts.speech_input(row, {})) == "Thời lượng một phút ba mươi lăm giây."
    assert any(item["kind"] == "number" for item in fidelity.check(row["en"], row["vi"]))
    assert not fidelity.check("One hour thirty minutes.", "Một giờ ba mươi phút.")
    assert not fidelity.check("One hour thirty minutes and 5 seconds.", "Thời lượng 01:30:05.")
    assert not fidelity.check("1 min as shown.", "1 phút như trên.")


@pytest.mark.parametrize("en,vi,spoken,wrong", [
    ("An hour and thirty minutes.", "Video dài 01:35.", "Video dài một giờ ba mươi lăm phút.", True),
    ("Two hours and forty-five minutes.", "Thời lượng 02:45.", "Thời lượng hai giờ bốn mươi lăm phút.", False),
    ("One minute thirty-five seconds.", "Thời lượng 01:30.", "Thời lượng một phút ba mươi giây.", True),
])
def test_word_duration_keeps_vi_values_and_checks_both_units(en, vi, spoken, wrong):
    assert normalize_bilingual(tts.speech_input({"id": 1, "en": en, "vi": vi}, {})) == spoken
    assert [i["kind"] for i in fidelity.check(en, vi)] == (["number"] if wrong else [])


@pytest.mark.parametrize("vi", ["Hẹn lúc 01:30.", "Tỷ lệ 01:30.", "Thời lượng 01:30 và 02:30."])
def test_duration_does_not_override_other_contexts(vi):
    row = {"id": 1, "en": "One hour and thirty minutes.", "vi": vi}
    assert tts.speech_input(row, {}) == vi


def test_source_with_another_duration_does_not_change_units_of_clip():
    row = {"id": 1, "en": "The film lasts two hours and ten minutes, the clip lasts 01:30.",
           "vi": "Phim dài 2 giờ 10 phút, clip dài 01:30."}
    assert normalize_bilingual(tts.speech_input(row, {})).endswith("clip dài một phút ba mươi giây.")
    assert not fidelity.check(row["en"], row["vi"])


@pytest.mark.parametrize("en,vi", [
    ("July 24, 2026.", "Ngày 24/7/2026."),
    ("24 July 2026.", "24/07/2026."),
    ("24/7/2026.", "Ngày 24 tháng 7 năm 2026."),
    ("2026-07-24.", "Ngày 24/7/2026."),
    ("24/7/2026, use 1/2 kg.", "Ngày 24/7/2026, dùng 0,5 kg."),
])
def test_date_is_not_a_fraction(en, vi):
    assert not fidelity.check(en, vi)
    assert all(raw != "7/2026" for _, _, raw in fidelity.quantities(vi, True))


@pytest.mark.parametrize("en,vi", [
    ("July 24, 2026.", "Ngày 24/8/2026."),
    ("24/7/2026.", "Ngày 24/7/2025."),
    ("05/06/2026.", "Ngày 06/05/2026."),
    ("24/7/2026.", "Hỗ trợ 24/7."),
])
def test_date_changes_are_visible(en, vi):
    assert any(i["kind"] == "number" for i in fidelity.check(en, vi))


def test_voice_context_preserves_subtitle_text_and_timing(tmp_path):
    from dub.subtitles import srt_time

    pairs = [
        ("Ratio 16:9 or 16:10.", "Tỷ lệ 16:9 hoặc 16:10."),
        ("The display shows 10:05 AM.", "Màn hình hiển thị 10:05 sáng."),
        ("See you on 24/7/2026.", "Hẹn gặp vào 24/7/2026."),
        ("Connect to 192.168.1.1:8080.", "Kết nối với 192.168.1.1:8080."),
        ("One hour and thirty minutes.", "Thời lượng 01:30."),
    ]
    rows = {i: {"id": i, "start": i*7., "end": i*7.+6., "en": en, "vi": vi} for i, (en, vi) in enumerate(pairs, 1)}
    timeline = [{"id": i, "file": f"tts/{i:04d}.wav", "start": r["start"], "duration": 6., "orig_end": r["end"]}
                for i, r in rows.items()]
    write_json(tmp_path / "translated.json", list(rows.values()))
    cfg = cli.load_config(cli.ROOT / "config.yaml", None)
    synth = tts.Synth(cfg["tts"], cli.ROOT, tmp_path)
    jobs = tts.build_jobs(synth, list(rows.values()), {}, {})
    viewer = preview.VoicePreview()
    for job in jobs:
        draft = viewer.render(tmp_path, cli.ROOT, cfg, {
            "id": job["id"], "kind": "text", "revision": sync.digest(list(rows.values()))})
        assert draft["lines"][0]["tts"] == job["text"]
    assert jobs[-1]["text"] == "Thời lượng một giờ ba mươi phút."
    subs = mix.subtitle_entries(timeline, rows, {i: tts.effective_text(r, {}) for i, r in rows.items()})
    mix.write_subtitle_files(tmp_path, subs, rows, cfg["mix"])
    for name, langs in (("vi", ["vi"]), ("en", ["en"]), ("song_ngu", ["vi", "en"])):
        blocks = (tmp_path / f"{name}.srt").read_text(encoding="utf-8").strip().split("\n\n")
        for block, (i, r) in zip(blocks, rows.items(), strict=True):
            times = f"{srt_time(r['start'])} --> {srt_time(r['end'])}"
            assert block.splitlines() == [str(i), times, *(r[lang] for lang in langs)]


def test_preview_render_and_subtitles_keep_their_respective_forms(tmp_path):
    text = "Dùng SQLite với tốc độ 100 Mbps và 10 MB/s."
    row = {"id": 4, "start": 0., "end": 5., "vi": text, "en": "Use SQLite at 100 Mbps and 10 MB/s."}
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
    tl = [{"id": 4, "file": "tts/0004.wav", "start": 0., "duration": 5., "orig_end": 5.}]
    entry, = mix.subtitle_entries(tl, {4: row}, {4: tts.effective_text(row, {})})
    assert entry[2] == text


def test_new_ipa_preserves_project_override_and_cache_scope(tmp_path):
    rows = [{"id": 1, "vi": "Dùng SQLite."}, {"id": 2, "vi": "Dùng Redis."}, {"id": 3, "vi": "Đọc 50 Mbps."}]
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

    rows = [{"id": 1, "vi": "Tỷ lệ 16:10."}, {"id": 2, "vi": "Lúc 16:10."},
            {"id": 3, "vi": "Thời lượng 01:30."}, {"id": 4, "vi": "Thời lượng 01:30.", "en": "1 hour 30 minutes."},
            {"id": 5, "vi": "Thời lượng 01:30.", "en": "One hour and thirty minutes."}]
    old_text = ["Tỷ lệ mười sáu giờ mười.", "Lúc mười sáu giờ mười.",
                "Thời lượng một giờ ba mươi.", "Thời lượng một giờ ba mươi phút.", "Thời lượng một phút ba mươi giây."]
    cfg = {"tts": {"qc": {"whisper": False}}}
    index = {}
    for row, previous in zip(rows, old_text, strict=True):
        path = tmp_path / f"tts/{row['id']:04d}.wav"
        write_wav(path, np.ones(tts.SR, dtype=np.float32) * .05, tts.SR)
        index[str(row["id"])] = {"text": previous,
                                 "duration": 1., "wav_stamp": wav_stamp(path)}
    write_json(tmp_path / "tts/index.json", index)
    assert cli.tts_changes(tmp_path, cfg, rows) == {1, 3, 5}
