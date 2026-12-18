# VietDub — lồng tiếng Việt cho video YouTube, chạy trên máy

VietDub nhận liên kết YouTube hoặc video trên máy và xuất MP4 lồng tiếng Việt cùng phụ đề.
Bạn đưa prompt của VietDub cho ChatGPT hoặc Claude, sau đó dán JSON bản dịch vào ứng dụng.
Máy của bạn xử lý âm thanh, căn thời gian và xuất video.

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

1. **Chọn giọng đọc** bằng lệnh `.venv\Scripts\python -m dub voices`. Đặt `tts.vieneu.voice` trong `config.yaml` hoặc dùng `--voice "Tên"`.
2. **Kiểm tra môi trường**
   ```powershell
   .venv\Scripts\python -m dub check
   ```

ffmpeg: nếu máy chưa có trong PATH, chương trình tự dùng bản đi kèm gói `imageio-ffmpeg`.
Muốn cài hẳn vào máy thì `winget install Gyan.FFmpeg`.

## Dùng

Mở `start.bat`, chọn **Dự án mới** rồi **Tải và tạo prompt**. Nếu video có nhiều tên riêng hoặc Whisper dễ nghe nhầm, tích **Kiểm tra lời gốc với ChatGPT / Claude trước khi dịch**. Nhập JSON trong tab **Dịch & IPA**.
Nếu dùng dòng lệnh, xem [Dịch thủ công](#dịch-thủ-công). Sau khi có bản dịch, bạn có thể chạy lại bằng mã video.

```powershell
.venv\Scripts\python -m dub "<video_id>"
```

Kết quả nằm ở `work/<video_id>/out/`:

- `dubbed.mp4`: hai track âm thanh (tiếng Việt mặc định, tiếng gốc phụ) và hai phụ đề mềm (Việt, song ngữ);
  chuyển qua lại trong VLC hoặc mpv.
- `vi.srt`, `song_ngu.srt`, `en.srt`, và `nhac_nen.m4a` (nhạc nền đã tách giọng gốc ở chế độ `long_tieng`).

Tùy chọn hay dùng:

| Tùy chọn | Tác dụng |
| --- | --- |
| `--no-keep-music` / `--mode thuyet_minh` | Không tách nhạc nền (bỏ qua Demucs), hạ âm gốc còn 12%. Mặc định `long_tieng`: tách giọng gốc bằng Demucs, giữ nhạc nền stereo và tự hạ nhẹ nhạc khi giọng Việt đang nói |
| `--voice "Trúc Ly"` | Chọn giọng VieNeu có sẵn cho lần chạy này (xem danh sách: `python -m dub voices`) |
| `--redo mix` | Trộn và xuất lại video |
| `--redo-from tts` | Buộc làm lại từ một khâu trở đi |
| `path\to\video.mp4` | Dùng file video trên máy thay cho link |

## Các khâu và file trung gian

Mỗi video có thư mục `work/<video_id>/`. Nếu gặp lỗi, sửa nguyên nhân rồi chạy lại lệnh cũ. VietDub tận dụng các kết quả còn hợp lệ.

| Khâu | Module | Đầu ra |
| --- | --- | --- |
| 1. Tải | `dub/download.py` | `video.mp4`, `audio.wav`, `meta.json`, `subs_en.vtt` (nếu có phụ đề người làm) |
| 2. Tách nhạc nền | `dub/separate.py` | `stems/vocals.wav`, `stems/no_vocals.wav` (chế độ `long_tieng`, chạy trước ASR để nhận dạng giọng sạch) |
| 3. Nhận dạng | `dub/asr.py`, `dub/vad.py` | `asr.json`, `vad.json` (tự dùng `subs_en.vtt` bỏ qua Whisper nếu có phụ đề người làm) |
| 4. Gom câu, dò cảnh, duyệt nguồn khi cần | `dub/segment.py`, `dub/timeline.py`, `dub/source_review.py` | `sentences.json`, `anchors.json`, `manual/source_prompt.txt` (tùy chọn) |
| 5. Dịch thủ công | `dub/translate.py` | `timing_plan.json`, `manual/prompt.txt`, `translated.json`, `out/vi_nhap.srt` |
| 6. Đọc tiếng Việt | `dub/tts.py`, `dub/textnorm.py` | `tts/0001.wav`… (48 kHz) và `tts/index.json` |
| Căn thời gian & GĐ 6–7 | `dub/align.py`, `dub/timeline.py`, `dub/prosody.py`, `dub/qc.py` | `timeline.json`, `qc_report.json`, `anchors.json`, `prosody.json`, `tts_fit/` (song song + cache) |
| 7. Trộn, xuất | `dub/mix.py` | `out/dubbed.mp4`, `out/*.srt`, `out/nhac_nen.m4a` (`loudnorm` 2-pass tuyến tính giữ dải động GĐ 7) |

### Sửa tay rồi chạy lại

- **Sửa bản dịch**: mở `translated.json`, sửa trường `vi` của câu nào đó, chạy lại lệnh cũ. Chỉ những câu đã sửa
  được đọc lại; khâu căn thời gian và trộn chạy lại. Bản cũ được giữ ở `translated.prev.json` khi dịch lại.
- **Cách dịch thuật ngữ** do LLM tự chọn theo ngữ cảnh và người xem của từng video. Bạn có thể sửa lời dịch trong **Lời thoại & QC**.
- **Kiểm tra phát âm** bằng `python -m dub audit-terms "<video_id>" --preview`. Whisper nghe lại lời đọc và
  đánh dấu câu vẫn nghi lỗi sau khi đọc lại. Sửa chữ trong `translated.json` hoặc chỉnh IPA trong `phonemes.json` của video.
- **Câu bị đọc quá nhanh hoặc lệch giờ**: xem `align_log.txt`.

### Kiểm tra lời gốc và đồng bộ dự án

- Vào **Dịch & IPA → Kiểm tra lời gốc → Quét lại ASR** để rà dự án cũ. VietDub đọc lại `asr.json` và đối chiếu các mốc từ với lời gốc hiện tại. Quét lại không chạy Whisper và không ghi đè dữ liệu. Các cảnh báo gồm đoạn lặp ở cuối video, mật độ từ bất thường và đoạn một hoặc hai từ dưới 180 ms. Phụ đề do người làm được bỏ qua khi quét.
- Bấm **Nghe gốc** để nghe cả 0,75 giây trước và sau câu nếu có. Có thể sửa văn bản, giữ, gộp vào câu trước hoặc bỏ câu. Kiểm tra danh sách thay đổi rồi xác nhận khi lưu. VietDub sao lưu bản trước trong `sentences.prev.json`, giữ ID các câu còn lại và chỉ yêu cầu dịch lại phần chưa khớp. Bản nhận dạng ban đầu vẫn còn trong `asr.json`.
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

Các quy tắc có thể bỏ sót lỗi hoặc cảnh báo nhầm khi dịch thoát ý. VietDub giữ nguyên lời bạn nhập để bạn tự quyết định cách sửa.

Để chỉnh cách đọc, chọn ngữ điệu ngay dưới chỉ số QC của từng câu rồi bấm **Lưu sửa đổi** hoặc **Lưu và xuất MP4**. Chế độ **Tự động** dựa trên lời thoại, dấu câu, cao độ và năng lượng giọng gốc. Với câu nối ý, VietDub làm mượt cao độ và âm lượng hai bên khi cùng người nói và không có mốc chuyển ý rõ ràng. Các nhãn cảm xúc chỉ điều chỉnh nhẹ thông số tổng hợp giọng.

JSON bản dịch hỗ trợ trường `delivery` tùy chọn trong từng câu. Ví dụ `{"id": 1, "vi": "Chỉ thế thôi sao?", "delivery": "rhetorical"}`. JSON cũ vẫn dùng được. Bật `prosody.enabled` để áp dụng ngữ điệu. Đặt `prosody.contextual` bằng `false` nếu muốn dùng cách phân tích cũ.

Với VieNeu v3 Turbo và từ điển IPA, hệ thống phân biệt “Ai” trong câu hỏi với “AI” và “Go” trong ngữ cảnh lập trình với tiếng “go” trong “gay go”. Các cách đọc AWS, VS Code, .NET và K8s chỉ áp dụng khi tổng hợp giọng. Phụ đề giữ nguyên tên gốc.

### Dịch thủ công

Chỉ lượt ② là bắt buộc. Cả ba lượt đều dùng sao chép prompt và dán JSON với ChatGPT hoặc Claude. VietDub không gửi dữ liệu cho dịch vụ LLM và không cần khóa API.

#### ① Kiểm tra lời gốc khi cần

Trong **Dịch & IPA → Hiệu chỉnh lời gốc**, tạo và sao chép prompt ①, dán JSON rồi bấm **Xem đề xuất**. Đối chiếu từng thay đổi, dùng **Nghe gốc** rồi chọn **Duyệt và tạo prompt ②**. Có thể bỏ qua bước này bất cứ lúc nào trước khi duyệt.

```powershell
.venv\Scripts\python -m dub review-source "<link hoặc id>" --clip
# Dán JSON vào work/<id>/manual/source_reply.txt
.venv\Scripts\python -m dub review-source "<id>" --preview
.venv\Scripts\python -m dub review-source "<id>" --apply --clip
```

Mặc định `--apply` chỉ nhận sửa chữ có lý do và độ tin cậy cao. Dùng `--apply --ids 2 5 --clip` để duyệt đúng các ID 2 và 5. Gộp, tách và bỏ câu lặp luôn cần chọn rõ. Python giữ mốc gốc, chỉ tách tại mốc từ Whisper còn khớp với lời đang dùng. Câu nghi thiếu được đánh dấu để nghe lại. Ngữ cảnh, phong cách, đối tượng và xưng hô được chuyển sang lượt dịch.

#### ② Dịch và biên tập tiếng Việt

Nếu đã duyệt lượt ①, prompt ② có sẵn. Nếu bỏ qua ①, chạy lệnh dưới đây.

```powershell
.venv\Scripts\python -m dub export-translate "<link hoặc id>" --clip
```

Dán `manual/prompt.txt` vào ChatGPT hoặc Claude. Giữ nguyên `source_id`, dán JSON vào `manual/reply.txt` rồi chạy lệnh nhập hoặc chọn **Nhập và kiểm tra giọng** trên Web.

```powershell
.venv\Scripts\python -m dub import-translate "<id>" --run
```

Python lập `timing_plan.json` trước khi dịch. `sec` là thời gian có thể nói sau khi dành chỗ cho nghỉ. `block` và `anchor` cho biết cụm và mốc cố định. LLM dùng dấu câu để chỉ chỗ nghỉ, `delivery` cho sắc thái và điểm nhấn, `phonemes` cho từ khó đọc.

Nếu thiếu câu, dùng `manual/missing.txt` và dán nối phản hồi vào cuối `reply.txt`. Khi nhập lại, hệ thống giữ các sửa đổi tay mà phản hồi mới không đụng đến và báo xung đột nếu hai bên sửa khác nhau. `manual/fix_length.txt` chỉ là dự báo, không cần thêm một lượt hỏi.

#### ③ Biên tập sau khi nghe

`import-translate --run` và `fix-qc --apply --run` tự xuất nếu không còn câu cần biên tập sau khi đọc, kiểm tra phát âm và căn giờ. Nếu còn, VietDub dừng trước khi trộn. Vào **Lời thoại & QC → Sửa nhanh QC** hoặc chạy các lệnh dưới đây. Nếu muốn giữ nguyên lời, chọn **Giữ lời và xuất MP4** hoặc chạy `python -m dub "<id>"`. Lệnh chạy thông thường cũng hỗ trợ `--review-qc` để bật chế độ dừng này.

```powershell
.venv\Scripts\python -m dub fix-qc "<id>" --clip
# Dán JSON có request_id vào work/<id>/manual/qc_fix_reply.txt
.venv\Scripts\python -m dub fix-qc "<id>" --apply --run
```

Có thể thêm `--content 4 8 --natural 12 --pronunciation 16` lúc tạo prompt nếu đã nghe và xác nhận câu sai ý, thiếu tự nhiên hoặc sai phát âm. Các cảnh báo đối chiếu nghĩa tự động chỉ để tham khảo. Từ điển IPA dùng chung trong video, nên sửa một từ có thể khiến các câu khác dùng từ đó cũng được đọc lại.

### Giao diện web và sửa nhanh QC

- Mở `start.bat` hoặc chạy `.venv\Scripts\python -m dub web` để quản lý dự án, nghe thử bản phối, sửa lời thoại và IPA.
- **Xóa sạch một dự án video (`delete`):** xóa toàn bộ thư mục `work/<video_id>/` (gồm video gốc đã tải, file tạm và toàn bộ output) mà không đụng tới bất kỳ video nào khác (cũng có nút **Xóa dự án** trên Web UI):
  ```powershell
  .venv\Scripts\python -m dub delete "<video_id>"          # hỏi xác nhận trước khi xóa
  .venv\Scripts\python -m dub delete "<video_id>" --yes    # xóa ngay không hỏi
  ```

## Căn thời gian

VietDub căn giọng theo lời gốc, tận dụng khoảng nghỉ giữa các câu và điều chỉnh tốc độ trong giới hạn đã đặt. Xem kết quả từng câu trong `align_log.txt`.

Prompt dịch, bước nhập bản dịch và bước căn thời gian cùng tính giới hạn âm tiết theo khung câu, dấu câu gốc, khoảng nghỉ, `align.max_spill` và `align.shorten_target_speed`. VietDub lưu tốc độ đọc vào `tts/rate.json` khi có ít nhất 10 mẫu đạt yêu cầu. Từ 20 mẫu hợp lệ, ứng dụng học thêm mức chênh thời lượng theo độ dài câu, dấu ngắt, từ tiếng Anh, chữ viết tắt và số đã chuyển thành chữ. Dự án cũ chỉ đóng góp mẫu khi xác minh được giọng và chế độ đọc. Có thể đặt cố định `align.syllables_per_second` để bỏ qua việc học từ lịch sử.

Sau khi nhập bản dịch, xem `manual/fix_length.txt` để kiểm tra dự đoán. Sau khi tạo giọng, xem `manual/retranslate_duration.txt` hoặc dùng `fix-qc` để sửa theo thời lượng thực. Prompt ghi số âm tiết hiện tại (`syl_now`), mức thay đổi gợi ý (`delta_syllables`) và chênh lệch thời gian (`delta_sec`). Số dương là tăng, số âm là giảm.

Khi bật `align.dynamic_timeline`, VietDub mô phỏng việc rút gọn từng câu trong cụm đọc quá nhanh giữa hai mốc cố định. Nếu sửa một câu đủ đưa cả cụm về giới hạn tốc độ, prompt chỉ yêu cầu rút gọn câu đó. Các cảnh báo phát âm độc lập vẫn được giữ. Sau khi nhập bản sửa, hãy tạo lại giọng để kiểm tra kết quả thực tế.

Khi có `vad.json`, những nhịp ngắt thực tế trong câu góp phần xác định độ dài lời dịch mục tiêu. QC lưu riêng phần lặng dư đo ban đầu (`raw_excess_silence_ms`) và phần còn dư sau đối chiếu (`excess_silence_ms`). Hệ thống chỉ trừ phần trùng với khoảng lặng ở cuối câu gốc. Khoảng nghỉ giữa câu không được dùng để bỏ qua lỗi ở cuối câu.

Với dự án đã có bản dịch, chạy `.venv\Scripts\python -m dub "<video_id>" --redo tts align mix` để áp dụng thay đổi vào MP4. Các câu có thông số đọc và nội dung không đổi vẫn có thể dùng WAV đã lưu.

## Ghi chú cho GPU 4 GB (RTX 3050 Laptop)

Kế hoạch gốc giả định 8 GB VRAM; cấu hình mặc định đã chỉnh cho 4 GB:

- Whisper `large-v3-turbo` int8 (~1,5 GB) thay cho `large-v3`.
- VieNeu-TTS v3 Turbo dùng dưới 500 MB VRAM.
- Demucs chia đoạn 7 giây; hết VRAM thì tự chạy trên CPU.
- Các model chạy lần lượt và giải phóng VRAM trước khi sang khâu sau. Đóng bớt ứng dụng dùng GPU nếu vẫn thiếu.

## Model giọng đọc

VieNeu-TTS v3 Turbo (Apache 2.0) đọc song ngữ Việt–Anh ở 48 kHz và có 25 giọng Bắc, Trung, Nam.
Nếu tên riêng bị đọc sai, chỉnh IPA trong [dub/assets/phonemes_en.csv](dub/assets/phonemes_en.csv) cho mọi video hoặc `work/<id>/phonemes.json` cho riêng video đó.

## Kiểm thử

```powershell
.venv\Scripts\python -m pytest -q
```

## Chưa làm (v2)

- Xử lý theo đoạn để xem phần đầu khi phần sau còn chạy.
- Extension Chrome phát tiếng Việt đồng bộ trực tiếp với player YouTube.
- Nhiều giọng cho nhiều người nói (WhisperX), khớp khẩu hình.
