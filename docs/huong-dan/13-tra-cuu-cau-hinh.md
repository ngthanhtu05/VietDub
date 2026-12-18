# Bài 13. Tra cứu cấu hình

Bài trước: [12. Tra cứu lệnh](12-tra-cuu-lenh.md) · [Mục lục](README.md) · Bài sau: [14. Tra cứu file dữ liệu](14-tra-cuu-file-du-lieu.md)

Toàn bộ cấu hình nằm trong [`config.yaml`](../../config.yaml). Cột **Giá trị** là giá trị đang đặt trong file này.

## Trước khi sửa

- YAML phân cấp bằng **dấu cách đầu dòng**. Thụt lề sai là lỗi hay gặp nhất. Không dùng phím Tab.
- Tên dạng `align.qc.max_speed` nghĩa là khóa `max_speed`, nằm trong `qc`, nằm trong `align`.
- Mỗi lần chỉ đổi một khóa rồi nghe thử. Đổi nhiều thứ cùng lúc thì không biết cái nào có tác dụng.
- Cài đặt riêng của video (`project.json`) thắng `config.yaml`. Xem [bài 05, mục 8](05-co-che-pipeline.md#8-cấu-hình-lấy-từ-đâu).
- Khóa có dấu ◆ **không có sẵn** trong `config.yaml`. Bạn phải tự thêm. Giá trị ghi trong bảng là mặc định trong code.

## Mười khóa đáng biết nhất

| Muốn | Khóa |
|---|---|
| Đổi giọng mặc định | `tts.vieneu.voice` |
| Đổi cách dịch | `translate.provider` |
| Nhạc to hơn, nhỏ hơn | `mix.background_volume` |
| Giọng gốc to hơn ở chế độ thuyết minh | `mix.original_volume` |
| Giọng Việt to hơn | `mix.voice_lufs` |
| Bớt kéo chậm | `align.min_atempo` |
| Giọng đều hơn hoặc sinh động hơn | `tts.vieneu.temperature` |
| Tắt chuyển ngữ điệu | `prosody.enabled` |
| Câu ngắn hơn, dễ căn giờ | `segment.max_duration` |
| Soát giọng đọc gắt hơn | `tts.qc.max_cer` |

## Cấp ngoài cùng

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `work_dir` | `work` | Thư mục chứa dữ liệu video |
| `ffmpeg` | `null` | Đường dẫn ffmpeg. `null` là tự tìm |
| `mode` | `long_tieng` | Chế độ trộn |
| `topic` | `null` | Chủ đề glossary mặc định |

## `download`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `format` | H.264, tối đa 1080 | Quy tắc chọn định dạng của yt-dlp. Đổi khóa này làm **tải lại** video |
| `subtitles` | `true` | Lấy phụ đề tiếng Anh do người làm |
| `cookies_from_browser` | `null` | Ví dụ `chrome`, khi video cần đăng nhập |

## `asr`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `model` | `large-v3-turbo` | Mô hình Whisper. Card từ 8 GB có thể dùng `large-v3` |
| `device` | `cuda` | Không có card thì tự chuyển sang CPU |
| `compute_type` | `int8_float16` | Kiểu số, ảnh hưởng bộ nhớ. CPU tự dùng `int8` |
| `language` | `en` | Ngôn ngữ của video |
| `beam_size` | 5 | Lớn hơn thì kỹ hơn và chậm hơn |
| `vad_filter` | `true` | Whisper bỏ qua đoạn im lặng |
| `condition_on_previous_text` | `true` | Dựa vào câu trước để giữ dấu câu. Đặt `false` nếu Whisper lặp một câu mãi |
| `initial_prompt` | một câu mẫu | Câu mồi có dấu câu chuẩn |
| `use_human_subtitles` | `true` | Dùng phụ đề người làm thay cho Whisper |
| `use_vocals` | `true` | Nghe trên giọng đã tách nhạc |
| `hint_from_meta` | `true` | Thêm tiêu đề và thuật ngữ vào câu mồi |
| `review_retries` ◆ | 8 | Số đoạn đáng ngờ được nghe lại. 0 là tắt |

### `asr.vad`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `enabled` | `true` | Bật phát hiện tiếng nói |
| `threshold` | 0,5 | Độ chắc chắn để coi là tiếng nói. Nhóm này dùng để chỉnh mép câu và đo khoảng nghỉ, không quyết định Whisper nghe đoạn nào |
| `min_speech_duration_ms` | 120 | Bỏ qua tiếng ngắn hơn |
| `min_silence_duration_ms` | 180 | Lặng ngắn hơn mức này không tách thành hai vùng |
| `speech_pad_ms` | 40 | Nới thêm hai đầu mỗi vùng |
| `snap_max_shift` | 0,25 | Dời mép câu tối đa bao nhiêu giây để khớp VAD |

## `segment`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `max_pause` | 0,85 | Lặng từ mức này thì cắt câu |
| `max_duration` | 13,5 | Câu dài hơn thì chia đôi |
| `max_words` | 45 | Nhiều từ hơn thì chia đôi |
| `merge_short_words` | 3 | Gộp mảnh cụt có từ 3 từ trở xuống |
| `merge_max_gap` | 1,5 | Khoảng lặng tối đa khi gộp |
| `review_asr` ◆ | `true` | Bỏ các đoạn nghi Whisper bịa |

Đổi nhóm này có thể làm đổi ranh giới câu, kéo theo phải dịch bổ sung.

## `translate`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `provider` | `manual` | `manual`, `gemini`, `ollama` |
| `block_size` | 50 | Số câu mỗi lần gửi |
| `context_sentences` | 5 | Số câu trước gửi kèm |
| `lookahead_sentences` | 2 | Số câu sau gửi kèm |
| `edit_pass` | `true` | Thêm lượt biên tập |
| `profile_max_chars` | 60000 | Cắt bớt lời thoại khi lập hồ sơ |
| `max_retries` | 6 | Số lần thử lại khi lỗi |
| `style.preset` | `auto` | Phong cách mặc định |

Các khóa từ `block_size` đến `max_retries` chỉ có tác dụng với dịch tự động.

| Khóa con | Giá trị | Ý nghĩa |
|---|---|---|
| `gemini.model` | `gemini-3.5-flash-lite` | Đổi khi Google ngừng model cũ (lỗi 404) |
| `gemini.api_key_env` | `GEMINI_API_KEY` | **Tên** biến môi trường chứa key, không phải key |
| `gemini.temperature` | 0,3 | Thấp thì ổn định, cao thì phóng khoáng |
| `gemini.requests_per_minute` | 8 | Giãn yêu cầu để không vượt hạn mức |
| `ollama.host` | `http://localhost:11434` | Địa chỉ Ollama |
| `ollama.model` | `qwen2.5:7b` | Model đã tải |
| `ollama.temperature` | 0,3 | Như trên |
| `ollama.num_ctx` | 8192 | Độ dài ngữ cảnh. Với mức này nên hạ `profile_max_chars` xuống khoảng 15000 |

## `tts`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `engine` | `vieneu` | Chỉ còn một lựa chọn |
| `ref_audio`, `ref_text` | `voices/ref_vi.*` | Giọng mẫu của bạn |
| `spell_acronyms` | `true` | Đánh vần từ viết tắt theo kiểu Việt. Không có tác dụng với cấu hình mặc định |

### `tts.vieneu`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `mode` | `v3turbo` | `v3nano` nhẹ hơn, cho CPU yếu. Với `v3nano`, từ điển IPA không có tác dụng |
| `voice` | `"Hải Đăng"` | Tên giọng |
| `use_ref_audio` | `false` | Dùng giọng mẫu của bạn |
| `device` | `auto` | `cuda` hoặc `cpu` nếu muốn ép |
| `backend` | `auto` | `pytorch` trên card đồ họa, `onnx` trên CPU |
| `precision` | `fp32` | Chỉ áp dụng cho CPU |
| `batch_size` | 8 | Số câu đọc cùng lúc. Giảm nếu hết bộ nhớ |
| `temperature` | 0,68 | Độ biểu cảm gốc |
| `repetition_penalty` | 1,2 | Chống lặp. Tăng nhẹ nếu giọng hay lặp từ |
| `babble_retries` | 2 | Số lần VieNeu tự đọc lại khi phát hiện nói lảm nhảm |
| `use_ipa_dict` | `true` | Dùng từ điển IPA |
| `use_pronunciation_dict` | `false` | Chuyển sang phiên âm kiểu Việt, đồng thời tắt IPA |

### `tts.qc`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `duration_check` | `true` | Kiểm tra độ dài và khoảng lặng |
| `max_internal_silence` | 1,2 | Lặng giữa câu dài hơn thì đọc lại (giây) |
| `whisper` | `true` | Cho Whisper nghe lại |
| `whisper_model` | `large-v3-turbo` | Mô hình để nghe lại |
| `whisper_beam_size` | 1 | 1 là nhanh nhất |
| `min_whisper_syllables` | 3 | Câu ngắn hơn không cần nghe lại |
| `max_cer` | 0,35 | Giảm xuống để soát gắt hơn, đổi lại đọc lại nhiều hơn |
| `retries` | 3 | Số lần đọc lại tối đa |

## `align`

### Độ dài lời dịch

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `syllables_per_second` | `null` | Cố định tốc độ đọc. `null` là tự đo |
| `min_syllable_ratio` | 0,85 | Mức sàn so với khung |
| `target_syllable_ratio` | 0,92 | Mức lý tưởng |
| `length_check_ratio` | 0,80 | Khi nhập bản dịch, chỉ báo câu ngắn hơn mức này |
| `shorten_target_speed` | 1,05 | Mức trần giả định đọc nhanh 1,05 lần |
| `pre_shorten` | `true` | Dịch tự động: rút gọn trước khi đọc |
| `pre_expand` ◆ | `true` | Dịch tự động: viết dài trước khi đọc. Tắt `pre_shorten` thì cả hai cùng tắt |
| `qc_retries` | 3 | Dịch tự động: số vòng chỉnh sau khi đọc |
| `min_words_factor` ◆ | 1,45 | Số âm tiết Việt tối thiểu cho mỗi từ Anh |

### Phân loại và tốc độ

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `expand_ratio` | 0,75 | R dưới mức này là quá ngắn |
| `slow_ratio` | 0,90 | R dưới mức này là hơi ngắn |
| `min_expand_slot` | 2,0 | Chỉ xét câu có khung từ 2 giây |
| `min_atempo` | 0,90 | Kéo chậm tối đa. 1.0 là tắt |
| `max_speed` | 1,15 | Tua nhanh tối đa bình thường |
| `hard_max_speed` | 1,45 | Trần khẩn cấp |
| `max_drift` | 1,0 | Được trễ tối đa bao nhiêu giây |
| `max_spill` | 0,30 | Được lấn sau giờ kết thúc bao nhiêu giây |

### Khoảng nghỉ

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `min_gap` | 0,18 | Nghỉ tối thiểu cơ bản |
| `smart_pause` | `true` | Nghỉ theo dấu câu và nhịp gốc |
| `pause.*` | 0,08 đến 0,60 | Mức nghỉ cho từng loại. Xem [bài 06](06-tai-tach-nhan-dang.md#các-loại-khoảng-nghỉ) |
| `distribute_internal_pauses` | `true` | Nới khoảng nghỉ giữa câu |
| `internal_pause_max_each` | 0,26 | Mỗi chỗ thêm tối đa |
| `internal_pause_max_total` | 0,85 | Cả câu thêm tối đa |
| `internal_pause_cap_final` ◆ | 0,55 | Không chỗ nghỉ nào dài hơn |
| `internal_pause_min_valley_ms` ◆ | 50 | Chỗ lặng phải dài từ mức này mới được nới |

### Mượn thời gian (GĐ 6)

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `dynamic_timeline` | `true` | Bật hoặc tắt |
| `max_borrow_sec` | 1,2 | Câu thường được dời tối đa |
| `anchor_pause` | 1,2 | Nghỉ từ mức này thì ghim mốc |
| `scene_detect` | `true` | Tìm chuyển cảnh |
| `scene_threshold` | 0,18 | Nhỏ hơn thì bắt nhiều chuyển cảnh hơn |
| `scene_adaptive` | `true` | Tự hạ ngưỡng với video ít biến động |
| `scene_fallback_threshold` | 0,06 | Hạ thấp nhất tới đây |
| `scene_fps` | 2,0 | Số khung hình mỗi giây được xem |
| `scene_min_interval` | 1,5 | Gộp các chuyển cảnh sát nhau |
| `scene_pre_window` ◆ | 0,35 | Chuyển cảnh trước lúc câu trước kết thúc bao nhiêu giây vẫn tính |
| `scene_post_window` ◆ | 0,65 | Chuyển cảnh sau đầu câu bao nhiêu giây vẫn tính |
| `dsp_workers` | 6 | Số luồng xử lý âm thanh |

### `align.qc`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `max_start_offset_ms` | 200 | Lệch bắt đầu ở mốc |
| `max_end_offset_ms` | 300 | Trễ kết thúc ở cuối khối |
| `max_borrow_offset_ms` | 1200 | Dời tối đa của câu thường |
| `max_excess_silence_ms` | 500 | Im lặng dư |
| `excess_silence_slot_ratio` | 0,08 | Câu dài được nới thêm 8% khung |
| `max_excess_silence_cap_ms` | 900 | Nhưng không quá mức này |
| `min_speed`, `max_speed` | 0,90 và 1,15 | Dải tốc độ đạt |

Nhóm này chỉ đổi **cách chấm điểm**, không làm video hay hơn. Nới ngưỡng để đạt 100% là tự lừa mình.

## `prosody`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `enabled` | `true` | Bật toàn bộ GĐ 7 |
| `contextual` ◆ | `true` | Dùng nhãn `delivery` và làm mượt câu nối |
| `adaptive_temperature` | `true` | Đổi độ biểu cảm theo câu |
| `temp_delta_excited` | 0,10 | Cộng thêm ở câu hào hứng |
| `temp_delta_calm` | −0,06 | Bớt đi ở câu trầm |
| `transfer_pitch` | `true` | Chuyển cao độ |
| `pitch_strength` | 0,35 | Lấy bao nhiêu phần độ lệch gốc |
| `max_pitch_semitones` | 1,5 | Dịch tối đa (bán cung) |
| `min_pitch_semitones` | 0,25 | Nhỏ hơn thì bỏ qua |
| `transfer_energy` | `true` | Chuyển âm lượng từng câu |
| `energy_strength` | 0,60 | Lấy bao nhiêu phần |
| `max_energy_db` | 3,5 | Tối đa (dB) |
| `transfer_energy_arc` | `true` | Chuyển đường âm lượng trong câu |
| `arc_strength` | 0,35 | Lấy bao nhiêu phần |
| `arc_max_db` | 1,5 | Tối đa (dB) |

## `separate`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `model` | `htdemucs` | Mô hình tách nhạc |
| `device` | `cuda` | Tự chuyển CPU khi không có card |
| `segment` | 7 | Độ dài mỗi đoạn xử lý, tối đa 7,8 giây. Giảm nếu hết bộ nhớ |
| `shifts` | 0 | Lớn hơn 0 thì tách kỹ hơn và chậm hơn theo số lần |

## `mix`

| Khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `original_volume` | 0,12 | Tiếng gốc ở `thuyet_minh` |
| `background_volume` | 1,0 | Nhạc ở `long_tieng` |
| `weak_background_volume` | 0,45 | Nền phòng khi video không có nhạc |
| `normalize_background` | `true` | Tự cân độ to của nhạc |
| `background_target_db` | −24 | Mức nhạc mục tiêu |
| `background_min_active_db` ◆ | −34 | Dưới mức này coi như không có nhạc |
| `duck_background` | `true` | Hạ nhạc khi có lời |
| `duck_threshold`, `duck_ratio`, `duck_attack`, `duck_release` | 0,02 / 4,0 / 40 / 350 | Xem [bài 11](11-tron-va-xuat-ban.md#hạ-nhạc-khi-có-lời) |
| `export_background` | `true` | Xuất `nhac_nen.m4a` |
| `voice_lufs` | −16 | Độ to của giọng Việt |
| `loudnorm_two_pass` | `true` | Đo trước rồi mới chỉnh |
| `sample_rate` | 48000 | Tần số lấy mẫu đầu ra |
| `audio_bitrate` | `192k` | Chất lượng âm thanh đầu ra |
| `embed_subtitles` | `true` | Nhúng phụ đề vào MP4 |
| `subtitle_max_chars` | 42 | Ký tự mỗi dòng |
| `subtitle_max_lines` | 2 | Số dòng mỗi phụ đề |
| `subtitle_min_duration` | 1,2 | Mỗi phụ đề hiện ít nhất (giây) |

Bài trước: [12. Tra cứu lệnh](12-tra-cuu-lenh.md) · [Mục lục](README.md) · Bài sau: [14. Tra cứu file dữ liệu](14-tra-cuu-file-du-lieu.md)
