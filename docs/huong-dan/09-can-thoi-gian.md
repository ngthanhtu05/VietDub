# Bài 09. Căn thời gian

Bài trước: [08. Đọc tiếng Việt](08-doc-tieng-viet.md) · [Mục lục](README.md) · Bài sau: [10. Kiểm soát chất lượng](10-kiem-soat-chat-luong.md)

Học xong bài này, bạn giải thích được vì sao một câu phát sớm 0,28 giây, vì sao câu khác bị đọc nhanh, và biết chỉnh khóa nào. Đây là bài khó nhất. Hãy đọc chậm và tự tính theo ví dụ.

Code: [`dub/align.py`](../../dub/align.py), [`dub/timeline.py`](../../dub/timeline.py), [`dub/prosody.py`](../../dub/prosody.py).

## 1. Bài toán

Ta có danh sách câu gốc với giờ bắt đầu và kết thúc, cùng các file giọng Việt dài ngắn khác nhau. Cần quyết định cho từng câu: **phát lúc nào** và **nhanh chậm bao nhiêu**, sao cho:

- Không câu nào chồng lên câu nào.
- Lời nói khớp với hình ảnh.
- Giọng nghe tự nhiên, càng gần tốc độ gốc của giọng đọc càng tốt.

### Ví dụ dùng xuyên suốt bài

Video dài 18 giây, có 4 câu. Có một lần chuyển cảnh ở giây 12,4.

| Câu | Giờ gốc | Khung | Giọng Việt dài |
|---|---|---:|---:|
| 1 | 0,0 đến 4,0 | 4,0 s | 3,6 s |
| 2 | 4,5 đến 6,5 | 2,0 s | 2,6 s |
| 3 | 6,8 đến 10,8 | 4,0 s | 2,8 s |
| 4 | 12,5 đến 15,5 | 3,0 s | 4,2 s |

## 2. Bước một: phân loại từng câu

**R** là thời lượng giọng Việt chia cho khung gốc. **Cửa sổ** là khung cộng phần được lấn sang khoảng lặng phía sau, tối đa 0,30 giây (`align.max_spill`).

`classify()` xét từ trên xuống và dừng ở dòng đầu tiên đúng:

| Loại | Điều kiện | Ý nghĩa |
|---|---|---|
| `expand` | R dưới 0,75 và khung từ 2 giây | Quá ngắn, nên dịch đầy đủ hơn |
| `slow` | R dưới 0,90 và khung từ 2 giây | Hơi ngắn |
| `fit` | Vừa khung | Để nguyên |
| `spill` | Vừa cửa sổ | Lấn nhẹ sang khoảng lặng |
| `speed` | Vừa cửa sổ nếu đọc nhanh tối đa 1,15 lần | Tua nhẹ |
| `shorten` | Còn lại | Quá dài, nên rút gọn |

Áp dụng cho ví dụ:

| Câu | R | Cửa sổ | Loại |
|---|---:|---:|---|
| 1 | 0,90 | 4,20 s | `fit` |
| 2 | 1,30 | 2,045 s | `shorten` |
| 3 | 0,70 | 4,30 s | `expand` |
| 4 | 1,40 | 3,30 s | `shorten` |

Kiểm tra câu 2: cửa sổ 2,045 giây, đọc nhanh 1,15 lần thì chứa được 2,35 giây. Giọng dài 2,6 giây nên vẫn không vừa.

### Sau khi phân loại

- **Dịch tự động:** LLM viết lại các câu `expand` và `shorten`, hệ thống đọc lại và phân loại lại, tối đa 3 vòng.
- **Dịch thủ công:** hệ thống không tự viết lại được. Nó ghi danh sách vào `manual/retranslate_duration.txt`, rồi cố gắng xếp giờ với những gì đang có.

Phần còn lại của bài dùng trường hợp thủ công.

## 3. Cách xếp đơn giản

Cách cơ bản là hàm `place()`: mỗi câu bắt đầu đúng giờ gốc, dài quá thì tua nhanh. Kết quả với ví dụ:

| Câu | Bắt đầu | Tốc độ |
|---|---:|---:|
| 1 | 0,000 | 1,00 |
| 2 | 4,500 | **1,15** |
| 3 | 7,016 | 0,90 |
| 4 | 12,500 | 1,15 |

Câu 2 bị tua nhanh hết mức, trong khi ngay trước nó câu 1 đọc xong sớm và để trống 0,9 giây. Phí quá. Đó là lý do có GĐ 6.

## 4. Mượn thời gian (GĐ 6)

Bật bằng `align.dynamic_timeline: true` (mặc định). Ý tưởng: câu dài có thể **mượn** khoảng trống của câu bên cạnh, miễn là không phá những mốc quan trọng.

### Mốc cố định (anchor)

Có những thời điểm người xem sẽ nhận ra ngay nếu lời bị lệch. Câu ở đó bị **ghim** đúng giờ gốc. `find_anchors()` ghim một câu khi:

- Là câu đầu tiên của video.
- Trước nó có khoảng nghỉ từ 1,2 giây, hoặc câu trước được đánh dấu `topic_shift`.
- Có chuyển cảnh hoặc chuyển slide sát đầu câu, từ 0,35 giây trước lúc câu trước kết thúc đến 0,65 giây sau lúc câu này bắt đầu.
- Đổi người nói, nếu dữ liệu có trường `speaker`.

Chuyển cảnh được ffmpeg tìm bằng cách so các khung hình. Nếu video ít biến động, như slide nền tối, hệ thống tự hạ ngưỡng để không bỏ sót.

Trong ví dụ, câu 1 và câu 4 bị ghim. Chúng chia video thành hai **khối**: {1, 2, 3} và {4}. Các câu chỉ được mượn giờ trong cùng một khối.

### Tính tay khối {1, 2, 3}

**a. Khoảng nghỉ bắt buộc.** Giữa hai câu phải có khoảng nghỉ tối thiểu, tính từ dấu câu và khoảng nghỉ gốc. Ở đây sau câu 1 là 0,30 giây, sau câu 2 là 0,255 giây.

**b. Nếu đọc liền một mạch** từ giây 0, các câu sẽ bắt đầu ở:

```
câu 1:  0
câu 2:  3,6 + 0,30          = 3,9
câu 3:  3,9 + 2,6 + 0,255   = 6,755
```

**c. Mỗi câu muốn lùi lại bao nhiêu** để về đúng giờ gốc?

```
câu 2:  4,5 − 3,9    = 0,600
câu 3:  6,8 − 6,755  = 0,045
```

Câu 2 muốn lùi 0,6 giây. Câu 3 chỉ muốn lùi 0,045 giây. Nhưng câu 2 lùi bao nhiêu thì câu 3 phải lùi ít nhất bấy nhiêu, nếu không hai câu sẽ chồng nhau. Hai mong muốn này mâu thuẫn.

**d. Chia đều thiệt hại.** Thuật toán gộp hai câu lại và cho cả hai lùi bằng trung bình:

```
(0,600 + 0,045) / 2 = 0,3225

câu 2 bắt đầu:  3,9   + 0,3225 = 4,223    sớm hơn gốc 0,277 giây
câu 3 bắt đầu:  6,755 + 0,3225 = 7,077    trễ hơn gốc 0,277 giây
```

Cả hai câu chỉ lệch chưa tới 0,3 giây, khó nhận ra, và **câu 2 được đọc ở tốc độ tự nhiên**.

Thuật toán gộp và lấy trung bình này tên là **PAVA** (pool adjacent violators algorithm). Nó tìm cách xếp có tổng bình phương độ lệch nhỏ nhất mà vẫn giữ đúng thứ tự. Mỗi câu không được lệch quá 1,2 giây (`align.max_borrow_sec`).

### Kết quả của `dynamic_place()`

| Câu | Bắt đầu | Tốc độ | Ghi chú |
|---|---:|---:|---|
| 1 | 0,000 | 1,00 | anchor |
| 2 | 4,223 | 1,00 | mượn sớm 0,28 s |
| 3 | 7,077 | 0,90 | mượn trễ 0,28 s, kéo chậm nhẹ |
| 4 | 12,500 | **1,27** | anchor, phải đọc nhanh, quá trần |

Câu 4 nằm một mình trong khối. Không có ai để mượn, lại không được lấn quá 0,30 giây sau giờ gốc. Nó phải nhét 4,2 giây vào 3,3 giây, tức 1,27 lần. Mức này vượt trần 1,15 nên QC sẽ gắn cờ. Cách sửa đúng là dịch câu 4 ngắn lại.

## 5. Các mức tốc độ

| Khóa | Mặc định | Ý nghĩa |
|---|---:|---|
| `align.min_atempo` | 0,90 | Kéo chậm tối đa tới mức này, với câu ngắn hơn 90% khung |
| `align.max_speed` | 1,15 | Trần tua nhanh bình thường |
| `align.hard_max_speed` | 1,45 | Trần khẩn cấp, chỉ dùng khi không còn cách nào. Luôn bị QC gắn cờ |
| `align.max_drift` | 1,0 s | Khối sau được phép bắt đầu trễ tối đa bao nhiêu |

Khi cả khối quá dài, hệ thống tăng tốc theo ba bước: trước tiên chỉ những câu dài hơn khung của chính nó, rồi tới cả khối, cuối cùng mới dùng trần khẩn cấp.

## 6. Xử lý âm thanh từng câu

Sau khi có lịch, mỗi file giọng được xử lý và lưu vào `tts_fit/`:

```
tts/0003.wav
   │  đổi tốc độ và cao độ bằng ffmpeg rubberband, rồi chỉnh đường âm lượng
   ▼
0003.prosody.wav
   │  cắt phần dư vài mili-giây nếu chạm câu sau
   ▼
0003.fit.wav      (chỉ có khi cần cắt)
   │  chèn thêm khoảng nghỉ vào chỗ ngắt giữa câu
   ▼
0003.paused.wav   (chỉ có khi cần)
```

Nếu tắt ngữ điệu, bước đầu dùng `atempo` và tạo `0003.atempo.wav`. File cuối cùng được dùng ghi ở trường `file` của `timeline.json`. Các câu được xử lý song song bằng 6 luồng.

### Chèn khoảng nghỉ giữa câu

Khi giọng Việt đọc xong sớm, dồn hết khoảng lặng vào cuối câu nghe rất hụt. `extend_internal_pauses()` tìm các chỗ lặng tự nhiên trong file giọng, thường ở dấu phẩy, và nới chúng ra:

- Mỗi chỗ thêm tối đa 0,26 giây, cả câu tối đa 0,85 giây.
- Không chỗ nghỉ nào dài quá 0,55 giây.
- Chỉ làm với câu có khung từ 2,5 giây, không bị tua nhanh, và còn trống từ 0,20 giây.

Vì vậy đặt dấu phẩy đúng chỗ trong bản dịch không chỉ giúp đọc hay hơn mà còn giúp căn giờ.

## 7. Ngữ điệu (GĐ 7)

Giọng máy đọc đều đều nghe chán. GĐ 7 đo cách diễn giả gốc nói rồi chuyển một phần sang giọng Việt.

### Đo gì từ giọng gốc

| Đặc trưng | Ý nghĩa |
|---|---|
| Năng lượng | Câu này to hay nhỏ hơn mức trung vị của video |
| Cao độ (F0) | Cao hay trầm hơn mức trung vị, tính bằng bán cung |
| Đường năng lượng | To nhỏ ở đầu, giữa, cuối câu |
| Độ dốc cuối câu | Lên giọng hay xuống giọng |

Từ đó mỗi câu được xếp vào một sắc thái:

| Sắc thái | Điều kiện, xét từ trên xuống |
|---|---|
| `excited` | Kết thúc bằng `!`, hoặc to hơn 1,5 dB, hoặc cao hơn 1,8 bán cung |
| `question` | Kết thúc bằng `?`, hoặc cuối câu lên giọng từ 1,2 bán cung |
| `calm` | Nhỏ hơn 1,5 dB và ít lên xuống |
| `neutral` | Còn lại |

### Chuyển gì sang giọng Việt

| Phần | Cách làm | Giới hạn |
|---|---|---|
| Độ biểu cảm | Chỉnh `temperature` khi đọc | 0,55 đến 0,88 |
| Cao độ | Dịch cả câu lên hoặc xuống, lấy 35% độ lệch gốc | ±1,5 bán cung |
| Âm lượng câu | Lấy 60% độ lệch gốc | ±3,5 dB |
| Đường âm lượng | Nhấn nhẹ đầu, giữa, cuối câu | ±1,5 dB |

Cao độ chỉ được dịch **cả câu**, không uốn theo từng chữ. Tiếng Việt có thanh điệu: uốn cao độ từng chữ có thể biến "ma" thành "má".

### Nhãn `delivery` làm gì

Nhãn từ bản dịch cộng thêm một chút điều chỉnh. Ví dụ `emphatic` tăng nhiệt độ 0,065, cao độ 0,35 bán cung, âm lượng 0,85 dB. `calm` thì giảm cả ba.

Với câu `continuation` (ý còn nối sang câu sau), hệ thống kéo cao độ và âm lượng hai câu lại gần nhau 18%, để nghe liền mạch. Việc này không xảy ra khi đổi người nói, qua mốc chuyển ý, hoặc khi hai câu cách nhau hơn 0,45 giây.

## 8. Nên chỉnh gì

| Bạn nghe thấy | Thử |
|---|---|
| Nhiều câu bị tua nhanh | Dịch gọn hơn. Nếu video ít chuyển cảnh, tăng nhẹ `max_borrow_sec` |
| Nhiều câu lê thê | Tăng `min_atempo` lên 0,95, hoặc đặt 1.0 để tắt kéo chậm. Đồng thời dịch đầy đủ hơn |
| Lời lệch với slide | Giảm `scene_threshold` để bắt nhiều chuyển cảnh hơn |
| Quá nhiều câu bị ghim, không mượn giờ được | Tăng `scene_threshold` hoặc `anchor_pause` |
| Giọng lên xuống kỳ cục | Giảm `prosody.pitch_strength`, hoặc đặt `prosody.transfer_pitch: false` |
| Muốn so sánh có và không có ngữ điệu | `prosody.enabled: false`. Nhiệt độ đổi nên nhiều câu sẽ đọc lại |

Chỉnh xong chỉ cần chạy lại video. Khâu `align` tự nhận ra cấu hình đã đổi.

## Tự kiểm tra

1. Câu gốc dài 5 giây, giọng Việt dài 4,2 giây. R bằng bao nhiêu, thuộc loại nào?
2. Vì sao câu 4 trong ví dụ không mượn được khoảng trống sau câu 3?
3. Hai câu liền nhau muốn lùi 0,8 giây và 0,2 giây. PAVA cho mỗi câu lùi bao nhiêu?
4. Vì sao cao độ chỉ được dịch cả câu?

<details><summary>Đáp án</summary>

1. R = 0,84, thuộc `slow` vì dưới 0,90 mà không dưới 0,75.
2. Câu 4 là anchor do có chuyển cảnh ngay trước nó. Anchor không được bắt đầu sớm hơn giờ gốc, và các khối không mượn giờ của nhau.
3. Câu trước muốn lùi nhiều hơn câu sau nên phải gộp: (0,8 + 0,2) / 2 = 0,5 giây cho cả hai.
4. Để không làm biến dạng thanh điệu tiếng Việt.

</details>

Bài trước: [08. Đọc tiếng Việt](08-doc-tieng-viet.md) · [Mục lục](README.md) · Bài sau: [10. Kiểm soát chất lượng](10-kiem-soat-chat-luong.md)
