# VietDub · Bàn giao phiên làm việc

**2026-12-22 · `main` · Mốc trước commit này `ed73569` · Đã hoàn thành**

## Điểm tiếp tục

Đã đưa toàn bộ 35 tệp còn lại vào cùng commit với bản cập nhật bàn giao này. Không còn việc được giao. Khi bắt đầu nhiệm vụ mới, đọc [AGENTS.md](AGENTS.md) và đối chiếu `git status --short --branch` cùng `git log -1 --oneline`. Chưa push lên remote.

## Những thay đổi đã lưu

- Commit `ed73569` thiết lập bốn tệp quản lý ngữ cảnh. Mã và kiểm thử từng được ghi là “bản làm việc” trong [DECISIONS.md](DECISIONS.md) nay đã được Git theo dõi. Xem [PROJECT.md](PROJECT.md) để tra cứu luồng xử lý.
- Studio hỗ trợ nghe thử câu và câu kề, xem trước phụ đề, lịch sử chỉnh sửa, khôi phục phần dịch, nhấn cụm, xử lý IPA Việt–Anh và rà giọng. `tts.natural_reading` mặc định tắt để giữ cách đọc hiện có.
- Đã rà 26 tệp sửa đổi và 9 tệp mới, gồm 6 mô-đun và 3 tệp kiểm thử mới. Quy tắc bỏ qua hiện có đã loại dữ liệu video, môi trường ảo, cache và tệp công cụ cục bộ. Không cần đổi [`.gitignore`](.gitignore).

## Kiểm tra trước commit

- `.venv\Scripts\python.exe -m pytest -q` đạt **506/506** trên Python 3.11.9.
- `git diff --cached --check` đạt sau khi bỏ một dòng trống thừa cuối [test_editor_tools.py](tests/test_editor_tools.py).
- Phiên commit này chỉ kiểm tra tự động và rà tệp. Không thử lại Studio trên trình duyệt, nghe giọng hay dựng video thật.
