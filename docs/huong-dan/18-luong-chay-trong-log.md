# Bài 18. Luồng chạy trong log, từ lúc bấm nút tới khi có MP4

Bài trước: [17. Bảng thuật ngữ](17-thuat-ngu.md) · [Mục lục](README.md)

Bài này đi theo nhật ký của **một lần chạy thật**: video 16 phút, 181 câu, chạy ngày 17/12/2026 trên RTX 3050 4 GB, chế độ lồng tiếng, dịch thủ công. Sau mỗi đoạn log là giải thích: dòng đó nghĩa là gì, lúc đó máy đang làm gì, và file nào vừa xuất hiện.

Đường dẫn dài được viết gọn thành `...`. Vài dòng có câu chữ đã đổi từ lần chạy đó, và được ghi theo code hiện tại.

## 1. Xem log ở đâu

| Nơi | Dạng dòng | Có gì |
|---|---|---|
| Khung **Nhật ký** trên Web | `22:28:53 ▶ 1. tải video` | Dòng chính và thanh tiến trình. Chỉ giữ 400 dòng, hiện 180 dòng cuối |
| Cửa sổ PowerShell | `22:28:53 ▶ 1. tải video` | Như trên, không giới hạn số dòng |
| `work/<id>/run.log` | `2026-12-17 22:28:53,153 INFO ▶ 1. tải video` | **Đầy đủ nhất**: có ngày, mức độ, từng lệnh ffmpeg, dấu vết lỗi. Các lần chạy được ghi nối tiếp nhau |

Trên Web, mỗi lần thanh tiến trình nhích là thêm một dòng mới. Vì vậy những dòng đầu hay bị trôi mất. Muốn xem lại từ đầu, hãy mở `run.log`.

Các ký hiệu:

| Ký hiệu | Nghĩa |
|---|---|
| `▶ 3. nhận dạng` | Khâu bắt đầu chạy |
| `  xong asr sau 0:56` | Khâu chạy xong, mất 56 giây |
| `— 3. nhận dạng: đã có, bỏ qua` | Kết quả cũ còn dùng được |
| `Nhận dạng:  12%\|#1 ...` | Thanh tiến trình, không có giờ ở đầu dòng |

Trong `run.log`, chữ sau giờ là mức độ: `INFO` là bình thường, `WARNING` là có trục trặc nhưng đã xử lý, `ERROR` là dừng lại, `DEBUG` là chi tiết kỹ thuật. Web và PowerShell không hiện mức độ, nên cảnh báo trông giống dòng thường. Hãy đọc nội dung dòng.

## 2. Toàn cảnh

Với dịch thủ công, từ đầu tới cuối là **hai tác vụ** chạy máy, ở giữa là phần việc của bạn.

```
 BẤM "Tải và tạo prompt"
   │
   ├─ Tác vụ 1 (2 phút 55 giây)
   │    1. tải video ............ 0:29
   │    2. tách nhạc nền ........ 1:30
   │    3. nhận dạng ............ 0:56
   │    4. gom câu .............. 0:00
   │    xuất prompt
   ▼
 BẠN DỊCH: chép prompt ► ChatGPT ► dán JSON
   │
   ▼
 BẤM "Nhập & Xuất MP4"
   │
   ├─ Tác vụ 2 (6 phút 10 giây)
   │    khâu 1 đến 5 ............ bỏ qua
   │    6. đọc tiếng Việt ....... 3:59
   │    căn thời gian ........... 0:44
   │    7. trộn và xuất ......... 1:27
   ▼
 CÓ out/dubbed.mp4
```

Dịch bằng Gemini hoặc Ollama thì chỉ có **một** tác vụ chạy thẳng từ đầu tới cuối. Xem [mục 7](#7-khi-dịch-tự-động).

## 3. Tác vụ 1: từ lúc bấm nút tới khi có prompt

### 3.1. Ngay sau khi bấm

```
$ python -m dub export-translate https://www.youtube.com/watch?v=... --config ...\config.yaml --voice Hải Đăng --mode long_tieng
```

Dòng này chỉ có trên Web. Nó cho thấy nút bấm thật ra chạy lệnh gì. Trước khi dòng này hiện ra, Web đã kiểm tra:

- Link không trống và không bắt đầu bằng dấu `-`.
- Không có tác vụ nào khác đang chạy.

Web chạy lệnh trong một tiến trình riêng. Nhờ vậy khi tác vụ kết thúc, bộ nhớ card đồ họa được trả lại hết.

### 3.2. Mở dự án

```
22:28:53 Thư mục làm việc: ...\work\<id> | chế độ: long_tieng | TTS: vieneu | dịch: manual
```

Lúc này hệ thống đã đọc `config.yaml`, lấy mã video từ link, tạo thư mục `work/<id>/`, khóa thư mục đó, và lưu giọng cùng chế độ trộn bạn chọn vào `project.json`.

**Hãy nhìn kỹ dòng này.** Nếu chế độ trộn hoặc cách dịch không đúng ý bạn, dừng ngay bây giờ là rẻ nhất.

### 3.3. Khâu 1: tải video

```
22:28:53 ▶ 1. tải video
22:28:53 Tải từ YouTube: https://www.youtube.com/watch?v=...
22:29:20 Tách audio...
22:29:21 Đã tải: <tên video> (959 giây)
22:29:21   xong download sau 0:29
```

| Dòng | Máy đang làm gì |
|---|---|
| `Tải từ YouTube` | yt-dlp tải hình và tiếng. Trong lúc này có thể thấy dòng tiến trình của yt-dlp. Nếu là file trên máy, dòng này là `Dùng file trên máy` |
| `Tách audio...` | ffmpeg lấy âm thanh ra khỏi video |
| `Đã tải` | Tên và thời lượng. Nếu có thêm "có phụ đề tiếng Anh do người làm" thì khâu 3 sẽ bỏ qua Whisper |

File mới: `video.mp4`, `audio.wav`, `meta.json`, có thể thêm `subs_en.vtt`.

### 3.4. Khâu 2: tách nhạc nền

```
22:29:21 ▶ 2. tách nhạc nền
22:29:34 Tách giọng và giữ nhạc nền bằng Demucs htdemucs trên cuda (đoạn 7.0s)...
22:30:51 Đã tách nhạc nền: ...\stems\vocals.wav, ...\stems\no_vocals.wav
22:30:52   xong separate sau 1:30
```

- Giữa hai dòng đầu là **13 giây không có gì**. Máy đang nạp PyTorch, nạp Demucs và giải mã âm thanh.
- Chữ `trên cuda` nghĩa là chạy bằng card đồ họa. Nếu thấy `trên cpu`, khâu này sẽ lâu hơn nhiều.
- 77 giây tiếp theo là lúc tách thật, có thanh tiến trình.

Ở chế độ `thuyet_minh`, khâu này bị tắt nên **không có dòng nào**, kể cả dòng "bỏ qua".

File mới: hai file trong `stems/`.

### 3.5. Khâu 3: nhận dạng

```
22:30:52 ▶ 3. nhận dạng
22:30:57 Silero VAD: phát hiện 83 vùng thoại (tổng 897.1s giọng nói) từ vocals.wav.
22:30:57 Nạp Whisper large-v3-turbo (cuda, int8_float16)...
22:31:03 Đã nạp xong Whisper large-v3-turbo sau 6.5s.
22:31:03 Đang chạy Whisper nhận dạng giọng nói (vocals.wav)...
22:31:48 Nhận dạng xong: 59 đoạn, 2797 từ.
22:31:48   xong asr sau 0:56
```

| Dòng | Đọc thế nào |
|---|---|
| `Silero VAD` | 897 giây có tiếng nói trên tổng 959 giây, tức là diễn giả nói gần như liên tục. Số này quá nhỏ so với video thì nên xem lại `vocals.wav` |
| `(vocals.wav)` | Đang nghe trên giọng đã tách nhạc. Ở `thuyet_minh` thường là `audio.wav` |
| `59 đoạn, 2797 từ` | Đoạn là cách Whisper chia, chưa phải câu |

Nếu video có phụ đề do người làm, từ dòng `Nạp Whisper` trở đi được thay bằng một dòng:

```
Dùng phụ đề tiếng Anh có sẵn (subs_en.vtt), bỏ qua Whisper: 96 đoạn, 904 từ.
```

File mới: `vad.json`, `asr.json`.

### 3.6. Khâu 4: gom câu

```
22:31:48 ▶ 4. gom câu
22:31:48 Tạm loại 2 đoạn Whisper bất thường. Xem asr_review.json để kiểm tra.
22:31:48 Gom được 181 câu từ 2797 từ (có kết hợp Silero VAD).
22:31:48   xong segment sau 0:00
22:31:48 Dừng sau khâu segment theo --until.
```

- Dòng `Tạm loại` chỉ hiện khi có đoạn nghi Whisper bịa ra. Ở lần chạy gốc, tính năng này chưa có. Với code hiện tại, đúng video này bị loại 2 đoạn và còn 179 câu.
- `Gom được ... câu` là số câu bạn sẽ phải dịch.
- `Dừng sau khâu segment` là đúng kế hoạch, không phải lỗi. Tác vụ này chỉ cần tới đây.

File mới: `sentences.json`, `asr_review.json`.

### 3.7. Xuất prompt và kết thúc

```
22:31:48 Đã xuất prompt thủ công (181 câu, định dạng IPA cho VieNeu-TTS): ...\manual\prompt.txt
22:31:48 Bước tiếp theo:
22:31:48   1) Dán (hoặc đính kèm) ...\manual\prompt.txt vào ChatGPT.
22:31:48   2) Thay nội dung ...\manual\reply.txt bằng JSON trả về.
22:31:48   3) Chạy tiếp: python -m dub import-translate "https://..." --run
--- Kết thúc (mã 0) sau 175.8s ---
```

Dòng cuối chỉ có trên Web. **Mã 0 là thành công**, mã khác 0 là có lỗi hoặc bị dừng. Số giây ở hai dòng `Kết thúc` trong bài này chỉ để minh họa.

Trên Web, bạn không cần làm ba bước được in ra. Hãy mở tab **Dịch & IPA**, prompt đã nằm sẵn ở đó.

## 4. Phần của bạn: dịch và nhập

Trong lúc bạn dịch, log đứng yên vì không có tác vụ nào chạy.

Khi bạn bấm **Nhập & Xuất MP4**, việc nhập bản dịch diễn ra trước và **không ghi vào khung Nhật ký**. Kết quả hiện ở thông báo góc màn hình và khung cảnh báo dưới ô dán JSON. Thiếu câu thì tác vụ 2 không được khởi động.

Nếu bạn dùng dòng lệnh `import-translate`, bước nhập có in ra:

```
Đã nhập đủ 181 câu dịch -> ...\translated.json (xem nhanh: ...\out\vi_nhap.srt).
Đã lưu 15 phiên âm IPA tiếng Anh riêng cho video -> ...\phonemes.json.
4 câu quá ngắn (id 3, 9, 14, 20) và 1 câu quá dài (id 7) so với khung âm tiết.
Kiểm tra tự động (Python) phát hiện 2 cảnh báo:
```

File mới: `translated.json`, `terms.json`, `phonemes.json`, `out/vi_nhap.srt`, có thể thêm `manual/fix_length.txt`.

## 5. Tác vụ 2: từ bản dịch tới MP4

### 5.1. Lướt qua các khâu đã xong

```
22:35:40 Thư mục làm việc: ...\work\<id> | chế độ: long_tieng | TTS: vieneu | dịch: manual
22:35:40 — 1. tải video: đã có, bỏ qua
22:35:40 — 2. tách nhạc nền: đã có, bỏ qua
22:35:40 — 3. nhận dạng: đã có, bỏ qua
22:35:40 — 4. gom câu: đã có, bỏ qua
22:35:40 — 5b. dịch + biên tập: đã có, bỏ qua
```

Năm dòng này hiện gần như cùng lúc. Nếu một khâu bạn tưởng đã xong lại hiện `▶`, tức là đầu vào hoặc cấu hình của nó đã đổi. [Bài 05, mục 4](05-co-che-pipeline.md#4-đổi-cái-gì-thì-chạy-lại-cái-gì) giúp bạn tìm lý do.

### 5.2. Khâu 6: đọc tiếng Việt

```
22:35:40 ▶ 6. đọc tiếng Việt
22:35:47 Ngữ điệu gốc (GĐ 7): F0 chuẩn 112.4 Hz, năng lượng -24.6 dBFS (vocals.wav) | nhấn mạnh: 41, hỏi: 42, trầm: 27, thường: 71.
22:35:47 Đọc 181 câu (vieneu, 8 câu/lô)...
22:35:47 Nạp VieNeu-TTS v3turbo (device=auto, backend=auto, giọng=Hải Đăng)...
22:36:29 Đã nạp xong VieNeu-TTS v3turbo (backend=pytorch, 48000 Hz) sau 41.5s.
22:37:17 Cho Whisper nghe kiểm tra chất lượng 179 câu...
22:37:17 Nạp Whisper large-v3-turbo (cuda, int8_float16)...
22:37:23 Đã nạp xong Whisper large-v3-turbo sau 6.0s.
22:39:39 Whisper kiểm tra xong 179 câu sau 2:16 (CER trung bình 0.018, 0 câu vượt 0.35).
22:39:39 TTS xong: 181 câu, 771 giây tiếng Việt.
22:39:39   xong tts sau 3:59
```

| Dòng | Đọc thế nào |
|---|---|
| `Ngữ điệu gốc` | Đo cách diễn giả nói. F0 khoảng 112 Hz là giọng nam. Bốn con số cuối là số câu theo từng sắc thái |
| `Đọc 181 câu` | Số câu **thật sự phải đọc**. Lần chạy sau, số này chỉ còn là số câu bạn đã sửa |
| `giọng=Hải Đăng` | Kiểm tra lại giọng ở đây |
| `backend=pytorch` | Chạy bằng card đồ họa. `onnx` là chạy bằng CPU |
| Từ 22:36:29 đến 22:37:17 | Đọc 181 câu chỉ mất 49 giây, có thanh tiến trình "Đọc" |
| `179 câu` | Ít hơn 181 vì 2 câu quá ngắn (dưới 3 âm tiết) không cần nghe lại |
| `CER trung bình 0.018` | Giọng đọc gần như khớp hoàn toàn với chữ |
| `771 giây tiếng Việt` | Ngắn hơn 897 giây tiếng gốc, nên sẽ có chỗ phải kéo chậm hoặc để lặng |

Ở khâu này, lâu nhất là **Whisper nghe lại** (2 phút 16 giây), không phải đọc.

Có thể có thêm các dòng sau:

```
Đọc lại 4 câu nghi lỗi (lần 1)...
Câu 8 vẫn nghi lỗi sau khi đọc lại (CER 0.40): ...
Cảnh báo lệch giới tính giọng: diễn giả gốc giọng nữ (F0=215 Hz), nhưng đang chọn giọng nam 'Hải Đăng'. ...
```

Sau mỗi dòng `Đọc lại`, VieNeu và Whisper lần lượt được nạp lại, nên bạn sẽ thấy các dòng `Nạp` lặp lại. Đó là bình thường. Card 4 GB không giữ được cả hai mô hình cùng lúc.

File mới: `tts/0001.wav`…, `tts/index.json`, `prosody.json`.

### 5.3. Căn thời gian

```
22:39:39 ▶ căn thời gian
22:39:40 Tốc độ đọc dùng để tính: 4.71 âm tiết/giây
22:39:40 Khớp thời lượng: ngắn (<0.75): 15 | chậm nhẹ: 77 | vừa khung: 50 | lấn nghỉ: 8 | nhanh nhẹ: 14 | cần rút gọn: 17
22:39:40 32 câu lệch thời lượng ngoài [0.75, 1.15] ở chế độ thủ công (manual) -> đã xuất gợi ý chỉnh tại ...\retranslate_duration.txt.
22:40:15 Mốc cố định (GĐ 6): 19 chuyển cảnh từ video -> ghim 16/181 mốc anchor.
22:40:23 DSP hậu xử lý (tts_fit): xử lý 181 câu (0 từ cache) với 6 luồng sau 8.0s.
22:40:23 Đã dàn thêm khoảng nghỉ giữa câu tự nhiên cho 75 câu đọc ngắn hơn khung.
22:40:23 Căn thời gian xong. Tốc độ đọc trung bình x0.96, lớn nhất x1.45, độ trễ lớn nhất 1.01s. 2 câu cần xem lại trong align_log.txt.
22:40:23 QC tự động: đạt 169/181 câu (93.4%) | chồng lấn: 0 | ngoài tốc độ chuẩn: 2 | lệch mốc anchor max: 234ms | mượn thời gian: 54 câu | im lặng dư max: 1953ms.
Các câu gắn cờ kiểm tra thủ công (12 câu):
  - câu ... (R=0.64, x0.90): im lặng dư thừa 1162ms > 500ms | ...
22:40:23   xong align sau 0:44
```

| Dòng | Đọc thế nào |
|---|---|
| `Khớp thời lượng` | Sáu nhóm cộng lại đúng 181 câu. Hai nhóm cần lo là `ngắn` và `cần rút gọn` |
| `32 câu lệch thời lượng` | Chính là 15 câu ngắn cộng 17 câu dài |
| Từ 22:39:40 đến 22:40:15 | **35 giây im lặng.** ffmpeg đang xem cả video để tìm chuyển cảnh. Những lần sau dùng lại kết quả nên gần như tức thì |
| `ghim 16/181` | 16 câu bị giữ đúng giờ gốc, 165 câu còn lại được phép xê dịch |
| `lớn nhất x1.45` | Có câu phải đọc nhanh hết mức. Con số này vượt 1,15 là nên xem lại |
| `QC tự động` | Kết quả cuối. Danh sách câu lỗi bên dưới chỉ in 5 câu đầu |

Với code hiện tại, nếu có nghi ngờ về nội dung, bạn sẽ thấy thêm dòng `Đối chiếu nội dung · n cảnh báo` ngay dưới dòng QC.

File mới: `timeline.json`, `qc_report.json`, `anchors.json`, `align_log.txt`, thư mục `tts_fit/`.

### 5.4. Khâu 7: trộn và xuất

```
22:40:23 ▶ 7. trộn và xuất
22:40:23 Ghép giọng tiếng Việt...
22:41:07 Trộn âm thanh và xuất mp4 (lồng tiếng giữ nhạc nền)...
22:41:50 Xong: ...\out\dubbed.mp4
22:41:50   xong mix sau 1:27
22:41:50 Hoàn tất sau 6:10. Kết quả: ...\work\<id>\out
--- Kết thúc (mã 0) sau 372.4s ---
```

- Dòng `Ghép giọng` đứng yên **44 giây**. Việc ghép chỉ mất vài giây đầu. Phần còn lại là ghi phụ đề, cân nhạc nền, xuất `nhac_nen.m4a` và đo độ to của giọng.
- Dòng `Trộn âm thanh` thêm 43 giây nữa. Khâu này không có thanh tiến trình.
- Nếu video có nhạc rõ, dòng đó ghi thêm `tự động hạ nhạc khi nói`. Ở đây không có, vì video này chỉ có tiếng ồn phòng.

Riêng `run.log` có thêm hai dòng giải thích mức âm lượng:

```
DEBUG Nền phòng yếu (RMS=-38.3 dBFS < -34.0): đặt âm lượng 0.45, bỏ ducking tránh phập phồng.
DEBUG Loudnorm 2-pass tuyến tính: input_I=-23.32 LUFS, LRA=3.80 LU, offset=1.16 dB.
```

**`Hoàn tất sau ...` là dòng xác nhận mọi thứ đã xong.** Trên Web, trạng thái chuyển sang **Hoàn tất**, thư viện tự làm mới và video mới hiện ra ở tab Phòng thu.

File mới: `vi_voice.wav`, và trong `out/`: `dubbed.mp4`, `vi.srt`, `song_ngu.srt`, `en.srt`, `nhac_nen.m4a`.

## 6. Chạy lại sau khi sửa vài câu

Cùng video đó, sau khi sửa các câu trượt QC:

```
00:14:48 — 1. tải video: đã có, bỏ qua
...
00:14:48 ▶ 6. đọc tiếng Việt
00:14:53 Đọc 11 câu (vieneu, 8 câu/lô)...
00:15:39 Whisper kiểm tra xong 10 câu sau 0:08 (CER trung bình 0.027, 0 câu vượt 0.35).
00:15:40   xong tts sau 0:52
00:15:40 ▶ căn thời gian
00:15:41 DSP hậu xử lý (tts_fit): xử lý 13 câu (168 từ cache) với 6 luồng sau 0.7s.
00:15:41 QC tự động: đạt 179/181 câu (98.9%) | ...
00:15:41   xong align sau 0:01
00:16:54   xong mix sau 1:13
00:16:54 Hoàn tất sau 2:06.
```

| So sánh | Lần đầu | Lần sau |
|---|---:|---:|
| Số câu phải đọc | 181 | 11 |
| Đọc tiếng Việt | 3:59 | 0:52 |
| Căn thời gian | 0:44 | 0:01 |
| Trộn và xuất | 1:27 | 1:13 |
| **Tổng** | **6:10** | **2:06** |
| QC đạt | 93,4% | 98,9% |

Hai điều rút ra:

- 11 câu được đọc lại nhưng 13 câu được xử lý lại. Câu đứng cạnh cũng có thể phải dời giờ theo.
- Khâu trộn luôn làm lại cả video, nên dù sửa 1 câu hay 20 câu cũng mất chừng đó. Hãy gom các câu cần sửa rồi xuất một lần.

## 7. Khi dịch tự động

Bấm **Chạy toàn bộ** với Gemini hoặc Ollama thì không dừng sau khâu 4. Giữa khâu 4 và khâu 6 có thêm các dòng sau, lấy từ một video 76 câu:

```
▶ 5a. hồ sơ video
Lập hồ sơ video bằng Gemini gemini-3.5-flash-lite...
Gemini lỗi 503, thử lại sau 5 giây (lần 1/6)...
Hồ sơ: <giọng điệu> | xưng hô: {'speaker': 'mình', 'audience': 'các bạn'} | 18 thuật ngữ. Sửa ...\profile.json nếu cần rồi chạy lại.
▶ 5b. dịch + biên tập
Dịch 76 câu bằng Gemini gemini-3.5-flash-lite...
Dịch khối 1/2 (50 câu)...
Dịch khối 2/2 (26 câu)...
Biên tập khối 1/2 (50 câu)...
Biên tập khối 2/2 (26 câu)...
Dịch xong. Xem nhanh bản dịch ở ...\out\vi_nhap.srt; ...
```

Mỗi khối 50 câu đi qua hai lượt: dịch rồi biên tập. Dòng `thử lại` xuất hiện nhiều lần vẫn là bình thường, miễn là số lần chưa tới 6/6.

Ở khâu đọc và khâu căn giờ có thể có thêm:

```
Chỉnh độ dài trước TTS (shorten): 3 câu, ước lượng 4.80 âm tiết/giây.
Rút gọn 5 câu quá dài (vòng 1/3) bằng Gemini gemini-3.5-flash-lite...
Viết đầy đủ hơn cho 4 câu quá ngắn R<0.75 (vòng 1/3) bằng Gemini gemini-3.5-flash-lite...
```

Sau mỗi vòng chỉnh, các câu vừa đổi được đọc và nghe kiểm tra lại, nên bạn sẽ thấy các dòng của khâu 6 lặp lại **bên trong** khâu căn thời gian.

### Bấm "Chạy toàn bộ" khi đang dịch thủ công

```
▶ 5b. dịch + biên tập
Khâu translate lỗi: Chưa có bản dịch thủ công ở ...\translated.json.
  1) Xuất prompt: python -m dub export-translate "<id>" --clip
  2) Dán sang ChatGPT rồi dán JSON trả về vào ...\manual\reply.txt
  3) Nhập & chạy: python -m dub import-translate "<id>" --run
Sửa lỗi rồi chạy lại cùng lệnh; các khâu đã xong sẽ được bỏ qua. Chi tiết: ...\run.log
--- Kết thúc (mã 1) sau ... ---
```

Web hiện "Có lỗi", nhưng không có gì hỏng. Khâu 1 đến 4 đã xong, hệ thống chỉ đang chờ bản dịch. Vào tab **Dịch & IPA**, bấm **Tạo lại Prompt** rồi dịch như thường.

## 8. Log đứng yên: khi nào là bình thường

Đo từ lần chạy ở trên, video 16 phút:

| Đứng ở dòng | Lâu khoảng | Máy đang làm |
|---|---:|---|
| `Tải từ YouTube` | 28 giây | Tải, tùy tốc độ mạng |
| `▶ 2. tách nhạc nền` | 13 giây | Nạp PyTorch và Demucs |
| `▶ 3. nhận dạng` | 5 giây | Tìm vùng có tiếng nói |
| `▶ 6. đọc tiếng Việt` | 7 giây | Đo ngữ điệu giọng gốc |
| `Nạp VieNeu-TTS` | 19 đến 42 giây | Nạp mô hình đọc |
| `32 câu lệch thời lượng` | 35 giây | Tìm chuyển cảnh, chỉ ở lần đầu |
| `Ghép giọng tiếng Việt` | 36 đến 44 giây | Xuất nhạc nền, đo độ to |
| `Trộn âm thanh và xuất mp4` | 37 đến 43 giây | Đóng gói MP4 |

Video dài hơn thì các con số tăng theo. Riêng **lần chạy đầu tiên** sau khi cài, các dòng `Nạp` và `▶ 2` có thể đứng nhiều phút vì phải tải mô hình.

Nghi ngờ bị treo thì mở Task Manager. Còn thấy `python` hoặc `ffmpeg` dùng CPU, GPU hay mạng nghĩa là vẫn đang chạy.

## 9. Cảnh báo và lỗi hay gặp

### Vẫn chạy tiếp, không cần dừng

| Dòng | Nghĩa |
|---|---|
| `Gemini lỗi 503, thử lại sau ...` | Máy chủ Gemini bận, hệ thống tự chờ |
| `Thiếu n/m câu trong câu trả lời, hỏi lại phần thiếu...` | LLM bỏ sót, hệ thống tự hỏi lại |
| `VieNeu-TTS hết VRAM ở batch 8; tự chia đôi batch.` | Thiếu bộ nhớ card, tự đọc ít câu hơn mỗi lượt |
| `Hết VRAM ở đoạn 7.0s; thử lại trên GPU với đoạn 3.5s...` | Như trên, ở khâu tách nhạc |
| `Câu n vẫn nghi lỗi sau khi đọc lại` | Nên nghe lại câu này sau khi xong |
| `File dubbed.mp4 đang được mở ở trình phát video` | Bản mới nằm ở `dubbed_new.mp4` |

### Dừng lại

```
Khâu mix lỗi: <lý do>
Sửa lỗi rồi chạy lại cùng lệnh; các khâu đã xong sẽ được bỏ qua. Chi tiết: ...\run.log
--- Kết thúc (mã 1) sau ... ---
```

Dòng đầu cho biết khâu nào và vì sao. Dấu vết lỗi đầy đủ chỉ có trong `run.log`, ngay phía trên dòng `ERROR`. Cách sửa từng lỗi có ở [bài 15](15-xu-ly-su-co.md).

Khi bạn bấm **Dừng tác vụ** trên Web, log ghi `--- Đã gửi lệnh dừng (kèm tiến trình con) từ Web UI ---` rồi kết thúc với mã khác 0. Trạng thái "Có lỗi" lúc đó là do bạn chủ động dừng. Bấm chạy lại thì hệ thống tiếp tục từ khâu dở dang.

## 10. Lọc `run.log` cho dễ đọc

`run.log` có rất nhiều dòng lệnh ffmpeg. Bỏ chúng đi bằng lệnh sau:

```powershell
Get-Content "work\<id>\run.log" -Encoding UTF8 | Select-String -NotMatch "DEBUG ffmpeg"
```

Chỉ xem mốc bắt đầu và kết thúc từng khâu:

```powershell
Get-Content "work\<id>\run.log" -Encoding UTF8 | Select-String "▶|  xong |Hoàn tất"
```

Chỉ xem cảnh báo và lỗi:

```powershell
Get-Content "work\<id>\run.log" -Encoding UTF8 | Select-String -CaseSensitive " WARNING | ERROR "
```

Cần `-CaseSensitive`, vì nếu không thì mọi dòng ffmpeg có `-loglevel error` cũng lọt vào.

Theo dõi trực tiếp trong lúc chạy:

```powershell
Get-Content "work\<id>\run.log" -Encoding UTF8 -Wait -Tail 20
```

## Tự kiểm tra

1. Log hiện `Đọc 3 câu (vieneu, 3 câu/lô)...` trong khi video có 181 câu. Vì sao?
2. Log đứng ở `Ghép giọng tiếng Việt...` đã 40 giây. Có nên bấm dừng không?
3. Trên Web, bạn không tìm thấy dòng `▶ 1. tải video` trong khung Nhật ký. Nó đâu rồi?
4. Dòng `Khớp thời lượng` ghi `ngắn (<0.75): 60`. Nên nghĩ tới nguyên nhân nào?

<details><summary>Đáp án</summary>

1. Chỉ 3 câu thay đổi kể từ lần đọc trước, các câu khác dùng lại file cũ.
2. Không. Lúc đó máy đang xuất nhạc nền và đo độ to, với video 16 phút thì mất hơn 40 giây.
3. Khung Nhật ký chỉ giữ 400 dòng và mỗi lần thanh tiến trình nhích là một dòng. Mở `run.log` để xem đầy đủ.
4. Bản dịch quá ngắn so với nhịp nói của diễn giả. Nên sửa độ dài bản dịch trước khi lo chuyện khác.

</details>

Bài trước: [17. Bảng thuật ngữ](17-thuat-ngu.md) · [Mục lục](README.md)
