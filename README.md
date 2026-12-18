# VietDub — lồng tiếng Việt cho video YouTube, chạy trên máy

Dán một link YouTube tiếng Anh, sau vài phút có file mp4 tiếng Việt kèm phụ đề `.srt` tiếng Việt và song ngữ.
Mọi khâu chạy trên máy, trừ khâu dịch. Cấu hình mặc định (`translate.provider: manual`) xuất prompt để bạn dán
vào ChatGPT hoặc Claude bản web, không cần API key. Muốn dịch tự động thì đổi sang `gemini` (API miễn phí) hoặc
`ollama` (dịch offline).

Người mới nên bắt đầu từ bộ bài học trong [docs/huong-dan](docs/huong-dan/README.md): từ cài đặt, làm video đầu tiên, tới cách từng khâu
hoạt động và cách sửa code.

## Cài đặt (làm một lần)

Đã làm sẵn trên máy này: môi trường ảo `.venv` (Python 3.11), PyTorch 2.5.1 bản CUDA 12.1 và các thư viện.
Cài lại trên máy khác:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
.venv\Scripts\python -m pip install -c constraints.txt -r requirements.txt
.venv\Scripts\python -m pip install demucs==4.0.1 vieneu --no-deps
```

Ba việc bạn cần tự làm:

1. **API key Gemini miễn phí** (chỉ cần khi dịch tự động bằng `--provider gemini` hoặc
   `translate.provider: gemini`): tạo ở <https://aistudio.google.com/apikey>, rồi lưu vào biến môi trường (mở cửa
   sổ PowerShell mới sau lệnh này):
   ```powershell
   setx GEMINI_API_KEY "dán-key-vào-đây"
   ```
   Model mặc định là `gemini-3.5-flash-lite`; nếu Google đổi tên model (lỗi 404), lấy ID mới trong AI Studio và sửa
   `translate.gemini.model` trong `config.yaml`.
2. **Chọn giọng đọc VieNeu-TTS**: nghe danh sách giọng có sẵn bằng `.venv\Scripts\python -m dub voices`, rồi
   đặt `tts.vieneu.voice` trong `config.yaml` (hoặc thêm `--voice "Tên"` khi chạy). Muốn dùng giọng của chính bạn:
   thu 5–10 giây ở phòng yên tĩnh, chạy lệnh dưới, rồi đặt `tts.vieneu.use_ref_audio: true`:
   ```powershell
   .venv\Scripts\python -m dub prepare-voice "đường\dẫn\file-ghi-âm.m4a"
   ```
   Lệnh này tạo `voices/ref_vi.wav` (và nhờ Whisper chép lời vào `voices/ref_vi.txt` để bạn kiểm tra).
   Dùng `--start 1.2 --end 9.5` để cắt đoạn đẹp.
3. Kiểm tra:
   ```powershell
   .venv\Scripts\python -m dub check
   ```

ffmpeg: nếu máy chưa có trong PATH, chương trình tự dùng bản đi kèm gói `imageio-ffmpeg`.
Muốn cài hẳn vào máy thì `winget install Gyan.FFmpeg`.

## Dùng

```powershell
.venv\Scripts\python -m dub "https://www.youtube.com/watch?v=..."
```

Với cấu hình mặc định `manual`, lần chạy đầu dừng ở khâu dịch và in hướng dẫn xuất prompt (xem mục
[Dịch thủ công](#dịch-thủ-công-bằng-chatgpt--claude-web-không-cần-api-key)). Thêm `--provider gemini` để chạy một mạch.

Kết quả nằm ở `work/<video_id>/out/`:

- `dubbed.mp4`: hai track âm thanh (tiếng Việt mặc định, tiếng gốc phụ) và hai phụ đề mềm (Việt, song ngữ);
  chuyển qua lại trong VLC hoặc mpv.
- `vi.srt`, `song_ngu.srt`, `en.srt`, và `nhac_nen.m4a` (nhạc nền đã tách giọng gốc ở chế độ `long_tieng`).

Tùy chọn hay dùng:

| Tùy chọn | Tác dụng |
| --- | --- |
| `--no-keep-music` / `--mode thuyet_minh` | Không tách nhạc nền (bỏ qua Demucs), hạ âm gốc còn 12%. Mặc định `long_tieng`: tách giọng gốc bằng Demucs, giữ nhạc nền stereo và tự hạ nhẹ nhạc khi giọng Việt đang nói |
| `--topic tech` | Nạp thêm glossary theo chủ đề trong `glossaries/` (`tech`, `finance`, `science`; có thể ghép nhiều chủ đề như `tech,science`) |
| `--voice "Trúc Ly"` | Chọn giọng VieNeu có sẵn cho lần chạy này (xem danh sách: `python -m dub voices`) |
| `--provider ollama` | Dịch offline bằng Ollama thay cho Gemini (cài Ollama, `ollama pull qwen2.5:7b`) |
| `--provider manual` | Dịch thủ công bằng ChatGPT/Claude web (không cần API key), dùng kèm `export-translate` và `import-translate` |
| `--until profile` | Dừng sau bước hồ sơ video để bạn sửa `profile.json` trước khi dịch |
| `--redo translate` | Buộc làm lại một khâu (các khâu sau tự chạy lại) |
| `--redo-from tts` | Buộc làm lại từ một khâu trở đi |
| `path\to\video.mp4` | Dùng file video trên máy thay cho link |

## Các khâu và file trung gian

Mỗi video có thư mục `work/<video_id>/`. Khâu nào đã có đầu ra và đầu vào không đổi thì được bỏ qua; khi một
khâu lỗi (mất mạng, hết hạn mức Gemini...), sửa xong chỉ cần chạy lại đúng lệnh cũ.

| Khâu | Module | Đầu ra |
| --- | --- | --- |
| 1. Tải | `dub/download.py` | `video.mp4`, `audio.wav`, `meta.json`, `subs_en.vtt` (nếu có phụ đề người làm) |
| 2. Tách nhạc nền | `dub/separate.py` | `stems/vocals.wav`, `stems/no_vocals.wav` (chế độ `long_tieng`, chạy trước ASR để nhận dạng giọng sạch) |
| 3. Nhận dạng | `dub/asr.py`, `dub/vad.py` | `asr.json`, `vad.json` (tự dùng `subs_en.vtt` bỏ qua Whisper nếu có phụ đề người làm) |
| 4. Gom câu | `dub/segment.py` | `sentences.json` |
| 5a. Hồ sơ video | `dub/translate.py` | `profile.json`: tóm tắt, giọng điệu, xưng hô, thuật ngữ |
| 5b. Dịch + biên tập | `dub/translate.py`, `dub/llm.py` | `translated.json`, `out/vi_nhap.srt` để đọc nhanh |
| 6. Đọc tiếng Việt | `dub/tts.py`, `dub/textnorm.py` | `tts/0001.wav`… (48 kHz) và `tts/index.json` |
| Căn thời gian & GĐ 6–7 | `dub/align.py`, `dub/timeline.py`, `dub/prosody.py`, `dub/qc.py` | `timeline.json`, `qc_report.json`, `anchors.json`, `prosody.json`, `tts_fit/` (song song + cache) |
| 7. Trộn, xuất | `dub/mix.py` | `out/dubbed.mp4`, `out/*.srt`, `out/nhac_nen.m4a` (`loudnorm` 2-pass tuyến tính giữ dải động GĐ 7) |

### Sửa tay rồi chạy lại

- **Sửa bản dịch**: mở `translated.json`, sửa trường `vi` của câu nào đó, chạy lại lệnh cũ. Chỉ những câu đã sửa
  được đọc lại; khâu căn thời gian và trộn chạy lại. Bản cũ được giữ ở `translated.prev.json` khi dịch lại.
- **Sửa hồ sơ** (xưng hô, thuật ngữ): sửa `profile.json` rồi chạy lại; khâu dịch sẽ làm lại theo hồ sơ mới.
- **Thuật ngữ dùng cho mọi video**: thêm vào `glossary.csv` (cột `en`, `vi`, `doc_la`). Cột `doc_la` là cách
  TTS đọc, ví dụ `Nvidia,Nvidia,en vi đi a`. Có sẵn bộ glossary theo chủ đề trong `glossaries/` (dùng qua `--topic`)
  và từ điển phát âm chung `pronunciation.csv` (tự áp cho TTS; `glossary.csv` luôn có độ ưu tiên cao nhất).
- **Câu đọc sai, vấp**: xem `tts/index.json`: `heard` là lời Whisper nghe lại, `cer` là tỉ lệ sai, `qc_warning`
  đánh dấu câu vẫn nghi lỗi sau khi đọc lại. Sửa chữ trong `translated.json` hoặc thêm cách đọc vào glossary.
- **Câu bị đọc quá nhanh hoặc lệch giờ**: xem `align_log.txt`.

### Kiểm tra lời gốc và đồng bộ dự án

- Vào **Dịch & IPA → Kiểm tra lời gốc** để sửa tiếng Anh trước khi dịch. VietDub giữ mốc thời gian và lưu bản trước trong `sentences.prev.json`. Khi chia câu từ Whisper, các đoạn nghi lặp hoặc có mốc từ bất thường được ghi vào `asr_review.json`. Các đoạn bị tạm loại vẫn còn trong `asr.json`. Phụ đề do người làm được giữ nguyên.
- Khi lời gốc thay đổi, VietDub giữ các bản dịch khớp nguyên văn. Với câu lặp, mốc thời gian cũng phải khớp. Nếu thiếu bản dịch, `manual/missing.txt` chỉ yêu cầu các ID cần bổ sung. **Thay nội dung** `manual/reply.txt` bằng phản hồi cho các ID đó rồi chạy `import-translate`. Nếu phản hồi vẫn thiếu câu, dán nối phần thiếu vào cuối file. Bản dịch hiện có được giữ đến khi nhận đủ câu.
- Khi sửa IPA trên Web, xem số câu bị ảnh hưởng trước khi lưu. Nếu chỉ thay đổi cấu hình kiểm tra Whisper, hệ thống có thể nghe lại WAV sẵn có. Những câu trượt kiểm tra vẫn có thể được tạo lại. Trạng thái **Cần xuất lại** cho biết bản MP4 cũ còn trên đĩa nhưng chưa phản ánh thay đổi.

Dự án cũ giữ cách chia câu hiện tại. Nếu muốn áp dụng bộ lọc trên kết quả Whisper đã có, chạy hai lệnh sau.

```powershell
.venv\Scripts\python -m dub "<video_id>" --redo segment --until segment
.venv\Scripts\python -m dub export-translate "<video_id>" --clip
```

Lệnh đầu chia lại câu từ `asr.json` và sao lưu `sentences.json` hiện tại. Để chạy lại cả nhận dạng, dùng `--redo asr segment --until segment`. Đặt `asr.review_retries` bằng `0` để tắt nhận dạng lại từng đoạn hoặc `segment.review_asr` bằng `false` để dùng toàn bộ lời gốc từ ASR.

### Đối chiếu bản dịch và chỉnh ngữ điệu

Trong **Lời thoại & QC**, chọn **Đối chiếu dịch** để xem những câu cần kiểm tra số liệu, đơn vị, điều kiện, phủ định, mức độ chắc chắn, tên phần mềm, phiên bản hoặc câu lệnh. Khi lời đọc đã được rút gọn, bộ kiểm tra đối chiếu chính bản đọc với câu gốc. Cảnh báo xuất hiện dưới lời Việt và trong `qc_report.json` ở mục `fidelity_issues`. Chúng được tính riêng với điểm QC âm thanh.

Các quy tắc này có thể bỏ sót lỗi hoặc cảnh báo nhầm khi dịch thoát ý. VietDub giữ nguyên lời bạn nhập. Khi LLM tự biên tập hoặc điều chỉnh độ dài, hệ thống giữ phương án trước nếu phương án mới phát sinh cảnh báo đối chiếu.

Để chỉnh cách đọc, chọn ngữ điệu ngay dưới chỉ số QC của từng câu rồi bấm **Lưu sửa đổi** hoặc **Lưu và xuất MP4**. Chế độ **Tự động** dựa trên lời thoại, dấu câu, cao độ và năng lượng giọng gốc. Với câu nối ý, VietDub làm mượt cao độ và âm lượng hai bên khi cùng người nói và không có mốc chuyển ý rõ ràng. Các nhãn cảm xúc chỉ điều chỉnh nhẹ thông số tổng hợp giọng.

Prompt dịch thủ công và tự động đều nhận trường `delivery` tùy chọn trong từng câu. Ví dụ `{"id": 1, "vi": "Chỉ thế thôi sao?", "delivery": "rhetorical"}`. JSON cũ vẫn dùng được. Bật `prosody.enabled` để áp dụng ngữ điệu. Đặt `prosody.contextual` bằng `false` nếu muốn dùng cách phân tích cũ.

Với VieNeu v3 Turbo và từ điển IPA, hệ thống phân biệt “Ai” trong câu hỏi với “AI” và “Go” trong ngữ cảnh lập trình với tiếng “go” trong “gay go”. Các cách đọc AWS, VS Code, .NET và K8s chỉ áp dụng khi tổng hợp giọng. Phụ đề giữ nguyên tên gốc.

### Dịch thủ công bằng ChatGPT / Claude web (không cần API key)

1. Xuất 1 file `prompt.txt` chứa sẵn toàn bộ yêu cầu và câu cần dịch:
   ```powershell
   .venv\Scripts\python -m dub export-translate "https://www.youtube.com/watch?v=..." --clip
   ```
2. Dán (hoặc đính kèm) `work\<video_id>\manual\prompt.txt` vào ChatGPT, rồi copy JSON trả về dán vào `work\<video_id>\manual\reply.txt`.
3. Nhập bản dịch và chạy thẳng ra `dubbed.mp4`:
   ```powershell
   .venv\Scripts\python -m dub import-translate "https://www.youtube.com/watch?v=..." --run
   ```
   *(Nếu ChatGPT lỡ sót câu nào, chương trình tự tạo `missing.txt` để bạn hỏi bổ sung rồi dán nối xuống cuối `reply.txt`.)*

### Giao diện Web cục bộ, Sửa nhanh QC & Xuất bản YouTube

- **Mở Web UI (FastAPI + Uvicorn trên `127.0.0.1:8765`):** nhấp đúp `start.bat` hoặc chạy `.venv\Scripts\python -m dub web` để quản lý dự án, nghe thử trộn âm 15 giây tức thì, sửa lời thoại & IPA, sửa nhanh câu trượt QC bằng LLM và tạo gói xuất bản YouTube.
- **Vòng sửa nhanh câu trượt QC (`fix-qc`):** xuất riêng các câu gắn cờ QC để ChatGPT/Claude viết lại rồi gộp & đọc lại đúng các câu đó (các câu khác dùng cache TTS & `tts_fit/`):
  ```powershell
  .venv\Scripts\python -m dub fix-qc "<video_id>" --clip
  .venv\Scripts\python -m dub fix-qc "<video_id>" --apply --run
  ```
- **Gói xuất bản YouTube (`publish-pack`):** tạo `out/youtube_meta.txt`, `out/youtube_meta.json` (tự động hoặc biên tập bằng LLM):
  ```powershell
  .venv\Scripts\python -m dub publish-pack "<video_id>"                    # tự động
  .venv\Scripts\python -m dub publish-pack "<video_id>" --llm              # gọi Gemini/Ollama API
  .venv\Scripts\python -m dub publish-pack "<video_id>" --export-prompt --clip  # copy prompt cho ChatGPT/Claude
  .venv\Scripts\python -m dub publish-pack "<video_id>" --apply            # áp dụng JSON từ manual/publish_reply.txt
  ```
- **Xóa sạch một dự án video (`delete`):** xóa toàn bộ thư mục `work/<video_id>/` (gồm video gốc đã tải, file tạm và toàn bộ output) mà không đụng tới bất kỳ video nào khác (cũng có nút **Xóa dự án** trên Web UI):
  ```powershell
  .venv\Scripts\python -m dub delete "<video_id>"          # hỏi xác nhận trước khi xóa
  .venv\Scripts\python -m dub delete "<video_id>" --yes    # xóa ngay không hỏi
  ```

## Căn thời gian

Mỗi câu tiếng Việt bắt đầu đúng lúc câu gốc bắt đầu (hoặc mượn nhịp linh hoạt trong khối giữa hai mốc chuyển cảnh/anchor ở GĐ 6). Nếu dài hơn khung: lấn vào khoảng lặng sau câu → đọc
nhanh lên tới `align.max_speed` (1,15 lần, bằng `rubberband`/`atempo` của ffmpeg, giữ nguyên cao độ) → nhờ
LLM rút gọn câu theo số âm tiết tối đa → cuối cùng đẩy lùi câu sau, độ lệch tích lũy không quá `align.max_drift`
(1 giây) và ghi vào `align_log.txt`.

Prompt dịch, bước nhập bản dịch và bước căn thời gian cùng tính giới hạn âm tiết theo khung câu, dấu câu gốc, khoảng nghỉ, `align.max_spill` và `align.shorten_target_speed`. Trước khi đọc, VietDub ước lượng tốc độ từ các dự án cùng giọng và chế độ đọc có đủ mẫu, lưu trong `tts/rate.json`. Khi căn thời gian, hệ thống đo lại trên âm thanh vừa tạo. Để cố định tốc độ, chạy `python -m dub measure-rate` rồi điền `align.syllables_per_second`.

Khi dịch tự động, bước trước TTS có thể yêu cầu LLM rút gọn câu quá dài hoặc diễn đạt đầy đủ hơn cho câu quá ngắn. Đặt `align.pre_expand` bằng `false` nếu chỉ cần rút gọn. Khi dịch thủ công, xem các câu lệch độ dài trong `manual/fix_length.txt` sau khi nhập.

Khi có `vad.json`, những nhịp ngắt thực tế trong câu góp phần xác định độ dài lời dịch mục tiêu. QC lưu riêng phần lặng dư đo ban đầu (`raw_excess_silence_ms`) và phần còn dư sau đối chiếu (`excess_silence_ms`). Hệ thống chỉ trừ phần trùng với khoảng lặng ở cuối câu gốc. Khoảng nghỉ giữa câu không được dùng để bỏ qua lỗi ở cuối câu.

Với dự án đã có bản dịch, chạy `.venv\Scripts\python -m dub "<video_id>" --redo tts align mix` để áp dụng thay đổi vào MP4. Các câu có thông số đọc và nội dung không đổi vẫn có thể dùng WAV đã lưu.

## Ghi chú cho GPU 4 GB (RTX 3050 Laptop)

Kế hoạch gốc giả định 8 GB VRAM; cấu hình mặc định đã chỉnh cho 4 GB:

- Whisper `large-v3-turbo` int8 (~1,5 GB) thay cho `large-v3`.
- VieNeu-TTS v3 Turbo dùng dưới 500 MB VRAM.
- Demucs chia đoạn 7 giây; hết VRAM thì tự chạy trên CPU.
- Các model chạy lần lượt và giải phóng VRAM trước khi sang khâu sau. Đóng bớt ứng dụng dùng GPU nếu vẫn thiếu.

## Model giọng đọc

Chỉ dùng VieNeu-TTS (`tts.engine: vieneu`, giấy phép Apache 2.0): v3 Turbo 48 kHz đọc song ngữ Việt–Anh, có 25 giọng
Bắc–Trung–Nam (`python -m dub voices`), hoặc nhân bản giọng từ `voices/ref_vi.wav` khi bật `tts.vieneu.use_ref_audio`.
Từ tiếng Anh bị đọc sai âm thì thêm IPA vào `phonemes_en.csv` (mọi video) hoặc `work/<id>/phonemes.json` (một video).
F5-TTS và Edge-TTS đã được gỡ khỏi dự án.

Chỉ dùng giọng của chính bạn làm mẫu và không đăng lại video đã lồng tiếng.

## Kiểm thử

```powershell
.venv\Scripts\python -m pytest -q
```

## Chưa làm (v2)

- Xử lý theo đoạn để xem phần đầu khi phần sau còn chạy.
- Extension Chrome phát tiếng Việt đồng bộ trực tiếp với player YouTube.
- Nhiều giọng cho nhiều người nói (WhisperX), khớp khẩu hình.
