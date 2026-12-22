# VietDub · Bàn giao phiên làm việc

**2026-12-22 · `main` · HEAD đối chiếu `56b36de` · Đã hoàn thành**

## Điểm tiếp tục

Đã thiết lập bốn tệp quản lý ngữ cảnh theo yêu cầu. Không còn nhiệm vụ được giao hoặc trở ngại cần xử lý. Khi có yêu cầu mới, làm theo [AGENTS.md](AGENTS.md) và đối chiếu lại `git status --short --branch` trước khi sửa.

- [AGENTS.md](AGENTS.md) điều phối việc đọc đầu phiên, ghi sau nhiệm vụ quan trọng và kiểm tra trước khi bàn giao.
- [PROJECT.md](PROJECT.md) mô tả mã đang có trên máy, gồm cả các thay đổi chưa commit. Đã thay các cảnh báo cũ về nhập nhầm nguồn và chọn MP4 dự phòng bằng cơ chế kiểm tra, phục hồi và đọc `export.json` hiện hành.
- [DECISIONS.md](DECISIONS.md) ghi các lựa chọn D001–D011 và căn cứ. Commit quản lý ngữ cảnh chỉ gồm bốn tệp Markdown ở gốc. Các thay đổi liệt kê bên dưới vẫn nằm ngoài commit này.

## Thay đổi có sẵn cần giữ

Trước phiên này đã có **26 tệp được Git theo dõi có sửa đổi và 9 tệp chưa được theo dõi**. Các thay đổi liên quan đến dịch từng phần, sửa IPA, lịch sử biên tập, nghe thử, nhấn cụm, nhịp đọc, rà giọng, trạng thái xuất và tài liệu. [Kế hoạch cải thiện](ke-hoach-cai-thien.md) ghi nhận cả bốn đợt đã triển khai. Phần căn cứ đầu kế hoạch mô tả tình trạng trước khi sửa.

Chín tệp mới có sẵn gồm `dub/bilingual.py`, `dub/edit_history.py`, `dub/emphasis.py`, `dub/preview.py`, `dub/rhythm.py`, `dub/voice_review.py` và `tests/test_editor_tools.py`, `tests/test_expression.py`, `tests/test_rhythm.py`. Nếu làm việc từ bản chỉ có commit trên, kiểm tra sự hiện diện của các tệp này trước khi dựa vào mô tả tính năng hoặc số kiểm thử dưới đây.

## Kiểm tra trong phiên

- Python 3.11.9 trong `.venv`. `python -m dub --help` và `python -m dub check` thành công. CUDA, FFmpeg, CTranslate2 và VieNeu sẵn sàng.
- `python -m pytest -q` đạt **506/506** trên bản làm việc, gồm các kiểm thử chưa được Git theo dõi.
- Chỉ kiểm tra tự động và đối chiếu mã, tài liệu, lịch sử Git. Phiên này không thử Studio trên trình duyệt, nghe giọng hoặc dựng lại video thật.
