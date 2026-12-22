# VietDub · Bàn giao phiên làm việc

**23/12/2026 · `main` · Mốc trước đợt 6.1 đã đối chiếu với GitHub là `6c34ce1`. Mã và kiểm thử ở `b91481e`, tài liệu đi cùng bản bàn giao này.**

## Điểm tiếp tục

Đã hoàn tất rà soát đợt 6.1. **Không còn việc triển khai được giao.** Xem [bộ đối chiếu nghĩa](dub/fidelity.py), [kiểm thử dịch](tests/test_translation_quality.py), [PROJECT.md](PROJECT.md), D023 trong [DECISIONS.md](DECISIONS.md) và [sổ tay](so-tay.md). Khi tiếp tục, đối chiếu `HEAD` với `git ls-remote origin refs/heads/main`.

- Đã thêm 65 ca, gồm 14 ca bổ sung khi rà soát. Kiểm tra cả điều kiện trong cách nói “chỉ … khi …”, tách phủ định của vế kết quả và giữ các vế ghép để rà từng hành động. Nhận diện đổi số giữa các nhãn và gợi ý viết rõ đơn vị thời lượng. Vẫn có thể báo nhầm hoặc bỏ sót ở câu phức tạp. Giữ nguyên dịch thủ công, lời đọc, khóa WAV, prompt ③ mặc định và điều kiện dừng QC.
- Báo cáo cục bộ `docs/ra-soat-chat-luong-dot-5-7.md` có từ trước, nằm ngoài commit đợt 6.1. Khôi phục nháp khi mở lại trang và chia phụ đề có xét cả hai tiếng vẫn là đề xuất. Lần rà trước thấy mất nháp lời Việt khi mở lại trang trên Chrome ở 390 và 1366 px.

## Kiểm tra đã hoàn tất

- Dùng `.venv\Scripts\python.exe`, `PYTHONUTF8=1` và `PYTHONPATH` trỏ tới `build/test-browser-deps`. `-m dub --help`, `-m dub check`, `git diff --check` và `git diff --cached --check` thành công. Nhóm dịch đạt 207/207. `-m pytest -q --tb=short` đạt **786/786** trong 160,61 giây, gồm [kiểm thử Chrome](tests/test_studio_browser.py).
- Thử riêng 320 tổ hợp điều kiện, 288 hoán vị số liệu và 168 câu ghép, kết quả đúng như dự kiến. Trên bản sao KT và HT, 75 câu giữ nguyên danh sách cảnh báo. Mẫu NH 1 hết hai gợi ý nhầm. Dự án tạm dùng WAV giả lập với `--review-qc` có hai cảnh báo nghĩa, prompt ③ trống, `exports.current` xác nhận bộ xuất, chạy lại không tạo WAV. Chưa nghe lại hay dựng dự án thật.

## Bối cảnh cần giữ

- Đã hoàn thành 21/21 mục [kế hoạch trước](docs/ke-hoach-chat-luong-dot-3-4.md). Ba lỗi chính đợt 5 đã sửa tại `6ee51e5` và `abedbbc`. Không tự dựng dự án Docker gốc. Mười khóa WAV cần đối chiếu là ghi nhận trước lần đổi khóa, chưa đếm lại. Mở dự án không tự dựng, lần dựng đầu sau nâng cấp có thể phải tạo lại toàn bộ WAV.
- Ngoài Git có mẫu âm thanh `build/doi-chieu-dot-3/`, tám video trong `build/doi-chieu-dot-4/bo-mau-dot-4.zip` và mẫu mới ở `build/doi-chieu-khoa-wav/`. Hệ thống từng chặn dọn `hf-onnx/` trong thư mục mẫu mới (821 MiB) và thư mục thử đợt 3 ở `%TEMP%` (2,44 GiB).
