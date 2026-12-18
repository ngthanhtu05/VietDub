# Đề Xuất Tích Hợp Thêm LLM Vào Pipeline VietDub

Tài liệu này lưu đề xuất ban đầu. Xem [hướng dẫn ba lượt thủ công](../../README.md#dịch-thủ-công) để dùng phiên bản hiện tại. VietDub đã hỗ trợ duyệt lời gốc trước khi dịch, gộp chỉ dẫn ngữ điệu vào lượt dịch và lọc câu cần sửa sau khi đo WAV. Các tỷ lệ dưới đây là mục tiêu của đề xuất.

---

## Bảng ưu tiên nhanh (theo hiệu quả / công sức)

| Ưu tiên | Khâu đề xuất | Tác động chính | Phù hợp chế độ `manual`? | Độ khó triển khai | Trạng thái (18/12/2026) |
|---:|---|---|---|---:|---|
| **P0** | 1. Vòng hậu kiểm & viết lại riêng các câu trượt QC / vấp TTS | Đẩy QC từ ~87% lên 97%+, bỏ hẳn câu ngắn/dài/vấp | Rất tốt (chỉ sửa ~15–30 câu gắn cờ) | Thấp | Đã làm |
| **P1** | 2. Đạo diễn Giọng đọc & Biên tập lời thoại (Voice Director) | Giọng đọc mượt mạch, ngắt hơi đúng chỗ, cảm xúc đúng ngữ nghĩa | Tốt (gửi lượt 2 trong cùng chat) | Trung bình | Một phần (nhãn `delivery`) |
| **P2** | 3. Tiền xử lý sửa lỗi ASR & gộp câu thông minh | Làm sạch lời gốc trước khi dịch | Thêm một lượt sao chép tùy chọn | Trung bình | Đã có duyệt từng đề xuất, gộp và tách theo mốc từ |

---

## 1. Vòng hậu kiểm & viết lại riêng các câu trượt QC / vấp TTS — *Đẩy QC lên 97%+*

### Trạng thái: đã làm
- `python -m dub fix-qc "<id>" --clip` xuất prompt chỉ gồm câu bị gắn cờ; `fix-qc --apply --run` gộp kết quả, đọc lại đúng các câu đã sửa và xuất MP4. Web UI có panel tương ứng ở tab **Lời thoại & QC**.

### Hạn chế ban đầu
Ở bước dịch đầu tiên, LLM chỉ *ước lượng* độ dài bằng số âm tiết (`min_syllables`, `target_syllables`, `max_syllables`), chưa biết thực tế VieNeu-TTS đọc câu đó nhanh hay chậm (vì từ tiếng Anh, con số, cụm khó đọc làm thời lượng thực tế lệch ±20%).
- Thực tế sau khi căn chỉnh, các bài thuyết trình dài vẫn thường còn khoảng **15–30 câu** bị ngắn (`R < 0.75`), dài (`> 1.15x`), hoặc bị Whisper QC báo vấp (`CER` cao).

### LLM sẽ cải thiện gì?
- Thêm 1 vòng hậu kiểm **chỉ gửi đúng danh sách các câu bị QC gắn cờ**, kèm:
  - Thời lượng đọc thực tế (`actual_sec`) vs khung mục tiêu (`target_sec`),
  - Lý do trượt QC cụ thể (`im lặng dư thừa`, `vượt tốc độ`, `CER cao do vấp từ`).
- LLM viết lại đúng 15–30 câu đó cho vừa khung và dễ phát âm hơn → hệ thống chỉ cần đọc lại TTS cho **đúng những câu đã sửa** và trộn lại MP4.
- **Lợi thế:** Tốn rất ít token (hoặc 1 lần copy-paste ngắn ngay trên Tab 2 của Web UI, tận dụng file `manual/retranslate_duration.txt` đã có sẵn).

---

## 2. Đạo diễn Giọng đọc & Biên tập lời thoại (Voice Director) — *Tăng độ tự nhiên & cảm xúc*

### Trạng thái: làm một phần
- JSON bản dịch nhận nhãn `delivery` tùy chọn. Có thể sửa nhãn trong tab **Lời thoại & QC**.
- Có thể bổ sung một lượt rà soát toàn bộ kịch bản tiếng Việt trước khi đọc.

### Hạn chế ban đầu
Một prompt dịch đang phải gánh cùng lúc quá nhiều nhiệm vụ (hiểu mạch bài + sửa lỗi ASR + giữ thuật ngữ + canh âm tiết + tạo bảng IPA), nên lời thoại đôi khi bị đều đều, an toàn hoặc hơi gãy mạch nối giữa hai câu liền kề.
- Ngoài ra, Giai đoạn 7 (`dub/prosody.py`) hiện chỉ đoán cảm xúc bằng cao độ F0 và độ to của audio gốc; nếu diễn giả nhấn mạnh hoặc nói mỉa mai bằng *giọng trầm*, hệ thống có thể phân loại nhầm thành `calm`.

### LLM sẽ cải thiện gì?
Thêm 1 lượt biên tập chuyên biệt sau khi dịch xong (trước TTS):
- Rà soát **liền mạch cột tiếng Việt** như một kịch bản thuyết trình thực thụ: làm mượt chỗ chuyển câu, đặt lại dấu phẩy `,` / gạch ngang `—` / dấu `?` `!` đúng nhịp lấy hơi.
- **Gắn nhãn sắc thái theo ngữ nghĩa** (`excited`, `calm`, `emphatic`, `sarcastic`, `question`) để phối hợp với F0/năng lượng gốc ở GĐ 7 khi chỉnh temperature và cao độ TTS.
- *Gợi ý cho chế độ `manual`:* Rất tiện nếu gửi làm **tin nhắn thứ 2 ngay trong cùng cuộc hội thoại ChatGPT/Claude** vì mô hình đã nắm sẵn toàn bộ ngữ cảnh video.

---

## 3. Tiền xử lý sửa lỗi ASR & gộp câu thông minh — *Hữu ích cho video công nghệ nhiều tên riêng mới*

### Trạng thái: chưa làm lượt LLM
- Đã có phần không dùng LLM: `asr_review.json` cùng nhận dạng lại các đoạn Whisper nghi ngờ; `segment.py` gộp mảnh cụt như `"So."`, `"Okay."`; mục **Kiểm tra lời gốc** trên Web để sửa tiếng Anh trước khi dịch; prompt dịch chỉ cho sửa lỗi nghe nhầm khi có căn cứ rõ.

### Hạn chế hiện tại
- Whisper đôi khi nghe nhầm các thuật ngữ/tên sản phẩm mới (ví dụ: `"GrokBot"` → `"DropBot"`, `"Claude.md"` → `"Cloud MD"`, `"dangerously-skip-permissions"` → `"dangerously skip remission"`).
- Thuật toán chia câu theo khoảng nghỉ đôi khi tách ra câu cụt 1 chữ (như `"So."` đứng lẻ 1 câu riêng dễ gây lỗi CER).

### LLM sẽ cải thiện gì?
- Chỉnh chính tả tên riêng/thuật ngữ và gợi ý gộp các mảnh câu cụt **trước bước `segment`/`translate`**, giúp cả phụ đề song ngữ EN–VI lẫn ranh giới câu sạch ngay từ đầu.
- Nên thử với các đoạn ASR có cảnh báo trước để hạn chế số lần sao chép và dán.

---

## Những khâu KHÔNG nên dùng LLM

- **Tách nhạc (Demucs), Phát hiện giọng nói (Silero VAD), Nhận dạng (Whisper), Đọc giọng (VieNeu):** Các mô hình âm thanh chuyên biệt chính xác và nhẹ hơn nhiều.
- **Căn mốc thời gian (Dynamic Timeline PAVA) & Tính chỉ số QC:** Đòi hỏi tính toán chính xác tới từng mili-giây (`0 ms` chồng lấn) — giữ nguyên thuật toán toán học hiện tại là tối ưu nhất.
