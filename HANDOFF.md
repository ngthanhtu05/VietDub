# VietDub · Bàn giao phiên làm việc

**23/12/2026 · `main` · Mốc đầu đợt đã đối chiếu với GitHub là `e6b85e6`. Mã và kiểm thử ở `6442ad8`, tài liệu đi cùng bản bàn giao này.**

## Điểm tiếp tục

Đã hoàn tất rà soát đợt 7.1. **Không còn việc triển khai được giao.** [Bộ chia](dub/subtitles.py) lên bố cục 5, giữ cụm và cân thời gian theo cả hai tiếng. Ba SRT và [xem trước](dub/preview.py) dùng chung cách làm tròn mili giây. Chỉ làm mới `mix` khi các đầu vào khác hợp lệ, giữ nguyên điều kiện dừng QC. Xem [báo cáo](docs/ket-qua-chat-luong-dot-7-1.md), D025 trong [DECISIONS.md](DECISIONS.md), [PROJECT.md](PROJECT.md), [README](README.md) và [sổ tay](so-tay.md#phụ-đề).

- Đối chiếu 15 cặp SRT trên 375 câu sau `validate_timeline`. Giữ toàn văn, thứ tự, mốc ngoài từng câu, không chồng khung. Khung song ngữ nhanh giảm 307/1.032 → 163/1.033. Đổi đồng thời hai tiếng giúp SO 23 đọc kịp. KT 64 và QC 20 vẫn có tốc độ đỉnh tăng. Nếu được giao rà tiếp, ưu tiên hai câu này.
- Trên máy có `build/doi-chieu-dot-7-1/doi-chieu-15-srt.zip` và `SO-7.1.mp4` cùng thư mục. Đã nghe tiếng Việt, xem hình ở các mốc chọn của SO 1–6, SO 23, KT 64 và QC 20. Chưa xem hết năm video hoặc dựng lại dự án người dùng. Báo cáo đề xuất `docs/ra-soat-chat-luong-dot-5-7.md` có từ trước, chưa được Git theo dõi.

## Kiểm tra đã hoàn tất

- Dùng `.venv\Scripts\python.exe`, `PYTHONUTF8=1` và `PYTHONPATH` trỏ tới `build/test-browser-deps`. `-m dub --help`, `-m dub check`, `git diff --check` và `git diff --cached --check` thành công. `-m pytest -q --tb=short` đạt **825/825** trong 240,92 giây. Thêm 17 ca cho [bố cục](tests/test_subtitles_split.py), [xem trước](tests/test_editor_tools.py) và [xuất lại](tests/test_export_state.py).
- Thử riêng 3.000 câu và 39.770 trường hợp sát giới hạn thời gian. Xuất lại trên dự án tạm dùng WAV giả lập, xác nhận dùng lại giọng, timeline và QC. Không sửa bản xuất thật.

## Bối cảnh cần giữ

- Đã hoàn thành 21/21 mục [kế hoạch trước](docs/ke-hoach-chat-luong-dot-3-4.md). Ba lỗi chính đợt 5 đã sửa tại `6ee51e5` và `abedbbc`. Không tự dựng dự án Docker gốc. Mười khóa WAV cần đối chiếu là ghi nhận trước lần đổi khóa, chưa đếm lại. Mở dự án không tự dựng, lần dựng đầu sau nâng cấp có thể phải tạo lại toàn bộ WAV.
- Ngoài Git có mẫu âm thanh `build/doi-chieu-dot-3/`, tám video trong `build/doi-chieu-dot-4/bo-mau-dot-4.zip` và mẫu mới ở `build/doi-chieu-khoa-wav/`. Hệ thống từng chặn dọn `hf-onnx/` trong thư mục mẫu mới (821 MiB) và thư mục thử đợt 3 ở `%TEMP%` (2,44 GiB).
