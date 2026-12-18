# Bài 07. Dịch

Bài trước: [06. Tải, tách, nhận dạng, gom câu](06-tai-tach-nhan-dang.md) · [Mục lục](README.md) · Bài sau: [08. Đọc tiếng Việt](08-doc-tieng-viet.md)

Học xong bài này, bạn hiểu vì sao prompt đòi số âm tiết, hệ thống kiểm tra bản dịch thế nào, và dùng được cả ba cách dịch. Code: [`dub/translate.py`](../../dub/translate.py), [`dub/llm.py`](../../dub/llm.py), [`dub/fidelity.py`](../../dub/fidelity.py), [`dub/sync.py`](../../dub/sync.py).

## 1. Dịch để lồng tiếng khác dịch để đọc

| | Dịch để đọc | Dịch để lồng tiếng |
|---|---|---|
| Văn phong | Văn viết | Văn nói |
| Độ dài | Thoải mái | Phải đọc vừa khung giờ |
| Câu dài ngắn | Tùy ý | Một câu gốc ứng với đúng một câu dịch |
| Thuật ngữ | Có thể chú thích | Phải nghe là hiểu ngay |

Thứ tự ưu tiên được ghi trong prompt: (1) đúng nội dung, (2) đúng mức độ chắc chắn, (3) tự nhiên, (4) vừa độ dài. Độ dài đứng cuối là có chủ ý. Đừng hy sinh nghĩa chỉ để khớp số âm tiết.

## 2. Ngân sách âm tiết

Đây là ý tưởng quan trọng nhất của bài. Tiếng Việt mỗi tiếng là một âm tiết, và giọng đọc có tốc độ khá đều. Vì thế, từ số giây ta tính được câu nên dài bao nhiêu âm tiết.

### Công thức

```
khung   = giờ kết thúc − giờ bắt đầu của câu gốc
cửa sổ  = khung + phần được lấn sang khoảng lặng phía sau (tối đa 0,30 giây)

max     = làm tròn xuống( cửa sổ × tốc độ đọc × 1,05 )
target  = khung × tốc độ đọc × 0,92
min     = số nhỏ nhất trong: khung × tốc độ đọc × 0,85
                             số từ tiếng Anh × 1,45
                             max − 2
```

Câu ngắn hơn 2 giây hoặc có từ 3 từ trở xuống dùng mức tối thiểu khác, khoảng 0,9 âm tiết cho mỗi từ tiếng Anh, để không bị ép độn chữ.

### Ví dụ tính bằng hàm thật

Tốc độ đọc 4,7 âm tiết mỗi giây:

| Câu | Khung | Cửa sổ | min | target | max |
|---|---:|---:|---:|---:|---:|
| 1 | 4,0 s | 4,20 s | 16 | 17 | 20 |
| 2 | 2,0 s | 2,045 s | 7 | 9 | 10 |
| 3 | 4,0 s | 4,30 s | 16 | 17 | 21 |
| 4 | 3,0 s | 3,30 s | 12 | 13 | 16 |

Hãy tự tính câu 4: max là 3,3 × 4,7 × 1,05 = 16,28, làm tròn xuống thành 16. Target là 3 × 4,7 × 0,92 = 12,97, thành 13.

Cửa sổ của câu 2 chỉ hơn khung một chút vì câu 3 bắt đầu ngay sau đó, gần như không có khoảng lặng để lấn.

### Khi diễn giả ngừng giữa câu

Nếu có `vad.json`, hàm `with_pauses()` đo khoảng lặng thật **bên trong** và **cuối** câu gốc, rồi trừ khỏi khung. Ví dụ khung 5 giây nhưng diễn giả im lặng 1 giây ở giữa thì lời dịch chỉ cần lấp 4 giây. Phần trừ không quá 35% khung.

### Tốc độ đọc lấy từ đâu

1. `align.syllables_per_second` trong cấu hình, nếu bạn đặt.
2. Trung vị tốc độ đo được từ các video trước dùng **cùng giọng và cùng chế độ đọc**, mỗi video phải có ít nhất 10 câu đo được.
3. Mặc định 4,7.

Vì vậy từ video thứ hai trở đi, ước lượng sát giọng bạn chọn hơn. Sau khi đọc xong, khâu căn thời gian đo lại tốc độ trên âm thanh thật.

## 3. Dịch thủ công, nhìn từ bên trong

### Prompt gồm những gì

Mẫu nằm ở [`prompts/manual_translate.md`](../../prompts/manual_translate.md). Các phần trong `{...}` được điền tự động:

| Phần | Nội dung |
|---|---|
| `{title}`, `{channel}` | Từ `meta.json`. Giúp model đoán đúng chủ đề và tên riêng |
| `{style_profile}` | Phong cách và cách xưng hô |
| `{glossary}` | Thuật ngữ, **chỉ khi bạn chọn một chủ đề** |
| `{output_format}` | Định dạng JSON và cách viết IPA |
| `{sentences}` | Mỗi dòng một câu JSON, kèm ngân sách âm tiết |

Điều dễ nhầm: `glossary.csv` **không** được đưa vào prompt thủ công nếu bạn không chọn `--topic`. Mặc định, model tự chọn cách dịch thuật ngữ và khai báo lại trong khóa `terms`. Khi có chủ đề, hệ thống chỉ gửi những thuật ngữ thật sự xuất hiện trong lời thoại.

### Phong cách

Chọn bằng `--style`, bằng ô chọn trên web, hoặc khóa `translate.style.preset`:

| Preset | Dùng cho | Người nói xưng |
|---|---|---|
| `auto` | Để model tự nhận diện | Tự chọn |
| `technical_explainer` | Giải thích kỹ thuật nhanh, dí dỏm | mình |
| `tutorial` | Hướng dẫn từng bước | mình |
| `ted_talk` | Diễn thuyết truyền cảm | tôi |
| `podcast` | Trò chuyện | mình, hoặc theo vai |
| `lecture` | Bài giảng | tôi |
| `interview` | Phỏng vấn | Theo từng vai |
| `conference_talk` | Hội nghị công nghệ | tôi, chúng tôi |

### Đọc câu trả lời

Bộ đọc JSON được viết để chịu được câu trả lời lộn xộn:

- Bỏ dấu rào của khối code và chữ thừa.
- Nhận nhiều khối JSON dán nối nhau. Câu trùng `id` thì bản sau thắng.
- Nhận cả dạng cũ chỉ là một mảng `[{"id": 1, "vi": "..."}]`.

### Kiểm tra sau khi nhập

Hàm `validate_translation()` kiểm tra các điều máy đếm giỏi hơn người:

| Nhóm | Ví dụ bị bắt |
|---|---|
| `id` | Trùng, lạ, câu dịch trống |
| Thuật ngữ | Đã chọn dịch *queue* là "hàng đợi" nhưng vẫn để sót *queue* |
| Số nhiều tiếng Anh | "các APIs", "nhiều servers" |
| Định dạng | Có `**đậm**`, emoji, hoặc cả câu nằm trong ngoặc kép |
| Văn phong | Trộn "mình" với "tôi", mở đầu bằng "Nó", ba câu liền mở đầu giống nhau |
| Đếm âm tiết | Số model tự khai lệch từ 4 trở lên |
| IPA | Có ký tự không hợp lệ |
| Nội dung | Xem mục 6 |

Các kiểm tra này chỉ cảnh báo, không tự sửa và không chặn. Nhóm xưng hô hay báo nhầm, vì nó đếm cả "chính mình" và coi "chúng tôi" (công ty của diễn giả) là trộn xưng hô.

### Hai trường hợp dán `reply.txt`

| Tình huống | Làm gì với `reply.txt` |
|---|---|
| Model bỏ sót câu, hoặc bạn sửa độ dài | **Dán nối** xuống cuối |
| Bạn đã đổi lời gốc, hệ thống yêu cầu dịch bổ sung | **Thay** toàn bộ bằng câu trả lời mới |

Ở trường hợp thứ hai, câu trả lời cũ thuộc về lời gốc cũ. Hệ thống nhớ mã băm của nó trong `manual/source.json` và từ chối nhập lại, với thông báo "Lời gốc đã thay đổi".

## 4. Giữ câu gốc và bản dịch khớp nhau

Giả sử bạn chia lại câu, câu 12 cũ thành câu 11 mới. Ghép theo số thứ tự sẽ lệch hết từ đó trở đi. `match_translations()` ghép theo **nguyên văn tiếng Anh**:

| Tình huống | Kết quả |
|---|---|
| Câu gốc y hệt và chỉ xuất hiện một lần | Giữ bản dịch, kể cả khi đổi số thứ tự hoặc mốc giờ |
| Câu gốc lặp lại nhiều lần | Chỉ giữ khi mốc giờ cũng trùng |
| Câu gốc đã đổi | Phải dịch lại |

Bản dịch đang dùng không bị thay cho tới khi đã đủ mọi câu.

## 5. Dịch tự động bằng Gemini hoặc Ollama

```powershell
.venv\Scripts\python -m dub "<link>" --provider gemini
```

### Các bước

1. **Lập hồ sơ** (khâu `profile`). LLM đọc toàn bộ lời thoại và trả về tóm tắt, giọng điệu, xưng hô, thuật ngữ. Kết quả ở `profile.json`. Dừng ở đây bằng `--until profile` để sửa trước khi dịch.
2. **Dịch theo khối.** Mỗi lần gửi 50 câu, kèm 5 câu trước đã dịch và 2 câu sau chưa dịch để giữ mạch.
3. **Biên tập.** Một lượt LLM nữa rà lại câu cứng, câu lặp (`translate.edit_pass`). Nếu bản biên tập làm phát sinh cảnh báo nội dung, bản dịch đầu được giữ.

### Khi LLM trả lời thiếu

`ask_items()` hỏi lại riêng phần thiếu, tối đa 3 vòng. Vẫn thiếu thì chia đôi phần còn lại và hỏi tiếp. Chỉ khi một câu đơn lẻ cũng không dịch được thì khâu mới báo lỗi. Những câu đã dịch nằm trong `translate_cache.json`, nên chạy lại không tốn lượt gọi cho chúng.

### Khi vượt hạn mức

Gói miễn phí của Gemini giới hạn số yêu cầu mỗi phút. `requests_per_minute: 8` giãn các yêu cầu ra. Gặp lỗi 429 hoặc lỗi máy chủ, hệ thống chờ rồi thử lại, thời gian chờ tăng gấp đôi sau mỗi lần, tối đa 6 lần.

### Tự chỉnh độ dài

Chỉ có ở chế độ tự động. LLM được nhờ rút gọn câu quá dài hoặc diễn đạt đầy đủ hơn câu quá ngắn, ở hai thời điểm:

- **Trước khi đọc**, dựa trên ước lượng (`align.pre_shorten`, `align.pre_expand`).
- **Sau khi đọc**, dựa trên thời lượng thật, tối đa 3 vòng (`align.qc_retries`).

Bản chỉnh được ghi vào `shortened.json`. `translated.json` giữ nguyên. Giọng đọc và phụ đề tiếng Việt dùng bản chỉnh. Nếu sau đó bạn sửa câu trong `translated.json`, bản chỉnh cũ tự mất hiệu lực.

Ở chế độ thủ công, việc tương đương là bạn tự dán `fix_length.txt` (trước khi đọc) và chạy `fix-qc` (sau khi đọc).

## 6. Đối chiếu nội dung

`fidelity.check()` so câu Anh với câu Việt bằng quy tắc, không dùng AI. Nó tìm những chi tiết dễ rơi mất:

| Loại | Câu gốc | Bản dịch | Kết quả thật của hàm |
|---|---|---|---|
| `certainty` | It may take 5 minutes. | Việc này mất 5 phút. | kiểm tra mức độ chắc chắn (may) |
| `negation` | Do not delete the file. | Hãy xóa tệp đó. | có thể mất phủ định (not) |
| `number` | It costs $20 million. | Nó tốn 20 triệu đô. | Không cảnh báo, số liệu khớp |
| `technical` | Run git push now. | Giờ chạy git push. | Không cảnh báo, lệnh còn nguyên |

Còn hai loại nữa là `condition` (điều kiện) và `unit` (đơn vị).

**Nó hay báo nhầm.** *"If we look at the chart"* bị coi là câu điều kiện. *"2x cheaper"* dịch đúng thành "rẻ bằng một nửa" vẫn bị hỏi về số 2x. Vì vậy:

- Với **bạn**, nó chỉ là cảnh báo.
- Với **bản sửa tự động của LLM**, nó là chốt chặn. Bản mới làm phát sinh cảnh báo mới thì bị bỏ, bản cũ được giữ. Hàm đó là `introduces_error()`.

## 7. Glossary và thuật ngữ

File CSV có ba cột:

```csv
en,vi,doc_la
container,container,cơn tây nơ
deep learning,học sâu,
```

| Cột | Ý nghĩa |
|---|---|
| `en` | Thuật ngữ gốc |
| `vi` | Cách viết trong bản dịch và phụ đề |
| `doc_la` | Cách đọc phiên âm kiểu Việt. Với cấu hình mặc định, cột này **không có tác dụng** (xem [bài 08](08-doc-tieng-viet.md#5-hai-cách-sửa-phát-âm-đừng-nhầm)) |

Thứ tự ưu tiên: `glossary.csv` trước, rồi tới `glossaries/<chủ đề>.csv`. Dùng nhiều chủ đề bằng dấu phẩy: `--topic tech,science`.

Sau khi dịch xong một video có nhiều thuật ngữ hay, lưu lại cho các video sau:

```powershell
.venv\Scripts\python -m dub save-terms "<id>" --topic tech
```

## 8. Nhãn ngữ điệu

Mỗi câu có thể kèm `delivery`, cho biết nên đọc với sắc thái nào:

`explain`, `emphatic`, `question`, `rhetorical`, `transition`, `continuation`, `excited`, `calm`, `humorous`, `sarcastic`, `neutral`

Nhãn lạ bị bỏ qua. Không có nhãn thì hệ thống tự suy từ dấu câu và từ mở đầu. Ví dụ câu kết thúc bằng dấu phẩy được hiểu là `continuation`, câu mở đầu bằng "Tiếp theo" là `transition`. [Bài 09](09-can-thoi-gian.md#7-ngữ-điệu-gđ-7) giải thích nhãn ảnh hưởng tới giọng đọc ra sao.

## Tự kiểm tra

1. Câu gốc dài 3 giây, được lấn thêm 0,3 giây, tốc độ đọc 5 âm tiết mỗi giây. Tính `max`.
2. Bạn thêm "agent → tác tử" vào `glossary.csv` rồi xuất prompt thủ công, nhưng prompt không nhắc gì tới nó. Vì sao?
3. LLM rút gọn câu "có thể mất 5 phút" thành "mất 5 phút". Hệ thống làm gì?
4. Bạn chia lại câu, câu 40 cũ giờ là câu 38, chữ không đổi. Có phải dịch lại không?

<details><summary>Đáp án</summary>

1. 3,3 × 5 × 1,05 = 17,3, làm tròn xuống thành 17.
2. Bạn chưa chọn chủ đề. Không có `--topic` thì prompt thủ công không kèm glossary.
3. Nếu câu gốc có *may* hoặc *might*, bản rút gọn làm phát sinh cảnh báo mới nên bị bỏ.
4. Không, vì ghép theo nguyên văn. Ngoại lệ: nếu câu đó xuất hiện nhiều lần trong video thì mốc giờ cũng phải trùng.

</details>

Bài trước: [06. Tải, tách, nhận dạng, gom câu](06-tai-tach-nhan-dang.md) · [Mục lục](README.md) · Bài sau: [08. Đọc tiếng Việt](08-doc-tieng-viet.md)
