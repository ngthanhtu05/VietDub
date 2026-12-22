# VietDub · Bàn giao phiên làm việc

**23/12/2026 · `main` · Mốc trước khi rà soát đã đối chiếu với GitHub là `f3f002b`. Mã và kiểm thử ở `1896660`, tài liệu đi cùng bản bàn giao này.**

## Điểm tiếp tục

Đã hoàn tất rà soát phần mở rộng đợt 5. **Không còn việc triển khai được giao.** [Studio](dub/web_ui.html) giữ nháp riêng từng video và cửa sổ. [API](dub/web.py) đối chiếu nguồn và thư mục khi lưu. Khi tiếp tục, kiểm tra `HEAD` với `git ls-remote origin refs/heads/main`.

- Khi có xung đột phải chọn giá trị. Nguồn, mốc hoặc cụm nhấn không còn tương thích thì giữ nội dung để sao chép. Nháp phụ thuộc vào địa chỉ và hồ sơ trình duyệt. Sửa nguồn, các ô phản hồi và JSON của phiên nhập dở nằm ngoài phần tự lưu. Xem [README](README.md), [sổ tay](so-tay.md#bản-nháp-trên-máy), [PROJECT.md](PROJECT.md) và D024 trong [DECISIONS.md](DECISIONS.md).
- Khi rà soát đã chặn xóa IPA do ô trống, tự gửi phần gõ thêm lúc xử lý xung đột, mất cụm nhấn vừa duyệt và bỏ nháp từ bản xem cũ lúc hết chỗ. Muốn xóa hết IPA riêng, dùng `{}`. Báo cáo cục bộ `docs/ra-soat-chat-luong-dot-5-7.md` có từ trước, chưa được Git theo dõi. Thử chỗ ngắt và tốc độ đọc song ngữ trên mẫu SO vẫn là đề xuất.

## Kiểm tra đã hoàn tất

- Dùng `.venv\Scripts\python.exe`, `PYTHONUTF8=1` và `PYTHONPATH` trỏ tới `build/test-browser-deps`. `-m dub --help`, `-m dub check`, `git diff --check` và `git diff --cached --check` thành công. `-m pytest -q --tb=short` đạt **808/808** trong 210,55 giây. Đợt này thêm 19 ca [Chrome](tests/test_studio_browser.py) và 3 ca [API](tests/test_editor_tools.py), gồm 7 ca khi rà soát.
- Đóng hẳn Chrome rồi mở lại cùng hồ sơ tạm ở 390 và 1366 px, khôi phục đúng. Kiểm tra sáu trạng thái Studio ở cả hai cỡ, mô phỏng ba trạng thái bằng báo cáo QC đã lưu vì khóa WAV cũ. Thử riêng cả lỗi đọc kho trình duyệt, gõ thêm khi lưu IPA và có bản duyệt mới giữa lúc xem và khôi phục. Chưa thử trình duyệt khác hoặc dựng dự án thật.

## Bối cảnh cần giữ

- Đã hoàn thành 21/21 mục [kế hoạch trước](docs/ke-hoach-chat-luong-dot-3-4.md). Ba lỗi chính đợt 5 đã sửa tại `6ee51e5` và `abedbbc`. Không tự dựng dự án Docker gốc. Mười khóa WAV cần đối chiếu là ghi nhận trước lần đổi khóa, chưa đếm lại. Mở dự án không tự dựng, lần dựng đầu sau nâng cấp có thể phải tạo lại toàn bộ WAV.
- Ngoài Git có mẫu âm thanh `build/doi-chieu-dot-3/`, tám video trong `build/doi-chieu-dot-4/bo-mau-dot-4.zip` và mẫu mới ở `build/doi-chieu-khoa-wav/`. Hệ thống từng chặn dọn `hf-onnx/` trong thư mục mẫu mới (821 MiB) và thư mục thử đợt 3 ở `%TEMP%` (2,44 GiB).
