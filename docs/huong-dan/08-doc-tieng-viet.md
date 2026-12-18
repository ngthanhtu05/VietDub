# Bài 08. Đọc tiếng Việt

Bài trước: [07. Dịch](07-dich-thuat.md) · [Mục lục](README.md) · Bài sau: [09. Căn thời gian](09-can-thoi-gian.md)

Học xong bài này, bạn hiểu chữ biến thành giọng ra sao, sửa được từ đọc sai, và bắt hệ thống đọc lại một câu bất kỳ. Code: [`dub/tts.py`](../../dub/tts.py), [`dub/textnorm.py`](../../dub/textnorm.py).

**TTS** (text to speech) là chuyển chữ thành giọng nói. VietDub chỉ dùng một bộ đọc là **VieNeu-TTS v3 Turbo**, chất lượng 48 kHz, đọc được câu trộn Việt và Anh.

## 1. Đường đi của một câu

```
"Từ 5-10 phút là xong, dùng Next.js nhé."      câu trong translated.json
        │  (bản rút gọn trong shortened.json, nếu có và còn hiệu lực)
        ▼
"Từ năm đến mười phút là xong, dùng Next JS nhé."  chuẩn hóa chữ
        │
        ▼
chuỗi âm vị IPA                                VieNeu tự chuyển, có tra từ điển của ta
        │
        ▼
tts/0012.wav                                   giọng đọc, đã cắt lặng hai đầu
        │
        ▼
Whisper nghe lại ──► giống không? ──không──► đọc lại, tối đa 3 lần
```

Giọng luôn được đọc ở nhịp tự nhiên. VieNeu v3 Turbo không có tham số tốc độ. Việc nhanh chậm do khâu căn thời gian xử lý sau.

## 2. Chuẩn hóa chữ

Bộ đọc không biết đọc `25%` hay `5-10`. Hàm `normalize_bilingual()` đổi chúng thành chữ. Kết quả thật:

| Chữ trong bản dịch | Chữ đưa vào bộ đọc |
|---|---|
| Giá $5 triệu, tăng 25% trong 3h. | Giá năm triệu đô la, tăng hai mươi lăm phần trăm trong ba giờ. |
| Từ 5-10 phút, video 1080p 60fps | Từ năm đến mười phút, video một nghìn không trăm tám mươi p sáu mươi khung hình trên giây |
| Dùng useEffect trong index.tsx | Dùng use Effect trong index dot tsx |
| Next.js và .env | Next JS và dot env |
| Mở file AGENTS.md rồi chạy GPT-4o | Mở file AGENTS.md rồi chạy GPT bốn o |

Vài quy tắc đọc số:

| Viết | Đọc |
|---|---|
| `105` | một trăm linh năm |
| `1.000` | một nghìn |
| `3,5` | ba phẩy năm |
| `2024` | hai nghìn không trăm hai mươi tư |
| `1.234,5` | một nghìn hai trăm ba mươi tư phẩy năm |

Phụ đề **không** bị đổi. Người xem vẫn thấy `25%` và `Next.js`. Vì thế, đừng viết phiên âm vào `translated.json`, nếu không phụ đề cũng hiện phiên âm.

## 3. Vì sao từ tiếng Anh bị đọc sai

VieNeu chuyển chữ thành âm vị nhờ thư viện `sea-g2p`. Với từ tiếng Anh quen thuộc, nó đọc đúng. Với từ viết tắt hoặc tên lạ, nó có thể đọc theo kiểu Việt, chẳng hạn `PDF` thành "phê đê ép".

Có hai từ đặc biệt khó vì trùng với tiếng Việt: `AI` và từ "ai", `Go` (ngôn ngữ lập trình) và "go" trong "gay go". Hàm `voice_text()` tách chúng theo ngữ cảnh:

| Câu | Đưa vào bộ đọc |
|---|---|
| Ai cũng dùng AI và viết bằng Go | Ai cũng dùng A I và viết bằng G O |
| gay go lắm | gay go lắm |

## 4. Từ điển IPA: sửa từ đọc sai

**IPA** là bảng ký hiệu ghi âm quốc tế. Bạn ghi cách đọc bằng IPA, bộ đọc làm theo.

### Hai nơi đặt từ điển

| File | Áp dụng cho | Ví dụ |
|---|---|---|
| `phonemes_en.csv` | Mọi video | `vite,vˈiːt` |
| `work/<id>/phonemes.json` | Một video, được ưu tiên hơn | `{"PDF": "pˈiː dˈiː ˈɛf"}` |

### Cách làm

1. Liệt kê các từ tiếng Anh và cách đọc hiện tại:
   ```powershell
   .venv\Scripts\python -m dub audit-terms "<id>" --preview
   ```
   `[!!]` là mục cần chú ý, `[OK]` là đã có trong từ điển, `[--]` là để VieNeu tự đọc. `--preview` tạo thêm `out/terms_preview.wav` để bạn nghe.
2. Thêm hoặc sửa từ trong `phonemes.json`.
3. Chạy lại video. Chỉ những câu chứa từ đó được đọc lại.

Trên web, việc này nằm ở tab **Dịch & IPA**, cột phải.

### Viết IPA cho đúng kiểu

VieNeu dùng kiểu ghi của espeak, hơi khác từ điển Oxford:

| Quy tắc | Đúng | Sai |
|---|---|---|
| Dấu nhấn `ˈ` đặt ngay trước **nguyên âm** | `pˈaɪθən` | `ˈpaɪθən` |
| Không bọc trong `/.../` | `vˈiːt` | `/viːt/` |
| Từ viết tắt đọc từng chữ thì tách bằng khoảng trắng | `pˈiː dˈiː ˈɛf` | `piːdiːɛf` |
| Không dùng dấu chấm chia âm tiết | `dˈɑːkɚ` | `dɑː.kɚ` |

Hệ thống tự dọn vài lỗi nhỏ như dấu `/`, dấu chấm, chữ `g` và `r` thường. Nó còn tự **bỏ qua** những mục viết kiểu Oxford nếu cách đọc có sẵn đã đúng, để tránh làm hỏng từ đang đọc tốt.

### Ba loại cảnh báo khi kiểm tra

| Cảnh báo | Nghĩa | Xử lý |
|---|---|---|
| bị Việt hóa | Âm có thanh điệu tiếng Việt | Thêm IPA |
| bất nhất quán IPA | Cùng một từ, đọc khác nhau tùy vị trí | Thêm IPA |
| lệch dạng viết/số nhiều | Lúc `agent`, lúc `agents` | Thống nhất cách viết trong bản dịch |

## 5. Hai cách sửa phát âm, đừng nhầm

Dự án có hai hệ thống từ điển. Với cấu hình mặc định, **chỉ hệ thống IPA có tác dụng**.

| | IPA | Phiên âm kiểu Việt |
|---|---|---|
| Ghi ở đâu | `phonemes_en.csv`, `phonemes.json` | `pronunciation.csv`, `readings.json`, cột `doc_la` của glossary |
| Ví dụ | `dˈɑːkɚ` | đóc cơ |
| Bật khi | `tts.vieneu.use_ipa_dict: true` (mặc định) | `tts.vieneu.use_pronunciation_dict: true` |
| Nghe như | Người Việt nói tiếng Anh chuẩn | Người Việt đọc phiên âm |

Nếu bạn sửa `pronunciation.csv` mà không thấy gì thay đổi, đây là lý do. Khi bật phiên âm kiểu Việt, từ điển IPA tự tắt.

## 6. Độ biểu cảm

`temperature` điều khiển mức biến hóa của giọng. Thấp thì đều, cao thì sinh động nhưng dễ đọc vấp. Mức gốc là 0,68. Hệ thống tự chỉnh theo từng câu dựa vào giọng gốc và nhãn ngữ điệu, trong giới hạn 0,55 đến 0,88. Các câu có cùng mức được gom thành lô để chạy nhanh trên card đồ họa.

## 7. Kiểm tra câu vừa đọc

Mô hình đọc đôi khi vấp, nuốt chữ hoặc im lặng giữa câu. Sau khi đọc xong, hệ thống kiểm tra ba điều:

| Kiểm tra | Câu bị coi là lỗi khi |
|---|---|
| Whisper nghe lại | CER vượt 0,35 |
| Độ dài | Dài hoặc ngắn hơn dự kiến 1,8 lần |
| Im lặng giữa câu | Có khoảng lặng dài hơn 1,2 giây |

**CER** (character error rate) là tỷ lệ ký tự sai giữa câu cần đọc và câu Whisper nghe được. 0 là giống hệt.

Câu lỗi được đọc lại tối đa 3 lần với hạt giống ngẫu nhiên khác. Mỗi lần, hệ thống so điểm và chỉ giữ bản tốt hơn. Sau 3 lần vẫn lỗi thì câu được đánh dấu `qc_warning`.

Câu dưới 3 âm tiết không được Whisper nghe lại, vì quá ngắn để đánh giá.

### Đọc `tts/index.json`

```json
"12": {
  "text": "Nó chạy ngay trên laptop của bạn.",
  "duration": 2.6,
  "syllables": 8,
  "heard": "Nó chạy ngay trên lép tóp của bạn.",
  "cer": 0.094,
  "seed": null
}
```

Ở ví dụ minh họa này, CER khác 0 không có nghĩa là đọc sai. Whisper viết từ tiếng Anh theo âm Việt. Hãy nghe trước khi sửa.

### Giới hạn của kiểm tra này

Ngưỡng 0,35 tính trên cả câu, nên lỗi nhỏ trong câu dài dễ lọt. Trong một video thật, giọng đọc lặp hai lần một cụm ba chữ trong câu khoảng 15 chữ. CER chỉ là 0,19 nên câu vẫn được coi là đạt. [Bài 16](16-sua-code.md#6-bài-tập-có-lời-giải-phát-hiện-lặp-cụm-từ) dùng chính lỗi này làm bài tập.

## 8. Bắt đọc lại một câu

Câu không đổi thì hệ thống dùng lại WAV cũ, kể cả khi bạn gõ `--redo tts`. Muốn đọc lại câu 12 mà không sửa chữ:

1. Xóa file giọng của câu đó:
   ```powershell
   Remove-Item "work\<id>\tts\0012.wav"
   ```
2. Chạy lại video:
   ```powershell
   .venv\Scripts\python -m dub "<id>"
   ```

Hệ thống thấy thiếu file nên đọc lại riêng câu này. Mỗi lần đọc có yếu tố ngẫu nhiên, nên kết quả mới thường khác. Nếu vẫn lỗi, hãy sửa câu chữ một chút, ví dụ đổi vị trí dấu phẩy hoặc thay từ khó đọc.

## 9. Khi nào WAV cũ được dùng lại

Mỗi câu có một `key` tính từ: chữ đã chuẩn hóa, giọng, chế độ đọc, nhiệt độ, mức chống lặp, và **IPA của riêng những từ có trong câu**. Nhờ phần cuối, thêm một từ vào từ điển chỉ làm đọc lại các câu chứa từ đó.

Đổi cấu hình trong `tts.qc` không làm đọc lại. Hệ thống chỉ nghe kiểm tra lại WAV đang có, và chỉ đọc lại những câu không đạt theo tiêu chuẩn mới.

## 10. Tiết kiệm bộ nhớ card đồ họa

Với card 4 GB, VieNeu và Whisper không nên nằm trong bộ nhớ cùng lúc. Vì vậy hệ thống đọc xong cả loạt, giải phóng VieNeu, nạp Whisper để nghe, giải phóng Whisper, rồi nạp lại VieNeu nếu có câu cần đọc lại. Nếu một lô 8 câu làm hết bộ nhớ, lô được tự chia đôi.

## Tự kiểm tra

1. Bạn muốn `kubectl` được đọc đúng trong mọi video. Sửa file nào?
2. Vì sao không nên ghi "ba phẩy năm" thay cho "3,5" trong `translated.json`?
3. Bạn gõ `--redo tts` nhưng câu 7 nghe vẫn y như cũ. Vì sao, và làm thế nào?
4. Câu có CER 0,15. Có cần sửa không?

<details><summary>Đáp án</summary>

1. `phonemes_en.csv`.
2. Phụ đề sẽ hiện "ba phẩy năm". Hệ thống đã tự đổi số thành chữ khi đọc.
3. Chữ và cấu hình không đổi nên WAV cũ được dùng lại. Xóa `tts/0007.wav` rồi chạy lại.
4. Chưa chắc. Hãy nghe. Whisper hay viết từ tiếng Anh theo âm Việt, làm CER tăng dù đọc đúng.

</details>

Bài trước: [07. Dịch](07-dich-thuat.md) · [Mục lục](README.md) · Bài sau: [09. Căn thời gian](09-can-thoi-gian.md)
