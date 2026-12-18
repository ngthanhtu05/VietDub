# Bài 14. Tra cứu file dữ liệu

Bài trước: [13. Tra cứu cấu hình](13-tra-cuu-cau-hinh.md) · [Mục lục](README.md) · Bài sau: [15. Xử lý sự cố](15-xu-ly-su-co.md)

Bài này liệt kê từng file trong `work/<id>/`: ai tạo, chứa gì, sửa hoặc xóa có an toàn không.

## Quy tắc chung

- File `.json` và `.txt` đều là văn bản UTF-8, mở bằng VS Code hay Notepad.
- **Không sửa khi pipeline đang chạy.**
- Sau khi sửa JSON, nếu chạy báo lỗi đọc file, thường là thiếu hoặc thừa dấu phẩy, dấu ngoặc kép.
- Xóa một file tạo ra được thì hệ thống tạo lại ở lần chạy sau. Cái giá là thời gian.

## Cây thư mục

```
work/<id>/
├── video.mp4, audio.wav, meta.json, subs_en.vtt     khâu 1
├── stems/vocals.wav, stems/no_vocals.wav            khâu 2
├── asr.json, vad.json                               khâu 3
├── sentences.json, asr_review.json                  khâu 4
├── profile.json, translate_cache.json               khâu 5 (dịch tự động)
├── translated.json                                  khâu 5
├── phonemes.json, readings.json                     nhập từ câu trả lời của LLM
├── manual/                                          prompt và câu trả lời
├── shortened.json                                   bản chỉnh độ dài tự động
├── tts/0001.wav…, tts/index.json, tts/rate.json     khâu 6
├── prosody.json, anchors.json                       phân tích ngữ điệu, mốc cố định
├── tts_fit/0001.*.wav, tts_fit/index.json           giọng đã chỉnh tốc độ, cao độ
├── timeline.json, qc_report.json, align_log.txt     căn thời gian
├── vi_voice.wav                                     track giọng Việt hoàn chỉnh
├── out/                                             thành phẩm
└── project.json, stages.json, run.log, pending_render.json   quản lý
```

## File bạn được sửa

| File | Sửa gì | Chú ý |
|---|---|---|
| `translated.json` | `vi`, `delivery` | Không đụng `id`, `start`, `end`, `en`. Lệch với câu gốc thì hệ thống dừng |
| `phonemes.json` | Cặp từ và IPA | Nên sửa trên web để thấy số câu bị ảnh hưởng |
| `profile.json` | Xưng hô, giọng điệu, đối tượng người xem | Chỉ dùng khi dịch tự động. Sửa xong cả video được **dịch lại** |
| `project.json` | Cài đặt riêng của video | Xóa khóa để quay về cấu hình chung |
| `manual/reply.txt` | Dán câu trả lời | |
| `sentences.json` | `text` | Nên sửa trên web. Sửa xong phải dịch lại câu đó |

## Chi tiết từng file

### `meta.json`

Tiêu đề, kênh, link, mô tả, thời lượng (`duration`, tính bằng giây), tên file phụ đề người làm nếu có. Khâu căn giờ và trộn cần `duration`, nên đừng xóa.

### `asr.json`

```json
{"language": "en", "duration": 142.4, "model": "large-v3-turbo", "audio_source": "vocals.wav",
 "segments": [{"start": 0.0, "end": 4.1, "text": "...", "words": [{"start": 0.0, "end": 0.84, "word": " Hello", "p": 0.998}]}],
 "retry_words": {"57": [...]}}
```

`model` bằng `human_subtitles` nghĩa là lấy từ phụ đề người làm. `retry_words` chỉ có khi một số đoạn được nghe lại.

### `sentences.json`

| Trường | Ý nghĩa |
|---|---|
| `id` | Số thứ tự câu, bắt đầu từ 1 |
| `start`, `end` | Giây |
| `text` | Câu tiếng Anh |
| `pause_after` | Khoảng lặng sau câu |
| `pause_type` | `clause`, `comma`, `sentence`, `topic_shift` |

Bạn có thể thêm hai trường tùy chọn. `"anchor": true` ép ghim câu đúng giờ. `"speaker": "A"` đánh dấu người nói: chỗ đổi người nói được ghim mốc, nhưng giọng đọc vẫn chỉ có một. Thêm xong, chạy lại với `--redo align`, vì khâu căn giờ không tự theo dõi file này.

### `translated.json`

Có `id`, `start`, `end` như trên, cộng thêm:

| Trường | Ý nghĩa |
|---|---|
| `en` | Câu gốc, phải giống hệt `text` trong `sentences.json` |
| `vi` | Câu dịch sẽ được đọc |
| `vi_draft` | Bản dịch đầu, trước khi biên tập. Chỉ để tham khảo |
| `delivery` | Nhãn ngữ điệu, có thể không có |

### `shortened.json`

Bản rút gọn hoặc viết dài do LLM tạo. Mỗi mục có `src` là mã băm của câu `vi` gốc. Câu `vi` đổi thì mã không khớp và mục này hết hiệu lực. Muốn bỏ hết bản chỉnh, xóa file.

### `tts/index.json`

| Trường | Ý nghĩa |
|---|---|
| `key` | Mã để biết WAV còn dùng được không |
| `text` | Câu sau chuẩn hóa |
| `duration`, `syllables` | Dài bao nhiêu giây, bao nhiêu âm tiết |
| `heard`, `cer` | Whisper nghe thấy gì, sai bao nhiêu |
| `max_gap` | Khoảng lặng dài nhất giữa câu, chỉ ghi khi từ 0,4 giây |
| `seed` | Hạt giống ngẫu nhiên. Từ 1000 trở lên là bản đọc lại |
| `qc_key` | Tiêu chuẩn kiểm tra đã áp dụng. `null` là chưa kiểm tra xong |
| `qc_warning` | Vẫn nghi lỗi sau khi đọc lại nhiều lần |

### `timeline.json`

| Trường | Ý nghĩa |
|---|---|
| `start`, `duration` | Phát lúc nào, dài bao lâu |
| `orig_start`, `orig_end` | Giờ của câu gốc |
| `speed` | Tốc độ sau xử lý |
| `borrowed_sec` | Dời bao nhiêu so với gốc. Âm là sớm |
| `is_anchor` | Có bị ghim không |
| `block_end_anchor` | Có phải câu cuối khối không |
| `file` | File âm thanh sẽ được trộn |
| `pitch_st`, `target_energy_db` | Dịch cao độ và âm lượng |
| `internal_pause_ms` | Đã nới bao nhiêu khoảng nghỉ giữa câu |
| `notes` | Ghi chú, ví dụ "mượn sớm" |

Đừng sửa tay file này. Nó bị ghi đè mỗi lần căn giờ.

### `qc_report.json`

Phần đầu là tổng kết. `segments` là chi tiết từng câu. `fidelity_issues` là cảnh báo nội dung. Ý nghĩa các chỉ số ở [bài 10](10-kiem-soat-chat-luong.md).

### Thư mục `manual/`

| File | Ai ghi | Nội dung |
|---|---|---|
| `prompt.txt` | Hệ thống | Prompt dịch cả video |
| `missing.txt` | Hệ thống | Prompt cho các câu còn thiếu |
| `fix_length.txt` | Hệ thống | Prompt sửa câu lệch độ dài, tạo lúc nhập |
| `retranslate_duration.txt` | Hệ thống | Gợi ý tương tự, dựa trên thời lượng thật sau khi đọc. Câu trả lời dán vào `qc_fix_reply.txt` rồi chạy `fix-qc --apply --run` |
| `reply.txt` | **Bạn** | Câu trả lời dịch |
| `qc_fix_prompt.txt` | Hệ thống | Prompt sửa câu trượt QC |
| `qc_fix_reply.txt` | **Bạn** | Câu trả lời của nó |
| `publish_prompt.txt` | Hệ thống | Prompt viết metadata YouTube |
| `publish_reply.txt` | **Bạn** | Câu trả lời của nó |
| `source.json` | Hệ thống | Theo dõi lời gốc đã đổi chưa |
| `partial_reply.txt` | Hệ thống | Bản lưu câu trả lời bổ sung gần nhất |

### Các file quản lý

| File | Ý nghĩa |
|---|---|
| `stages.json` | Dấu vân tay từng khâu. Xóa thì mọi khâu chạy lại, kể cả tải video, trừ bản dịch thủ công và hồ sơ |
| `run.log` | Nhật ký đầy đủ của mọi lần chạy. Mở file này đầu tiên khi có lỗi |
| `align_log.txt` | Các câu có ghi chú khi căn giờ |
| `pending_render.json` | Câu đã sửa mà chưa đọc lại. Tự mất sau khi căn giờ xong |
| `.lock` | Có khi đang chạy |
| `*.prev.json` | Bản ngay trước của `sentences.json` và `translated.json` |

## Khôi phục khi lỡ tay

Hệ thống chỉ giữ **một** bản trước. Muốn quay lại:

```powershell
Copy-Item "work\<id>\translated.prev.json" "work\<id>\translated.json"
```

Trước khi thử nghiệm lớn, hãy tự sao lưu `translated.json`, `sentences.json` và `phonemes.json`. Đây là ba file chứa công sức của bạn. Mọi thứ khác máy làm lại được.

## Dọn ổ đĩa

| Xóa | Mất gì |
|---|---|
| `tts_fit/`, `vi_voice.wav` | Không mất gì, được tạo lại khá nhanh |
| `stems/` | Phải tách nhạc và nhận dạng lại nếu chạy tiếp |
| `audio.wav`, `video.mp4` | Phải tải lại |
| Cả thư mục `work/<id>/` | Mất hết. Nên dùng lệnh `delete` |

Nếu video đã hoàn tất và bạn chắc chắn không sửa nữa, chỉ cần giữ `out/`, `translated.json` và `phonemes.json`.

Bài trước: [13. Tra cứu cấu hình](13-tra-cuu-cau-hinh.md) · [Mục lục](README.md) · Bài sau: [15. Xử lý sự cố](15-xu-ly-su-co.md)
