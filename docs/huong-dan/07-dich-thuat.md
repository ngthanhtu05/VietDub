# Bài 07. Dịch

Bài trước: [06. Tải, tách, nhận dạng, gom câu](06-tai-tach-nhan-dang.md) · [Mục lục](README.md) · Bài sau: [08. Đọc tiếng Việt](08-doc-tieng-viet.md)

Học xong bài này, bạn hiểu vì sao prompt đòi số âm tiết, hệ thống kiểm tra bản dịch thế nào và cách sửa riêng các câu lệch thời lượng. Code: [`dub/translate.py`](../../dub/translate.py), [`dub/fidelity.py`](../../dub/fidelity.py), [`dub/sync.py`](../../dub/sync.py).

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
sec     = thời lượng nói đã trừ phần nghỉ được VAD xác nhận
target  = sec × tốc độ đọc × 0,92
min     = số nhỏ nhất trong: sec × tốc độ đọc × 0,85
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
| `{output_format}` | Định dạng JSON và cách viết IPA |
| `{sentences}` | Mỗi dòng một câu JSON, kèm ngân sách âm tiết |

Python dò cảnh trước khi dịch và lưu các cụm câu, vị trí nghỉ cùng ngân sách âm tiết trong `timing_plan.json`. Prompt sử dụng ngữ cảnh đã duyệt ở lượt ① nếu có. Khi dịch bổ sung, câu trước và sau giúp giữ cách xưng hô. Chỉ trả các ID cần bổ sung.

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
| Số nhiều tiếng Anh | "các APIs", "nhiều servers" |
| Định dạng | Có `**đậm**`, emoji, hoặc cả câu nằm trong ngoặc kép |
| Văn phong | Trộn "mình" với "tôi", mở đầu bằng "Nó", ba câu liền mở đầu giống nhau |
| Đếm âm tiết | Số model tự khai lệch từ 4 trở lên |
| IPA | Có ký tự không hợp lệ |
| Nội dung | Xem mục 6 |

ID lạ, trùng trong cùng khối, câu trống hoặc sai phiên bản nguồn sẽ chặn nhập. Những cảnh báo ngôn ngữ và thời lượng chỉ để xem lại.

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

## 5. Sửa độ dài câu

`manual/fix_length.txt` chỉ dự báo thời lượng. Sau khi căn giờ, `manual/retranslate_duration.txt` và `manual/qc_fix_prompt.txt` dùng chung danh sách câu cần biên tập với số đo WAV thực tế.
Trong tab **Lời thoại & QC**, tạo prompt sửa các câu bị gắn cờ, dán kết quả từ LLM và kiểm tra lại trước khi xuất MP4.
Bạn cũng có thể dùng [lệnh `fix-qc`](12-tra-cuu-lenh.md#fix-qc).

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

Hãy đối chiếu với câu gốc và tự quyết định có sửa hay không. VietDub không tự viết lại lời dịch.

## 7. Chỉnh lời dịch và cách đọc

Khi cùng một từ có nhiều nghĩa, LLM có thể chọn cách dịch khác nhau theo từng câu. Chẳng hạn, *agent* có thể là “tác tử” trong video về AI và “đại lý” trong video về bảo hiểm.

Nếu nghĩa chưa đúng, sửa câu tiếng Việt trong **Lời thoại & QC**. Nếu phụ đề đã đúng nhưng giọng đọc phát âm sai, chỉnh IPA theo [bài 08](08-doc-tieng-viet.md). Cách đọc riêng của video này không ảnh hưởng đến lựa chọn từ ngữ của video khác.

## 8. Nhãn ngữ điệu

Mỗi câu có thể kèm `delivery`, cho biết nên đọc với sắc thái nào:

`explain`, `emphatic`, `question`, `rhetorical`, `transition`, `continuation`, `excited`, `calm`, `humorous`, `sarcastic`, `neutral`

Nhãn lạ bị bỏ qua. Không có nhãn thì hệ thống tự suy từ dấu câu và từ mở đầu. Ví dụ câu kết thúc bằng dấu phẩy được hiểu là `continuation`, câu mở đầu bằng "Tiếp theo" là `transition`. [Bài 09](09-can-thoi-gian.md#7-ngữ-điệu-gđ-7) giải thích nhãn ảnh hưởng tới giọng đọc ra sao.

## Tự kiểm tra

1. Câu gốc dài 3 giây, được lấn thêm 0,3 giây, tốc độ đọc 5 âm tiết mỗi giây. Tính `max`.
2. Phụ đề ghi đúng tên sản phẩm nhưng giọng đọc phát âm sai. Bạn sửa ở đâu?
3. LLM rút gọn câu "có thể mất 5 phút" thành "mất 5 phút". Hệ thống làm gì?
4. Bạn chia lại câu, câu 40 cũ giờ là câu 38, chữ không đổi. Có phải dịch lại không?

<details><summary>Đáp án</summary>

1. 3,3 × 5 × 1,05 = 17,3, làm tròn xuống thành 17.
2. Chỉnh IPA trong bảng phát âm của video để giữ nguyên phụ đề.
3. Nếu câu gốc có *may* hoặc *might*, hệ thống có thể cảnh báo mất sắc thái phỏng đoán. Hãy kiểm tra lại câu đó.
4. Không, vì ghép theo nguyên văn. Ngoại lệ: nếu câu đó xuất hiện nhiều lần trong video thì mốc giờ cũng phải trùng.

</details>

Bài trước: [06. Tải, tách, nhận dạng, gom câu](06-tai-tach-nhan-dang.md) · [Mục lục](README.md) · Bài sau: [08. Đọc tiếng Việt](08-doc-tieng-viet.md)
