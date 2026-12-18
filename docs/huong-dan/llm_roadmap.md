# Đề Xuất Tích Hợp Thêm LLM Vào Pipeline VietDub

Tài liệu tổng hợp các khâu có thể bổ sung LLM để nâng chất lượng lồng tiếng, độ tự nhiên và hiệu quả xuất bản YouTube của **VietDub** (đúc kết từ dữ liệu chạy thực tế trên các video như `O_zcc6Xl12g`, `vlfCjWuv4es`, `rjI-Xieb9v8`, `bxuYDT-BWaI`).

---

## Bảng ưu tiên nhanh (theo hiệu quả / công sức)

| Ưu tiên | Khâu đề xuất | Tác động chính | Phù hợp chế độ `manual`? | Độ khó triển khai | Trạng thái (18/12/2026) |
|---:|---|---|---|---:|---|
| **P0** | 1. Xuất bản YouTube & Chọn Shorts (`publish-pack`) | Tăng CTR tiêu đề, Chapters rõ ý, Shorts có hook & kết trọn vẹn | Rất tốt (1 prompt gọn ở Tab 4) | Thấp | Đã làm (trừ chữ Thumbnail; Shorts đã bỏ) |
| **P0** | 2. Vòng hậu kiểm & viết lại riêng các câu trượt QC / vấp TTS | Đẩy QC từ ~87% lên 97%+, bỏ hẳn câu ngắn/dài/vấp | Rất tốt (chỉ sửa ~15–30 câu gắn cờ) | Thấp | Đã làm |
| **P1** | 3. Đạo diễn Giọng đọc & Biên tập lời thoại (Voice Director) | Giọng đọc mượt mạch, ngắt hơi đúng chỗ, cảm xúc đúng ngữ nghĩa | Tốt (gửi lượt 2 trong cùng chat) | Trung bình | Một phần (nhãn `delivery`) |
| **P2** | 4. Tiền xử lý sửa lỗi ASR & gộp câu thông minh | Làm sạch tên riêng mới & phụ đề EN gốc trước khi chia câu | Hơi bất tiện (thêm lượt copy); hợp API/Ollama | Trung bình | Chưa làm (đã có phần không dùng LLM) |

---

## 1. Khâu Xuất bản YouTube & Chọn đoạn Shorts (`publish-pack`) — *Ưu tiên cao nhất*

### Trạng thái: đã làm
- `publish-pack --llm` gọi Gemini/Ollama; `--export-prompt` và `--apply` cho chế độ `manual`; panel LLM ở tab **Xuất bản** trên Web UI.
- LLM tạo 4 phương án tiêu đề, tóm tắt, Chapters tiếng Việt, Tags và bình luận ghim (`prompts/publish.md`). Khi không dùng LLM, bản heuristic vẫn chạy như cũ.
- Chưa làm: gợi ý chữ in lên Thumbnail.
- Tính năng cắt Shorts 9:16 đã bỏ hẳn (cả bản heuristic), nên mục 3 bên dưới không còn áp dụng.

### Hạn chế ban đầu (`dub/publish.py`)
Trước đó `publish-pack` chạy **100% bằng rule/heuristic cứng** (không dùng LLM):
- **Tiêu đề YouTube:** Ghép cứng template `[Việt Hóa] <tiêu đề gốc tiếng Anh>` → khô, ít tạo tò mò (CTR thấp).
- **Chapters (Mốc thời gian):** Cắt 6–8 chữ đầu của câu đầu tiên tại mỗi mốc anchor → hay ra tên chương cụt ngủn kiểu `"02:15 Và điều tiếp theo mình muốn nói..."`.
- **Cắt YouTube Shorts 9:16:** Chọn bằng âm lượng và mật độ dấu `!/?` → dễ cắt trúng đoạn diễn giả nói lớn nhưng **không trọn câu chuyện**, 3 giây đầu thiếu câu hook mở màn nên người xem dễ lướt qua.

### LLM sẽ cải thiện gì?
Chỉ cần **1 lượt prompt duy nhất** (~3–5k token, gửi lời Việt kèm timestamp):
1. **Tiêu đề & Thumbnail:** Sinh 3–5 phương án tiêu đề Việt hóa bắt mắt theo nhiều góc tiếp cận (tò mò, con số, thực chiến) + gợi ý 3–5 chữ ngắn để in lên Thumbnail.
2. **Chapters chuẩn biên tập:** Đặt tên chương súc tích, đúng trọng tâm từng phần của video.
3. **Chọn 2–3 đoạn Shorts 35–55 giây trọn ý:** Tìm đoạn có đủ **Hook (3s đầu gây chú ý) → Insight → Câu chốt**, đồng thời tự viết dòng tiêu đề banner in phía trên khung video dọc 9:16 thay vì cắt cứng câu thoại đầu tiên.
4. **Mô tả, Tags & Bình luận ghim:** Viết bình luận ghim khơi gợi tranh luận đúng nội dung video để kéo tương tác YouTube.

---

## 2. Vòng hậu kiểm & viết lại riêng các câu trượt QC / vấp TTS — *Đẩy QC lên 97%+*

### Trạng thái: đã làm
- `python -m dub fix-qc "<id>" --clip` xuất prompt chỉ gồm câu bị gắn cờ; `fix-qc --apply --run` gộp kết quả, đọc lại đúng các câu đã sửa và xuất MP4. Web UI có panel tương ứng ở tab **Lời thoại & QC**.
- Khi dịch bằng API, khâu căn thời gian tự rút gọn hoặc viết đầy đủ hơn các câu lệch, tối đa `align.qc_retries` vòng.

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

## 3. Đạo diễn Giọng đọc & Biên tập lời thoại (Voice Director) — *Tăng độ tự nhiên & cảm xúc*

### Trạng thái: làm một phần
- Đã có: trường `delivery` tùy chọn (11 nhãn như `emphatic`, `rhetorical`, `sarcastic`, `continuation`) trong prompt dịch tự động, biên tập và dịch thủ công; `dub/prosody.py` trộn nhãn này với F0/năng lượng gốc (`DELIVERY_BIAS`) và làm mượt các câu nối ý; Web UI cho chọn ngữ điệu từng câu.
- Chưa có: lượt "đạo diễn giọng" riêng rà toàn bộ kịch bản tiếng Việt sau khi dịch. Hiện chỉ chế độ API có lượt biên tập `edit_pass`.

### Hạn chế ban đầu
Một prompt dịch đang phải gánh cùng lúc quá nhiều nhiệm vụ (hiểu mạch bài + sửa lỗi ASR + giữ thuật ngữ + canh âm tiết + tạo bảng IPA), nên lời thoại đôi khi bị đều đều, an toàn hoặc hơi gãy mạch nối giữa hai câu liền kề.
- Ngoài ra, Giai đoạn 7 (`dub/prosody.py`) hiện chỉ đoán cảm xúc bằng cao độ F0 và độ to của audio gốc; nếu diễn giả nhấn mạnh hoặc nói mỉa mai bằng *giọng trầm*, hệ thống có thể phân loại nhầm thành `calm`.

### LLM sẽ cải thiện gì?
Thêm 1 lượt biên tập chuyên biệt sau khi dịch xong (trước TTS):
- Rà soát **liền mạch cột tiếng Việt** như một kịch bản thuyết trình thực thụ: làm mượt chỗ chuyển câu, đặt lại dấu phẩy `,` / gạch ngang `—` / dấu `?` `!` đúng nhịp lấy hơi.
- **Gắn nhãn sắc thái theo ngữ nghĩa** (`excited`, `calm`, `emphatic`, `sarcastic`, `question`) để phối hợp với F0/năng lượng gốc ở GĐ 7 khi chỉnh temperature và cao độ TTS.
- *Gợi ý cho chế độ `manual`:* Rất tiện nếu gửi làm **tin nhắn thứ 2 ngay trong cùng cuộc hội thoại ChatGPT/Claude** vì mô hình đã nắm sẵn toàn bộ ngữ cảnh video.

---

## 4. Tiền xử lý sửa lỗi ASR & gộp câu thông minh — *Hữu ích cho video công nghệ nhiều tên riêng mới*

### Trạng thái: chưa làm lượt LLM
- Đã có phần không dùng LLM: `asr_review.json` cùng nhận dạng lại các đoạn Whisper nghi ngờ; `segment.py` gộp mảnh cụt như `"So."`, `"Okay."`; mục **Kiểm tra lời gốc** trên Web để sửa tiếng Anh trước khi dịch; prompt dịch chỉ cho sửa lỗi nghe nhầm khi có căn cứ rõ.

### Hạn chế hiện tại
- Whisper đôi khi nghe nhầm các thuật ngữ/tên sản phẩm mới (ví dụ: `"GrokBot"` → `"DropBot"`, `"Claude.md"` → `"Cloud MD"`, `"dangerously-skip-permissions"` → `"dangerously skip remission"`).
- Thuật toán chia câu theo khoảng nghỉ đôi khi tách ra câu cụt 1 chữ (như `"So."` đứng lẻ 1 câu riêng dễ gây lỗi CER).

### LLM sẽ cải thiện gì?
- Chỉnh chính tả tên riêng/thuật ngữ và gợi ý gộp các mảnh câu cụt **trước bước `segment`/`translate`**, giúp cả phụ đề song ngữ EN–VI lẫn ranh giới câu sạch ngay từ đầu.
- **Lưu ý thực tế:** Nếu đang dùng `manual` (tự copy-paste) thì thêm 1 lượt nữa trước bước dịch sẽ hơi mất công; khâu này hợp nhất khi bật API (Gemini) hoặc LLM cục bộ (Ollama).

---

## Những khâu KHÔNG nên dùng LLM

- **Tách nhạc (Demucs), Phát hiện giọng nói (Silero VAD), Nhận dạng (Whisper), Đọc giọng (VieNeu):** Các mô hình âm thanh chuyên biệt chính xác và nhẹ hơn nhiều.
- **Căn mốc thời gian (Dynamic Timeline PAVA) & Tính chỉ số QC:** Đòi hỏi tính toán chính xác tới từng mili-giây (`0 ms` chồng lấn) — giữ nguyên thuật toán toán học hiện tại là tối ưu nhất.

---

## Lộ trình gợi ý khi bắt tay làm

1. **Đợt 1 (đã xong):** Làm **#1 (`publish-pack` có hỗ trợ LLM — chế độ cả `manual` copy-paste lẫn API)** và **#2 (nút 1-click trên Tab 2 Web UI để xuất prompt sửa nhanh các câu gắn cờ QC & dán lại kết quả)**.
2. **Đợt 2 (đang làm, đã có nhãn `delivery`):** Làm **#3 (Voice Director)** để tinh chỉnh nhịp thở và cảm xúc ngữ nghĩa kết hợp với GĐ 7.
