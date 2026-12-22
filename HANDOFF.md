# VietDub · Bàn giao phiên làm việc

**22/12/2026 · `main` · Mốc mã đã xác minh trên `origin/main` là `0bddcff`, sau `4a7db61`. Bản bàn giao nằm trong commit tài liệu kế tiếp.**

## Điểm tiếp tục

Đã commit và push đợt 2.1, 3 và 4, hoàn thành 21/21 mục [kế hoạch chất lượng](docs/ke-hoach-chat-luong-dot-3-4.md). Không còn việc được giao. Đợt 5–7 mới là đề xuất. Nếu được giao sửa tiếp, ưu tiên viết kiểm thử giữ nháp khi đổi video và phục hồi dữ liệu khi lưu lỗi.

- Đợt 2.1 sửa cách đọc số, rà phủ định và thử lại sao lưu khi bị khóa. [Đợt 3](docs/ket-qua-chat-luong-dot-3.md) cải thiện seed, nhịp, ngữ điệu và mức nghe thử. [Đợt 4](docs/ket-qua-chat-luong-dot-4.md) thêm lọc tốc độ phụ đề theo tiếng, giữ nguyên QC và 15 SRT đối chứng. Xem [PROJECT.md](PROJECT.md) và D014–D019 trong [DECISIONS.md](DECISIONS.md).
- Tại máy, mẫu nghe ở `build/doi-chieu-dot-3/` và tám video trong `build/doi-chieu-dot-4/bo-mau-dot-4.zip` nằm ngoài Git. Không tự dựng lại dự án Docker gốc còn 10 khóa WAV cần đối chiếu và cảnh báo nghĩa ID 4, 35. Máy từng chặn dọn thư mục thử riêng đợt 3 trong `%TEMP%` (2,44 GiB).

## Phát hiện đã tái hiện, chưa sửa

1. [Studio](dub/web_ui.html) kiểm tra nháp trước khi gọi API. Trên Chrome, trì hoãn tải B 800 ms, chuyển từ A sang B rồi gõ thêm ở A. Khi quay lại A, phần vừa gõ đã mất, không có xác nhận. Nháp có trước khi bấm chuyển vẫn được cảnh báo.
2. Giả lập lỗi ghi qua [API](dub/web.py) và [save_rows](dub/translate.py). Lỗi ghi bản dịch có thể làm mất lời rút gọn đang dùng. Lỗi ghi SRT để lại bản dịch mới và SRT cũ. Lỗi rà thuật ngữ sau lưu IPA vẫn đổi IPA. Cả ba trả 400 và còn bản trong lịch sử.
3. [Khóa WAV](dub/tts.py) trùng khi giữ seed 42, đổi PyTorch sang ONNX rồi fp32 sang int8. Đã thử với bộ tạo giả, chưa so âm thanh thật giữa hai bộ tạo.
4. [Lời đọc](dub/textnorm.py) có thể hiểu sai `01:30` khi nguồn viết giờ và phút bằng chữ. [Rà nghĩa](dub/fidelity.py) bỏ sót một số cách phủ định và coi phần tháng/năm của `24/7/2026` là phân số.

## Kiểm tra

Dùng `.venv\Scripts\python.exe`. Cuối đợt 4, `-m pytest -q --tb=short` đạt **660/660**. Sau rà soát, nhóm `test_editor_tools.py`, `test_voice_seed.py`, `test_translation_quality.py` đạt **147/147**. Chưa có kiểm thử hồi quy cho các phát hiện trên. Khi chốt phiên, chạy lại `-m dub --help`, `-m dub check` và `git diff --cached --check` thành công. Đã đối chiếu mốc mã bằng `git ls-remote origin refs/heads/main`. Chỉ cập nhật tài liệu sau mốc này, không chạy lại toàn bộ pytest.
