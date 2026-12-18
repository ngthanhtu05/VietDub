# Bài 06. Tải, tách, nhận dạng, gom câu

Bài trước: [05. Cơ chế pipeline](05-co-che-pipeline.md) · [Mục lục](README.md) · Bài sau: [07. Dịch](07-dich-thuat.md)

Học xong bài này, bạn hiểu danh sách câu tiếng Anh và mốc giờ từ đâu mà có, và biết sửa khi chúng sai. Bốn khâu này quyết định nền móng: nếu câu gốc sai hoặc lệch giờ, mọi khâu sau đều sai theo.

## 1. Khâu `download`

Code: [`dub/download.py`](../../dub/download.py)

### Nhận diện nguồn

Hàm `video_id()` biến nguồn bạn đưa vào thành tên thư mục trong `work/`:

| Bạn đưa vào | `<id>` |
|---|---|
| `https://www.youtube.com/watch?v=dQw4w9WgXcQ` | `dQw4w9WgXcQ` |
| `https://youtu.be/dQw4w9WgXcQ` | `dQw4w9WgXcQ` |
| `dQw4w9WgXcQ` | `dQw4w9WgXcQ` |
| `D:\phim\Bai giang 1.mp4` | `Bai_giang_1` |

Ba dạng đầu cho cùng một dự án, nên đổi cách gọi không làm tải lại.

### Làm gì

1. Tải video, ưu tiên mã hóa H.264 và độ cao không quá 1080, để MP4 mở được trên mọi trình phát.
2. Tải phụ đề tiếng Anh **do người làm**, nếu có, vào `subs_en.vtt`. Phụ đề tự động của YouTube không được lấy.
3. Tách âm thanh ra `audio.wav`, stereo, 44,1 kHz.
4. Ghi `meta.json`: tiêu đề, kênh, link, mô tả, thời lượng.

Với file trên máy, hệ thống chép sang `video.mp4` mà không mã hóa lại. Nếu định dạng không cho phép chép thẳng, nó mới mã hóa lại và việc này lâu hơn.

Video cần đăng nhập mới xem được thì đặt `download.cookies_from_browser: chrome`.

## 2. Khâu `separate`

Code: [`dub/separate.py`](../../dub/separate.py). Chỉ chạy ở chế độ `long_tieng`.

Demucs tách âm thanh thành nhiều phần. VietDub giữ phần giọng người vào `stems/vocals.wav`, và gộp mọi thứ còn lại vào `stems/no_vocals.wav`.

`vocals.wav` được dùng ở nhiều nơi phía sau: nhận dạng lời nói, phát hiện đoạn có tiếng nói, và phân tích ngữ điệu. `no_vocals.wav` trở thành nhạc nền của video lồng tiếng.

**Khi hết bộ nhớ card đồ họa:** Demucs xử lý âm thanh theo từng đoạn (`separate.segment`, mặc định 7 giây). Nếu thiếu bộ nhớ, hệ thống tự thử lại với đoạn ngắn bằng một nửa, vẫn thiếu thì chuyển sang CPU.

## 3. Khâu `asr`

Code: [`dub/asr.py`](../../dub/asr.py), [`dub/vad.py`](../../dub/vad.py)

**ASR** (automatic speech recognition) là nhận dạng giọng nói thành chữ. Khâu này chạy theo thứ tự sau.

### Bước 1. Tìm vùng có tiếng nói

Silero VAD nghe toàn bộ âm thanh và trả về danh sách các khoảng có người nói, ghi vào `vad.json`:

```json
{"speech_segments": [{"start": 0.31, "end": 4.02}, {"start": 4.55, "end": 6.48}]}
```

Whisper giỏi nghe chữ nhưng hay sai mốc giờ. VAD không biết người ta nói gì nhưng biết rất chính xác lúc nào có tiếng. Hệ thống kết hợp cả hai.

### Bước 2. Dùng phụ đề có sẵn nếu được

Nếu có `subs_en.vtt` do người làm, hệ thống dùng luôn và bỏ qua Whisper. Phụ đề chỉ có mốc giờ theo từng dòng, nên mốc của từng từ được chia theo độ dài chữ.

Phụ đề quá ít lời thì bị bỏ qua: dưới 15 từ với video từ 2 phút trở lên, hoặc dưới 3 từ với video ngắn hơn. Tắt hẳn tính năng này bằng `asr.use_human_subtitles: false`.

### Bước 3. Whisper nhận dạng

Whisper nghe `vocals.wav` nếu có, không thì nghe `audio.wav`. Nó được cho trước một **câu mồi** (initial prompt) ghép từ ba phần: tiêu đề video, tối đa 20 thuật ngữ trong glossary, và một câu mẫu có đủ dấu câu. Câu mồi giúp Whisper viết đúng tên riêng và không quên đặt dấu chấm.

Kết quả là từng từ kèm mốc giờ và độ tin cậy `p` từ 0 đến 1.

### Bước 4. Chỉnh mép câu theo VAD

Nếu mép của một đoạn Whisper cách mép vùng có tiếng nói không quá 0,25 giây, hệ thống dời nó về khớp với VAD (`asr.vad.snap_max_shift`).

### Bước 5. Soát đoạn đáng ngờ

Whisper có tật **bịa lời** (hallucination), hay gặp nhất ở đoạn im lặng, có nhạc, hoặc cuối video. Hàm `suspect_segments()` tìm các dấu hiệu:

| Dấu hiệu | Điều kiện trong code |
|---|---|
| Dày từ | Từ 3 từ trở lên mà trung bình nhanh hơn 9 từ mỗi giây |
| Mốc từ trùng | Ít nhất một nửa số từ dài không quá 0,015 giây |
| Lặp | Giống hệt đoạn ngay trước hoặc ngay sau, cách chưa tới 2 giây |
| Ngoài vùng thoại | Không giao với vùng nào mà VAD tìm thấy |
| Độ tin cậy thấp | Trung bình `p` dưới 0,45 |

Một đoạn bị coi là đáng ngờ khi dày từ, hoặc khi nằm ngoài vùng thoại mà còn lặp hay có độ tin cậy thấp. Tối đa 8 đoạn đáng ngờ được cắt riêng ra và nhận dạng lại. Kết quả mới chỉ được nhận khi hợp lý hơn: nằm trong khoảng giờ cho phép, tốc độ bình thường, độ tin cậy từ 0,7.

**Ví dụ từ thực tế.** Một video kết thúc bằng câu cảm ơn, sau đó là tiếng vỗ tay. Whisper tự thêm hai câu chào tạm biệt giống hệt nhau, mỗi câu 5 từ chỉ dài khoảng 0,15 giây. Cả hai đều bị đánh dấu "dày từ, mốc từ trùng, lặp".

## 4. Khâu `segment`

Code: [`dub/segment.py`](../../dub/segment.py)

Khâu này lấy dòng từ liên tục và chia thành câu. Câu cần trọn ý để dịch hay, nhưng không quá dài để còn căn giờ được.

### Bước 1. Loại đoạn bịa

Đoạn đáng ngờ được **cách ly** (bỏ khỏi danh sách câu) khi vừa dày từ, vừa có mốc từ trùng, lại thêm một trong các dấu hiệu: lặp, độ tin cậy thấp, ngoài vùng thoại, hoặc có từ 6 từ trở lên. Mọi quyết định được ghi vào `asr_review.json`:

| Mục | Nghĩa |
|---|---|
| `quarantined` | Đã bỏ |
| `recovered` | Đã thay bằng kết quả nhận dạng lại |
| `warnings` | Đáng ngờ nhưng vẫn giữ |
| `uncertain_terms` | Từ viết hoa mà Whisper không chắc |

Đoạn bị bỏ vẫn còn nguyên trong `asr.json`. Muốn giữ tất cả, đặt `segment.review_asr: false`.

### Bước 2. Cắt thành câu

Cắt sau một từ khi gặp một trong hai điều kiện:

- Từ đó kết thúc câu.
- Khoảng lặng sau nó từ 0,85 giây trở lên (`segment.max_pause`).

Nhận biết "kết thúc câu" không chỉ là nhìn dấu chấm:

| Từ | Hết câu? | Vì sao |
|---|---|---|
| `done.` | Có | Dấu chấm bình thường |
| `why?` | Có | Dấu hỏi |
| `Dr.` | Không | Có trong danh sách viết tắt |
| `U.S.` | Không | Chữ cái xen dấu chấm |
| `wait...` | Không | Whisper dùng `...` cho chỗ ngập ngừng |

### Bước 3. Chia câu quá dài

Câu dài hơn 13,5 giây hoặc hơn 45 từ được cắt đôi, lặp lại tới khi đạt. Vị trí cắt được chọn theo thứ tự ưu tiên:

1. Ở dấu phẩy hoặc dấu tương tự, gần giữa câu nhất.
2. Ở khoảng lặng dài nhất mà VAD thấy, từ 0,22 giây.
3. Ở khoảng trống dài nhất giữa hai từ, từ 0,3 giây.
4. Trước từ nối như *and*, *but*, *because*.
5. Ở khoảng trống nhỏ hơn, từ 0,15 giây.
6. Gần giữa nhất.

Hệ thống tránh cắt ngay sau mạo từ, giới từ hay trợ động từ, để không tạo ra câu kết thúc bằng *"the"* hoặc *"of"*.

### Bước 4. Gộp mảnh vụn

Mảnh quá ngắn đọc lên rất cụt, nên được gộp vào câu bên cạnh. Ví dụ từ đệm *"So."*, *"Okay."* được gộp vào câu sau nếu hai câu đủ gần. Câu kết thúc bằng `?` hoặc `!` không bị gộp, vì chúng mang cảm xúc riêng.

### Kết quả

Đây là kết quả thật của hàm `build_sentences()` với chuỗi từ *"So. Today we build a small server. It runs on your laptop [nghỉ 1 giây] and it is free."*:

```json
{"id": 1, "start": 0.0,  "end": 2.06, "text": "So. Today we build a small server.", "pause_after": 0.43, "pause_type": "sentence"}
{"id": 2, "start": 2.49, "end": 3.85, "text": "It runs on your laptop",             "pause_after": 1.03, "pause_type": "topic_shift"}
{"id": 3, "start": 4.88, "end": 5.92, "text": "and it is free.",                    "pause_after": 0.0,  "pause_type": "sentence"}
```

Hãy để ý:

- *"So."* đã được gộp vào câu 1.
- Câu 2 bị cắt dù không có dấu chấm, vì sau đó là khoảng lặng 1 giây.
- `pause_type` phân loại khoảng nghỉ. Khâu căn thời gian dùng nó để biết chỗ nào là chuyển ý.

### Các loại khoảng nghỉ

| `pause_type` | Khi nào | Nghỉ mục tiêu |
|---|---|---|
| `clause` | Không có dấu câu, nghỉ ngắn | 0,08 đến 0,15 giây |
| `comma` | Sau dấu phẩy và tương tự | 0,15 đến 0,30 giây |
| `sentence` | Sau dấu chấm, hỏi, than | 0,30 đến 0,60 giây |
| `topic_shift` | Nghỉ từ 0,55 giây sau dấu chấm, hoặc từ 0,85 giây ở chỗ khác | Theo video gốc |

## 5. Sửa khi câu gốc sai

| Vấn đề | Cách xử lý |
|---|---|
| Vài từ nghe nhầm | Web, **Kiểm tra lời gốc**. Giữ nguyên mốc giờ và chỉ dịch lại câu đã sửa |
| Tên riêng sai ở nhiều chỗ | Thêm tên vào `glossary.csv`, rồi `--redo asr segment --until segment` |
| Whisper bịa câu cuối, dự án cũ | `--redo segment --until segment` để áp dụng bộ lọc |
| Câu bị cắt quá vụn | Tăng `segment.max_pause` |
| Câu quá dài, khó căn giờ | Giảm `segment.max_duration` |
| Whisper lặp một câu liên tục | `asr.condition_on_previous_text: false` |
| Bộ lọc bỏ nhầm lời thật | Xem `asr_review.json`, đặt `segment.review_asr: false` |

Sau khi chia lại câu, bản dịch của những câu không đổi được giữ lại. Phần còn thiếu nằm trong `manual/missing.txt`.

## Tự kiểm tra

1. VAD và Whisper khác nhau thế nào? Vì sao cần cả hai?
2. Một đoạn có 5 từ, dài 0,15 giây. Nó có bị coi là "dày từ" không?
3. Vì sao đoạn bị cách ly vẫn được giữ trong `asr.json`?
4. Câu *"It runs on your laptop"* không có dấu chấm mà vẫn bị cắt. Vì sao?

<details><summary>Đáp án</summary>

1. Whisper biết nội dung, VAD biết chính xác lúc nào có tiếng. VAD giúp chỉnh mép câu và phát hiện lời bịa.
2. Có. 5 từ trong 0,15 giây là khoảng 33 từ mỗi giây, vượt xa ngưỡng 9.
3. Để khôi phục được nếu bộ lọc nhầm, không phải nhận dạng lại từ đầu.
4. Vì khoảng lặng sau nó dài 1 giây, vượt `max_pause` là 0,85 giây.

</details>

Bài trước: [05. Cơ chế pipeline](05-co-che-pipeline.md) · [Mục lục](README.md) · Bài sau: [07. Dịch](07-dich-thuat.md)
