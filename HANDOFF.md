# VietDub · Bàn giao phiên làm việc

**22/12/2026 · `main` · Mốc đầu phiên `322c4b8`. Hai commit mã `6ee51e5` và `abedbbc` đi cùng commit tài liệu này.**

## Kết quả rà soát

Đã rà soát cả hai lượt sửa, bổ sung kiểm thử và chốt bốn nhóm lỗi. Không còn việc sửa mã được giao. Khi tiếp tục, đối chiếu `HEAD` với `git ls-remote origin refs/heads/main`.

- `6ee51e5` bảo vệ nháp khi đổi video và phục hồi khi lưu lời, IPA hoặc lịch sử gặp lỗi. Chọn lại video đang mở hủy yêu cầu chuyển còn chờ. [Nhật ký phục hồi](dub/translation_transaction.py) giới hạn lần lưu trực tiếp vào nhóm tệp biên tập để giữ phản hồi mới dán trong `manual/`. Đã xác minh đọc được nhật ký cũ.
- `abedbbc` phân biệt bộ tạo, thiết bị và độ chính xác trong khóa WAV, khâu TTS và nghe thử. Sửa cách đọc thời lượng bằng chữ, rà ngày và phủ định. Khi rà soát đã chặn lấy đơn vị từ mốc khác trong câu và tránh coi giá trị `None` giữ nguyên là mất phủ định.
- Xem [PROJECT](PROJECT.md), D020–D022 trong [DECISIONS](DECISIONS.md), [README](README.md) và [sổ tay](so-tay.md). Khóa cũ thiếu thông tin bộ tạo có thể cần đọc lại toàn bộ khi dựng. Chỉ mở dự án không tự dựng. Ngày mơ hồ ưu tiên ngày/tháng/năm. Câu nhiều mốc hoặc nhiều vế vẫn cần đối chiếu.

## Kiểm tra

- Dùng `.venv\Scripts\python.exe`, `PYTHONUTF8=1` và `PYTHONPATH` trỏ đến `build/test-browser-deps` chứa Playwright. `-m dub --help`, `-m dub check`, `git diff --check`, `git diff --cached --check` thành công. `-m pytest -q --tb=short` đạt **721/721**, gồm [kiểm thử Chrome](tests/test_studio_browser.py). Đã thử sáu trạng thái Studio ở 390 và 1366 px trên dự án tạm.
- Đối chiếu lại lời và khóa của 9 WAV thật tại `build/doi-chieu-khoa-wav/`. Lượt trước đã thử PyTorch CUDA → ONNX fp32 → ONNX int8 với seed 42, nghe mẫu và so cả ba SRT. Chưa thử chuyển máy vật lý hoặc dựng dự án người dùng. Bộ nhớ đệm thử riêng `hf-onnx/` ngoài Git còn khoảng 821 MiB do hệ thống chặn dọn thư mục.

## Bối cảnh trước đó

Đợt 2.1, 3 và 4 đã hoàn thành 21/21 mục [kế hoạch chất lượng](docs/ke-hoach-chat-luong-dot-3-4.md). Đợt 5–7 mới là đề xuất.

- Đợt 2.1 sửa cách đọc số, rà phủ định và thử lại sao lưu khi bị khóa. [Đợt 3](docs/ket-qua-chat-luong-dot-3.md) cải thiện seed, nhịp, ngữ điệu và mức nghe thử. [Đợt 4](docs/ket-qua-chat-luong-dot-4.md) thêm lọc tốc độ phụ đề theo tiếng, giữ nguyên QC và 15 SRT đối chứng. Xem [PROJECT.md](PROJECT.md) và D014–D019 trong [DECISIONS.md](DECISIONS.md).
- Tại máy, mẫu nghe ở `build/doi-chieu-dot-3/` và tám video trong `build/doi-chieu-dot-4/bo-mau-dot-4.zip` nằm ngoài Git. Không tự dựng lại dự án Docker gốc còn 10 khóa WAV cần đối chiếu và cảnh báo nghĩa ID 4, 35. Máy từng chặn dọn thư mục thử riêng đợt 3 trong `%TEMP%` (2,44 GiB).
