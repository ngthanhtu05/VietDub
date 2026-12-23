# VietDub · Bàn giao phiên làm việc

**23/12/2026 · `main` · Mốc trước đợt 7.2 đã đối chiếu với GitHub là `df97c92`. Mã, kiểm thử và tài liệu đợt này đi cùng bản bàn giao.**

## Điểm tiếp tục

Đã hoàn thiện đợt 7.2 và rà lỗi theo yêu cầu. **Không còn việc được giao.** Khi bắt đầu đã có phần đối chiếu hình dở trong `dub/preview.py`, `dub/timeline.py`, `dub/web.py`, `dub/web_ui.html` và tệp chưa theo dõi [visual_review.py](dub/visual_review.py). Đề xuất `docs/ra-soat-chat-luong-dot-5-7.md` cũng có sẵn, giữ nguyên.

- **Biên tập → Lọc thêm → Xem lại hình** so đầu WAV với đầu câu, trừ lặng đầu khi xét độ muộn, xét cảnh và dãy số. **Xem hình** ghép tạm hình gốc và câu kề. Đã bảo vệ phiên xem, giữ nháp, cho đặt hai mốc và kiểm tra phần còn hình khi lời vượt cuối. Giữ nguyên căn giờ, QC, yêu cầu ③ và bản xuất. Xem [báo cáo 7.2](docs/ket-qua-chat-luong-dot-7-2.md), D026 trong [DECISIONS.md](DECISIONS.md), [PROJECT.md](PROJECT.md), [README](README.md) và [sổ tay](so-tay.md#đối-chiếu-hình-và-lời).
- Đã sửa lỗi nhận ID thập phân và boolean, câu ở sai khóa JSON hoặc sai kiểu trong `dub/translate.py`, `dub/sync.py`. Hai API lưu cấu hình từ chối công tắc sai kiểu và âm lượng không hữu hạn. Đã bổ sung nền menu, xử lý phản hồi đến muộn và ẩn thanh phát khi che hình.

## Kiểm tra

- Windows, `.venv\Scripts\python.exe`, `PYTHONUTF8=1`, `PYTHONPATH` trỏ tới `build/test-browser-deps`. `-m dub --help`, `-m dub check`, `git diff --check` và `git diff --cached --check` thành công. `-m pytest -q --tb=short` đạt **872/872** trong 240,53 giây, tăng 47 ca. Có [kiểm thử mới](tests/test_visual_review.py) và [Chrome](tests/test_studio_browser.py) ở 390 và 1366 px, cả chuyển video và hai cửa sổ.
- Mẫu riêng tại `build/doi-chieu-dot-7-2/kiem-tra/`. Đã nghe tiếng Việt và xem hình ở tám câu gợi ý cùng KT 58, so vị trí chín WAV, thử 20.000 đoạn ngẫu nhiên. Tạo lại 15 SRT từ 375 câu, trùng từng byte với [đợt 7.1](docs/ket-qua-chat-luong-dot-7-1.md). Chưa xem hết video hoặc đánh giá lại mức nền. Không dựng lại dự án người dùng.

## Bối cảnh cần giữ

- Không tự dựng dự án Docker gốc. Bản lưu KT cần TTS khi mở với cấu hình hiện tại. Khóa WAV cũ có thể yêu cầu tạo lại toàn bộ giọng khi dựng, chưa đếm lại. KT 64 và QC 20 từng có tốc độ đỉnh phụ đề tăng ở bố cục 5. Nếu được giao tiếp, đối chiếu hai câu này trước khi đổi cách chia.
- Mẫu đợt 3, 4, 7.1 và đối chiếu khóa WAV còn ở `build/` ngoài Git. Hệ thống từng chặn dọn `hf-onnx/` trong mẫu khóa WAV và thư mục thử đợt 3 ở `%TEMP%`.
