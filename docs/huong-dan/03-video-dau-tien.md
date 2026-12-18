# Bài 03. Lồng tiếng video đầu tiên

Bài trước: [02. Cài đặt](02-cai-dat.md) · [Mục lục](README.md) · Bài sau: [04. Giao diện Web](04-giao-dien-web.md)

Học xong bài này, bạn tự đi hết một vòng: từ link YouTube tới file MP4, rồi sửa một câu và xuất lại. Bài dùng dòng lệnh để bạn thấy rõ từng bước. Nếu thích bấm chuột, hãy đọc lướt bài này rồi làm theo [bài 04](04-giao-dien-web.md).

## Trước khi bắt đầu

Chọn một video phù hợp để học:

- Dài dưới 5 phút. Bạn sẽ thấy kết quả sớm và dễ kiểm tra hết các câu.
- Một người nói, tiếng Anh rõ, ít nói chồng lên nhau.
- Có nội dung bạn hiểu, để nhận ra chỗ dịch sai.

Tránh chọn phỏng vấn hoặc podcast cho lần đầu. Hệ thống chỉ dùng một giọng cho cả video.

Thời gian máy chạy thật, đo từ nhật ký trên RTX 3050 4 GB:

| Khâu | Video 2 phút 22 giây | Video 5 phút 9 giây | Video 16 phút |
|---|---:|---:|---:|
| Tải | 0:11 | 0:14 | 0:29 |
| Tách nhạc | 0:26 | 0:33 | 1:30 |
| Nhận dạng | 0:16 | 0:26 | 0:56 |
| Gom câu | dưới 1 giây | dưới 1 giây | dưới 1 giây |
| *(bạn dịch qua ChatGPT)* | | | |
| Đọc tiếng Việt | 1:01 | 1:30 | 3:59 |
| Căn thời gian | 0:04 | 0:07 | 0:44 |
| Trộn, xuất MP4 | 0:13 | 0:30 | 1:27 |

## Bước 1. Tải video và tạo prompt dịch

```powershell
.venv\Scripts\python -m dub export-translate "https://www.youtube.com/watch?v=..." --clip
```

Luôn đặt link trong dấu ngoặc kép, vì ký tự `&` trong link có nghĩa đặc biệt với PowerShell.

Lệnh này chạy bốn khâu đầu rồi dừng lại:

```
▶ 1. tải video
  xong download sau 0:11
▶ 2. tách nhạc nền
  xong separate sau 0:26
▶ 3. nhận dạng
  xong asr sau 0:16
▶ 4. gom câu
Gom được 23 câu từ 412 từ (có kết hợp Silero VAD).
  xong segment sau 0:00
Dừng sau khâu segment theo --until.
Đã xuất prompt thủ công (23 câu, định dạng IPA cho VieNeu-TTS): ...\manual\prompt.txt (đã copy vào clipboard!)
```

Cách đọc nhật ký:

| Dòng | Nghĩa |
|---|---|
| `▶ 3. nhận dạng` | Khâu này bắt đầu chạy |
| `xong asr sau 0:16` | Khâu này chạy xong, mất 16 giây |
| `— 3. nhận dạng: đã có, bỏ qua` | Kết quả cũ vẫn dùng được nên không chạy lại |

`--clip` sao chép sẵn prompt vào bộ nhớ tạm. Prompt cũng nằm trong `work/<id>/manual/prompt.txt`.

**Nên làm ngay:** mở `work/<id>/sentences.json` và đọc lướt vài câu tiếng Anh. Nếu tên riêng bị nghe sai, sửa bây giờ rẻ hơn nhiều so với sửa sau khi đã dịch. Cách sửa dễ nhất là mục **Kiểm tra lời gốc** trên giao diện web.

## Bước 2. Dịch bằng ChatGPT hoặc Claude

1. Mở ChatGPT hoặc Claude, tạo cuộc trò chuyện mới.
2. Dán prompt. Nếu prompt quá dài, hãy đính kèm file `prompt.txt`.
3. Chờ model trả về một khối JSON.

Khối JSON trông như sau:

```json
{
  "terms": [
    {"en": "queue", "vi": "hàng đợi"}
  ],
  "phonemes": {
    "RabbitMQ": "ɹˈæbɪt ˈɛm kjˈuː"
  },
  "sentences": [
    {"id": 1, "syl": 12, "vi": "Hôm nay mình sẽ cùng các bạn dựng một máy chủ web."},
    {"id": 2, "syl": 8, "vi": "Nó chạy ngay trên laptop của bạn.", "delivery": "explain"}
  ]
}
```

| Khóa | Ý nghĩa | Bắt buộc |
|---|---|---|
| `sentences` | Bản dịch từng câu | Có |
| `terms` | Các thuật ngữ model đã chọn, để dùng nhất quán | Không |
| `phonemes` | Cách phát âm các từ hiếm | Không |
| `syl` | Số âm tiết model tự đếm. Hệ thống tự đếm lại, số này chỉ để đối chiếu | Không |
| `delivery` | Nhãn ngữ điệu: hỏi, nhấn mạnh, nối câu... | Không |

## Bước 3. Dán câu trả lời vào dự án

Mở `work/<id>/manual/reply.txt`, dán toàn bộ câu trả lời vào, rồi lưu. Không cần dọn dẹp: hệ thống tự bỏ dấu rào của khối code (ba dấu backtick) và phần chữ thừa xung quanh.

## Bước 4. Nhập bản dịch

Lần đầu, hãy nhập **không kèm `--run`** để xem cảnh báo trước khi đọc:

```powershell
.venv\Scripts\python -m dub import-translate "<id>"
```

Có ba tình huống.

### Tình huống A. Thiếu câu

```
Thiếu 3/23 câu trong reply (id: 21, 22, 23).
Đã xuất riêng các câu thiếu vào: ...\manual\missing.txt
```

Model hay bỏ sót khi câu trả lời dài. Cách xử lý:

1. Dán nội dung `missing.txt` vào **cùng cuộc trò chuyện**.
2. Dán câu trả lời mới **nối xuống cuối** `reply.txt`. Không xóa phần cũ.
3. Chạy lại lệnh nhập.

Khi một câu xuất hiện hai lần trong `reply.txt`, bản nằm sau được dùng.

### Tình huống B. Đủ câu nhưng lệch độ dài

```
4 câu quá ngắn (id 3, 9, 14, 20) và 1 câu quá dài (id 7) so với khung âm tiết.
```

Hệ thống đã viết sẵn một prompt ngắn ở `manual/fix_length.txt`. Dán nó vào cùng cuộc trò chuyện, nối câu trả lời vào cuối `reply.txt`, rồi nhập lại. Bước này không bắt buộc, nhưng bỏ qua thì các câu ngắn dễ để lại khoảng im lặng trong video.

### Tình huống C. Có cảnh báo tự động

```
Kiểm tra tự động (Python) phát hiện 2 cảnh báo:
  - 1 chi tiết cần đối chiếu với bản gốc · #12 có thể mất phủ định (not)
  - 1 cảnh báo văn phong/liền mạch (vd ID 5: mở đầu câu bằng 'Nó'/'Chúng')
```

Đây là gợi ý để bạn xem lại, không phải lỗi chặn đường. Nhiều cảnh báo là báo nhầm. Hãy đọc câu được nêu rồi tự quyết định.

Bạn có thể đọc nhanh cả bản dịch trong `work/<id>/out/vi_nhap.srt`.

## Bước 5. Chạy tới khi có MP4

```powershell
.venv\Scripts\python -m dub "<id>"
```

Bốn khâu đầu được bỏ qua, ba khâu sau chạy. Từ lần sau, bạn có thể gộp bước 4 và 5 bằng `import-translate "<id>" --run`.

Vài dòng nhật ký đáng để ý:

```
Đọc 23 câu (vieneu, 8 câu/lô)...
Cho Whisper nghe kiểm tra chất lượng 23 câu...
Whisper kiểm tra xong 23 câu sau 0:21 (CER trung bình 0.009, 0 câu vượt 0.35).
Mốc cố định (GĐ 6): 5 chuyển cảnh từ video -> ghim 6/23 mốc anchor.
QC tự động: đạt 23/23 câu (100.0%) | chồng lấn: 0 | ...
Hoàn tất sau 1:18. Kết quả: ...\work\<id>\out
```

## Bước 6. Xem kết quả

Mở `work/<id>/out/dubbed.mp4`. Nên dùng VLC hoặc mpv để chuyển được giữa các track:

- **Âm thanh:** track 1 là tiếng Việt, track 2 là tiếng gốc.
- **Phụ đề:** track 1 là tiếng Việt, track 2 là song ngữ.

Hãy **nghe** chứ đừng chỉ nhìn con số QC. Danh sách cần nghe:

- [ ] Câu đầu và câu cuối. Whisper hay bịa thêm lời ở đoạn kết có nhạc hoặc vỗ tay.
- [ ] Các tên riêng và từ viết tắt.
- [ ] Chỗ diễn giả nói nhanh nhất và chậm nhất.
- [ ] Có câu nào bị lặp từ, đọc vấp không.
- [ ] Nhạc nền có lấn giọng không.

Xem bảng QC chi tiết:

```powershell
.venv\Scripts\python -m dub qc-report "<id>" --all
```

## Bước 7. Sửa một câu và xuất lại

Giả sử câu 12 nghe chưa ổn.

1. Mở `work/<id>/translated.json`, tìm `"id": 12`, sửa trường `"vi"`. Chỉ sửa trường này (và `"delivery"` nếu muốn). Đừng đụng `id`, `start`, `end`, `en`.
2. Chạy lại đúng lệnh cũ:
   ```powershell
   .venv\Scripts\python -m dub "<id>"
   ```

Nhật ký cho thấy hệ thống chỉ làm phần cần thiết:

```
— 1. tải video: đã có, bỏ qua
— 2. tách nhạc nền: đã có, bỏ qua
— 3. nhận dạng: đã có, bỏ qua
— 4. gom câu: đã có, bỏ qua
— 5b. dịch + biên tập: đã có, bỏ qua
▶ 6. đọc tiếng Việt
Đọc 1 câu (vieneu)...
▶ căn thời gian
DSP hậu xử lý (tts_fit): xử lý 1 câu (22 từ cache) với 1 luồng sau 0.4s.
▶ 7. trộn và xuất
```

Chỉ câu 12 được đọc lại. Đây là điểm mạnh lớn nhất của hệ thống, và [bài 05](05-co-che-pipeline.md) giải thích cách nó hoạt động.

## Những lỗi người mới hay gặp

| Lỗi | Vì sao | Cách tránh |
|---|---|---|
| Chạy hai video cùng lúc | Card 4 GB không đủ bộ nhớ cho hai tiến trình | Chạy lần lượt |
| Mở `dubbed.mp4` trong lúc xuất lại | Windows khóa file đang mở, bản mới phải lưu thành `dubbed_new.mp4` | Đóng trình phát trước khi xuất |
| Xóa phần cũ trong `reply.txt` khi dán `missing.txt` | Các câu đã dịch bị mất, hệ thống lại báo thiếu | Luôn dán nối xuống cuối |
| Sửa `sentences.json` bằng tay sau khi dịch | Câu gốc đổi làm bản dịch cũ của câu đó mất hiệu lực | Sửa trên web, mục Kiểm tra lời gốc |
| Video 100% QC nhưng nghe vẫn kỳ | QC đo thời gian và phát âm, không đo độ hay | Luôn nghe lại |

Riêng dòng thứ ba có một ngoại lệ: khi bạn đã **sửa lời gốc** và hệ thống yêu cầu dịch bổ sung, hãy **thay** nội dung `reply.txt` bằng câu trả lời mới. Bài 07 nói rõ hai trường hợp này.

## Tự kiểm tra

1. Vì sao nên chạy `import-translate` không kèm `--run` ở lần đầu?
2. Trong `reply.txt`, câu 5 xuất hiện hai lần với hai bản dịch. Bản nào được dùng?
3. Bạn sửa một câu trong `translated.json`. Những khâu nào chạy lại?
4. `dubbed.mp4` vẫn là bản cũ, nhưng có thêm file `dubbed_new.mp4`. Chuyện gì đã xảy ra?

<details><summary>Đáp án</summary>

1. Để xem câu thiếu, câu lệch độ dài và cảnh báo trước khi tốn thời gian đọc.
2. Bản nằm sau.
3. `tts` (chỉ đọc lại câu đó), `align` và `mix`.
4. Lúc xuất, `dubbed.mp4` đang mở trong trình phát nên không ghi đè được. Đóng trình phát rồi đổi tên file, hoặc xuất lại.

</details>

Bài trước: [02. Cài đặt](02-cai-dat.md) · [Mục lục](README.md) · Bài sau: [04. Giao diện Web](04-giao-dien-web.md)
