# VietDub · Bàn giao phiên làm việc

**2026-12-22 · `main` · Mốc trước đợt 2 `823e141` · Đã hoàn thành đợt 2**

## Trạng thái

Đợt 1 đã commit riêng tại `823e141`, gồm ba bản sửa nhập dịch, [báo cáo rà soát](docs/ra-soat-chat-luong-2026-12-22.md) và kiểm thử hồi quy. Commit đợt 2 gồm các cải tiến dịch, phát âm và [kiểm thử đối chứng](tests/test_translation_quality.py).

- [Mẫu dịch](prompts/manual_translate.txt) nhắc giữ đơn vị, tỷ lệ, phủ định và ngoại lệ. [fidelity.py](dub/fidelity.py) gợi ý rà sai nghĩa, tên kỹ thuật và chiều tăng giảm, giữ nguyên điều kiện dừng QC.
- [textnorm.py](dub/textnorm.py) phân biệt tỷ lệ, giờ, ngày, phân số và `24/7`. Đơn vị dữ liệu phân biệt bit và byte. [tts.py](dub/tts.py) loại số kèm đơn vị khỏi danh sách thuật ngữ cần IPA. [Từ điển chung](dub/assets/phonemes_en.csv) cập nhật cách đọc sáu tên kỹ thuật.
- Xem [PROJECT.md](PROJECT.md), D013 trong [DECISIONS.md](DECISIONS.md) và [sổ tay](so-tay.md#số-và-đơn-vị). Cách hiểu ký hiệu còn phụ thuộc ngữ cảnh, nhất là khi chỉ có số như `16:10`.

## Đã kiểm tra

- `.venv\Scripts\python.exe -m pytest -q` đạt **595/595**. Thử thêm prompt ②, phần chữ đưa vào TTS, IPA riêng và khóa WAV theo câu.
- Đã nghe bốn cặp mẫu trước và sau trên VieNeu v3 Turbo, giọng Hải Đăng, cùng seed 42, và một câu bổ sung có GraphQL, Postgres, IoT. Ba SRT mẫu đủ chữ, đúng thứ tự, không chồng mốc.
- Rà lại bản dịch Docker 71 câu ở chế độ chỉ đọc. Còn hai cảnh báo ở ID 4 và 35, giảm từ bốn. Cùng 10 ID cần đối chiếu lại WAV như trước đợt 2. Chưa dựng lại video thật, chưa thử giao diện qua trình duyệt hoặc gửi prompt cho dịch vụ ngoài.

## Điểm tiếp tục

Không còn việc được giao. Đề xuất chưa thực hiện của đợt 3 gồm nhịp giữa các câu, mức âm nghe thử và seed TTS. Không tự dựng lại dự án cũ. Đọc [AGENTS.md](AGENTS.md) và đối chiếu Git khi bắt đầu nhiệm vụ tiếp theo.
