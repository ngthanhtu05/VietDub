# Bài 01. Tổng quan

[Mục lục](README.md) · Bài sau: [02. Cài đặt](02-cai-dat.md)

Học xong bài này, bạn giải thích được VietDub làm gì, gồm những khâu nào, và một câu nói tiếng Anh biến thành giọng Việt ra sao.

## 1. VietDub làm gì

Bạn đưa vào một link YouTube tiếng Anh. VietDub trả ra một file MP4 có giọng đọc tiếng Việt, kèm phụ đề.

```
ĐẦU VÀO                              ĐẦU RA (work/<id>/out/)
link YouTube              ─────►     dubbed.mp4     video có giọng Việt, kèm tiếng gốc
hoặc file video trên máy             vi.srt         phụ đề tiếng Việt
                                     song_ngu.srt   phụ đề Việt + Anh
                                     en.srt         phụ đề tiếng Anh
                                     nhac_nen.m4a   nhạc nền đã bỏ giọng gốc
```

Mọi khâu nặng chạy trên máy của bạn. Chỉ có hai việc cần mạng: tải video từ YouTube, và dịch lời thoại (trừ khi bạn dịch bằng Ollama chạy trên máy).

## 2. Vì sao lồng tiếng tự động lại khó

Thử tự lồng một câu bằng tay, bạn sẽ gặp bốn vấn đề. Mỗi vấn đề là lý do tồn tại của vài khâu trong hệ thống.

1. **Nghe cho đúng.** Video có nhạc nền, tiếng vỗ tay. Phải tách giọng người ra rồi mới nhận dạng thành chữ.
2. **Dịch cho tự nhiên.** Lời lồng tiếng là để nghe, không phải để đọc. Dịch sát chữ nghe rất cứng.
3. **Đọc cho đúng.** Câu tiếng Việt trong video công nghệ đầy từ tiếng Anh như `API`, `Docker`, `useEffect`. Máy đọc phải phát âm đúng cả hai thứ tiếng.
4. **Khớp thời gian.** Đây là phần khó nhất. Diễn giả nói một câu trong 2 giây, nhưng bản dịch đọc lên mất 2,6 giây. Đọc chồng sang câu sau thì rối, tua nhanh thì nghe như robot, còn cắt bớt thì mất ý.

Vấn đề số 4 chi phối thiết kế của cả hệ thống. Nó bắt đầu từ khâu dịch (prompt yêu cầu số âm tiết), kéo dài qua khâu đọc, và được giải quyết ở khâu căn thời gian.

## 3. Dây chuyền 9 khâu

Người viết code gọi cả dây chuyền là **pipeline**, mỗi bước là một **khâu** (stage). Tên tiếng Anh trong cột đầu là tên bạn gõ khi dùng `--redo` hay `--until`.

```
 link YouTube
     │
     ▼
 1  download ──► video.mp4, audio.wav
     │
     ▼
 2  separate ──► giọng gốc (vocals.wav) + nhạc nền (no_vocals.wav)
     │
     ▼
 3  asr ───────► asr.json        từng từ tiếng Anh kèm mốc giờ
     │
     ▼
 4  segment ───► sentences.json  các từ được gom thành câu
     │
     ▼
 5a profile ───► profile.json    hồ sơ video (chỉ khi dịch tự động)
     │
     ▼
 5b translate ─► translated.json câu tiếng Việt
     │
     ▼
 6  tts ───────► tts/0001.wav…   mỗi câu một file giọng đọc
     │
     ▼
    align ─────► timeline.json   câu nào phát lúc nào, nhanh chậm ra sao
     │
     ▼
 7  mix ───────► out/dubbed.mp4  trộn giọng, nhạc, phụ đề
```

Khâu `align` không có số vì trong nhật ký nó hiện là "căn thời gian". Bạn sẽ gặp hai cách đánh số khác nhau:

- **Khâu 1 đến 7** là thứ tự chạy ở trên.
- **GĐ 5, GĐ 6, GĐ 7** (giai đoạn) là tên ba đợt nâng cấp nằm chủ yếu trong khâu `align`: GĐ 5 là kiểm tra chất lượng tự động, GĐ 6 là mượn thời gian giữa các câu, GĐ 7 là chuyển ngữ điệu gốc sang giọng Việt. Đừng nhầm "GĐ 7" với "Khâu 7".

| Khâu | Câu hỏi mà khâu này trả lời | Công cụ chính | Bài học |
|---|---|---|---|
| `download` | Lấy video và âm thanh ở đâu? | yt-dlp, ffmpeg | [06](06-tai-tach-nhan-dang.md) |
| `separate` | Đâu là giọng người, đâu là nhạc? | Demucs | [06](06-tai-tach-nhan-dang.md) |
| `asr` | Người ta nói gì, lúc nào? | Whisper, Silero VAD | [06](06-tai-tach-nhan-dang.md) |
| `segment` | Câu bắt đầu và kết thúc ở đâu? | Quy tắc tự viết | [06](06-tai-tach-nhan-dang.md) |
| `profile` | Video này thuộc loại gì, xưng hô thế nào? | Gemini hoặc Ollama | [07](07-dich-thuat.md) |
| `translate` | Nói câu đó bằng tiếng Việt thế nào? | ChatGPT/Claude, Gemini hoặc Ollama | [07](07-dich-thuat.md) |
| `tts` | Câu đó nghe ra sao? | VieNeu-TTS, Whisper | [08](08-doc-tieng-viet.md) |
| `align` | Phát lúc nào, nhanh chậm bao nhiêu? | Thuật toán tự viết, ffmpeg | [09](09-can-thoi-gian.md) |
| `mix` | Ghép tất cả lại thế nào? | ffmpeg | [11](11-tron-va-xuat-ban.md) |

## 4. Hai chế độ trộn

| | `long_tieng` (mặc định) | `thuyet_minh` |
|---|---|---|
| Giọng gốc | Bị tách bỏ | Vẫn nghe thấy, nhỏ ở mức 12% |
| Nhạc nền | Giữ nguyên, tự nhỏ lại khi có giọng Việt | Nhỏ cùng với giọng gốc |
| Khâu `separate` | Có chạy | Bỏ qua, nên nhanh hơn |
| Hợp với | Video có nhạc, muốn giống phim lồng tiếng | Muốn nghe thấp thoáng giọng gốc, hoặc máy yếu |

## 5. Ba cách dịch

| `translate.provider` | Ai dịch | Cần gì | Ưu và nhược điểm |
|---|---|---|---|
| `manual` (mặc định) | Bạn dán prompt vào ChatGPT hoặc Claude bản web | Tài khoản web, không cần API key | Không tốn phí API, chất lượng tùy model bạn chọn. Phải sao chép và dán bằng tay |
| `gemini` | Gemini API | API key | Chạy một mạch. Tự rút gọn hoặc viết dài câu lệch giờ |
| `ollama` | Model chạy trên máy | Cài Ollama và tải model | Không gửi lời thoại ra ngoài. Cần máy đủ mạnh |

## 6. Các công cụ bên trong

| Tên | Là gì | VietDub dùng để |
|---|---|---|
| **yt-dlp** | Chương trình tải video | Tải video, âm thanh, phụ đề do người làm |
| **ffmpeg** | Bộ công cụ xử lý âm thanh và video | Tách âm thanh, đổi tốc độ, trộn, đóng gói MP4 |
| **Demucs** | Mô hình AI tách nhạc | Tách giọng người khỏi nhạc nền |
| **Silero VAD** | Mô hình nhỏ phát hiện tiếng nói | Biết chính xác đoạn nào có người nói |
| **Whisper** | Mô hình nhận dạng giọng nói | Chép lời tiếng Anh, và nghe lại giọng Việt để kiểm tra |
| **VieNeu-TTS** | Mô hình đọc văn bản tiếng Việt | Tạo giọng đọc, đọc được cả từ tiếng Anh |
| **PyTorch + CUDA** | Nền tảng chạy mô hình AI trên card đồ họa | Chạy Demucs và VieNeu nhanh hơn |
| **FastAPI** | Thư viện làm máy chủ web bằng Python | Giao diện web cục bộ |

## 7. Một câu đi qua dây chuyền

Hãy theo dõi câu *"It runs on your laptop."*, được nói từ giây 4,5 đến giây 6,5. Đây là ví dụ minh họa, đã lược bớt các trường phụ.

**Sau `asr`**: Whisper cho từng từ kèm mốc giờ và độ tin cậy `p`.

```json
{"start": 4.5, "end": 4.62, "word": " It", "p": 0.99}
```

**Sau `segment`**: các từ được gom thành câu số 2.

```json
{"id": 2, "start": 4.5, "end": 6.5, "text": "It runs on your laptop.", "pause_after": 0.3, "pause_type": "sentence"}
```

Từ đây trở đi, `id` là sợi dây nối mọi file. Không khâu nào được gộp hay tách câu nữa.

**Trong prompt dịch**: hệ thống tính xem câu tiếng Việt nên dài bao nhiêu âm tiết để đọc vừa 2 giây.

```json
{"id": 2, "sec": 2.0, "target_syllables": 9, "min_syllables": 7, "max_syllables": 10, "en": "It runs on your laptop."}
```

**Sau `translate`**: có thêm câu tiếng Việt.

```json
{"id": 2, "start": 4.5, "end": 6.5, "en": "It runs on your laptop.", "vi": "Nó chạy ngay trên laptop của bạn."}
```

**Sau `tts`**: có file `tts/0002.wav`. Giả sử nó dài 2,6 giây, tức là dài hơn khung 2 giây.

**Sau `align`**: hệ thống thấy câu 1 đọc xong sớm, nên cho câu 2 bắt đầu sớm 0,28 giây thay vì tua nhanh.

```json
{"id": 2, "start": 4.223, "speed": 1.0, "borrowed_sec": -0.277, "duration": 2.6}
```

**Sau `mix`**: đoạn âm thanh được đặt vào giây 4,223 của track tiếng Việt, và câu chữ xuất hiện trong `vi.srt`.

Bài 09 giải thích từng phép tính dẫn tới con số 4,223.

## 8. Cây thư mục dự án

```
VietDub/
├── config.yaml            cấu hình chung, có chú thích từng dòng
├── start.bat              nhấp đúp để mở giao diện web
├── requirements.txt       danh sách thư viện
├── constraints.txt        khóa phiên bản PyTorch và transformers
├── glossary.csv           thuật ngữ dùng cho mọi video
├── glossaries/            thuật ngữ theo chủ đề: tech, finance, science
├── phonemes_en.csv        cách phát âm (IPA) từ tiếng Anh, dùng cho mọi video
├── pronunciation.csv      cách đọc phiên âm kiểu Việt (mặc định không dùng, xem bài 08)
├── prompts/               các mẫu prompt gửi cho LLM
├── voices/                giọng mẫu của riêng bạn
├── dub/                   toàn bộ code
│   ├── cli.py             điều phối các khâu và các lệnh
│   ├── download.py        khâu 1
│   ├── separate.py        khâu 2
│   ├── asr.py, vad.py     khâu 3
│   ├── segment.py         khâu 4
│   ├── translate.py       khâu 5a, 5b (file lớn nhất)
│   ├── llm.py             gọi Gemini và Ollama
│   ├── fidelity.py        đối chiếu bản dịch với câu gốc
│   ├── tts.py             khâu 6
│   ├── textnorm.py        đổi số, đơn vị, ký hiệu thành chữ
│   ├── align.py           khâu căn thời gian
│   ├── timeline.py        mốc cố định và mượn thời gian (GĐ 6)
│   ├── prosody.py         ngữ điệu (GĐ 7)
│   ├── qc.py              chấm điểm chất lượng
│   ├── mix.py             khâu 7
│   ├── subtitles.py       đọc .vtt, ghi và tách phụ đề .srt
│   ├── publish.py         gói metadata YouTube
│   ├── sync.py            giữ câu gốc, bản dịch và video khớp nhau
│   ├── web.py             máy chủ giao diện web
│   ├── web_ui.html        giao diện web
│   └── utils.py           hàm dùng chung
├── tests/                 kiểm thử tự động
├── docs/                  tài liệu
└── work/                  dữ liệu từng video (không đưa lên git)
```

## 9. Dữ liệu nào rời khỏi máy bạn

| Việc | Gửi gì, cho ai |
|---|---|
| Tải video | Yêu cầu tải gửi tới YouTube |
| Lần chạy đầu tiên | Tải mô hình từ Hugging Face và kho của PyTorch |
| Dịch `manual` | Bạn tự dán lời thoại vào ChatGPT hoặc Claude |
| Dịch `gemini` | Tiêu đề video, tên kênh và lời thoại gửi tới Google |
| Dịch `ollama` | Gửi tới địa chỉ trong `translate.ollama.host`, mặc định là chính máy bạn |
| Tách nhạc, nhận dạng, đọc, trộn | Không gửi gì |

## Tự kiểm tra

1. Vì sao khâu `separate` chạy trước khâu `asr`?
2. Bạn muốn video nhanh xong và không cần giữ nhạc nền riêng. Chọn chế độ trộn nào?
3. Trường nào nối `sentences.json`, `translated.json`, `tts/0002.wav` và `timeline.json` với nhau?
4. "GĐ 7" và "Khâu 7" khác nhau thế nào?

<details><summary>Đáp án</summary>

1. Để Whisper nghe trên giọng đã tách sạch, không bị nhạc nền làm nhiễu.
2. `thuyet_minh`, vì chế độ này bỏ qua khâu tách nhạc.
3. Trường `id`. Số trong tên file WAV chính là `id` viết đủ 4 chữ số.
4. GĐ 7 là tính năng chuyển ngữ điệu gốc (nằm trong `align`, ảnh hưởng cả `tts` và `mix`). Khâu 7 là `mix`, bước trộn và xuất MP4.

</details>

[Mục lục](README.md) · Bài sau: [02. Cài đặt](02-cai-dat.md)
