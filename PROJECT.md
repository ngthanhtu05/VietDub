# VietDub · Kiến trúc và dữ liệu

VietDub lồng tiếng Việt cho video YouTube hoặc tệp cục bộ. Mặc định nhận dạng tiếng Anh, dùng một giọng VieNeu v3 Turbo cho cả video và xuất MP4 trên máy. Người dùng chuyển prompt sang ChatGPT hoặc Claude rồi nhập JSON. Ứng dụng không cần khóa API hay dịch vụ LLM chạy nền.

[Quy tắc AI](AGENTS.md) · [Lý do kỹ thuật](DECISIONS.md) · [Tiến độ](HANDOFF.md) · [Cài đặt](README.md) · [Sổ tay thao tác](so-tay.md)

## Điểm vào và cấu hình

- **CLI** đi từ [dub/__main__.py](dub/__main__.py) tới `main` trong [dub/cli.py](dub/cli.py). `build_stages` khai báo phụ thuộc. `_run_pipeline_locked` quyết định chạy, bỏ qua, dừng hay yêu cầu người dùng can thiệp.
- **Studio** mở bằng [start.bat](start.bat) hoặc `python -m dub web` tại [127.0.0.1:8765](http://127.0.0.1:8765). `create_app` trong [dub/web.py](dub/web.py) phục vụ FastAPI và [dub/web_ui.html](dub/web_ui.html) dùng HTML, CSS, JavaScript thuần, không cần bước build.
- **Tác vụ** đi qua `POST /api/jobs/run` → `api_jobs_run` → `JobManager` → `sys.executable -u -m dub`. Studio đọc `/api/jobs/current`, đối chiếu mã tác vụ và dự án. CLI báo tiến độ qua `PROGRESS_MARKER` và trạng thái chờ qua `QC_PAUSE_MARKER`. Khi thêm tác vụ, kiểm tra cả HTML, API và tham số CLI.
- **Cấu hình** theo thứ tự ưu tiên tăng dần từ [config.advanced.yaml](config.advanced.yaml) → [config.yaml](config.yaml) → `work/<id>/project.json` → cờ CLI truyền rõ ràng. `read_config` gộp đệ quy, tìm `advanced_config` cạnh YAML chính và hỗ trợ YAML đơn. `work_dir` tương đối tính từ gốc ứng dụng.
- **Thiết lập theo video** do `PROJECT_CFG_KEYS` và `apply_project_config` quản lý, gồm chế độ, giọng, phong cách, ba mức âm lượng, mượn thời gian, ngữ điệu gốc và nhịp đọc tự nhiên. `--mode`, `--voice`, `--style` có thể được lưu. Dùng `persist=False` khi chỉ xem. **Lưu** áp dụng cho video hiện tại. **Đặt làm mặc định** sửa YAML chung và giữ chú thích qua `update_yaml_text`.
- Khi lưu cấu hình qua Studio, `_audio_updates` kiểm tra các công tắc là boolean và giá trị âm lượng chuyển được thành số hữu hạn trước khi giới hạn theo từng kênh. Dữ liệu sai kiểu trả HTTP 400 trước khi lưu vào YAML hoặc `project.json`.

## Tám khâu xử lý

Mỗi video có một thư mục riêng, mặc định `work/<id>/`. Đường dẫn dữ liệu dưới đây tính từ đó. Sáu bước trong **Phòng thu** biểu thị tiến độ người dùng nhìn thấy. Các lượt ①–③ là những lần trao đổi với LLM.

| Khâu | Xử lý | Tệp chính |
| --- | --- | --- |
| `download` | [download.py](dub/download.py) dùng yt-dlp hoặc nhập tệp cục bộ, kiểm tra hình và tiếng trước khi thay nguồn. | `video.mp4`, `audio.wav`, `meta.json`, có thể có `subs_en.vtt` |
| `separate` | [separate.py](dub/separate.py) dùng Demucs ở chế độ `long_tieng`. Chế độ `thuyet_minh` bỏ qua và giữ âm gốc mặc định 12%. | `stems/vocals.wav`, `stems/no_vocals.wav` |
| `asr` | [asr.py](dub/asr.py) ưu tiên phụ đề do người làm, sau đó faster-whisper với giọng đã tách khi có. [vad.py](dub/vad.py) dùng Silero tìm khoảng nói và nghỉ. | `asr.json`, `vad.json` khi có |
| `segment` | [segment.py](dub/segment.py) chia và gộp theo từ, dấu câu, khoảng nghỉ. [source_review.py](dub/source_review.py) quản lý lời đã sửa và duyệt. | `sentences.json`, `asr_review.json` |
| `translate` | [translate.py](dub/translate.py) kiểm tra và đồng bộ bản dịch nhập thủ công. [timing.py](dub/timing.py) dự báo độ dài dựa trên giọng. | `manual/`, `timing_plan.json`, `translated.json`, `phonemes.json` |
| `tts` | [tts.py](dub/tts.py) tạo WAV theo câu, kiểm tra bằng Whisper khi bật. [prosody.py](dub/prosody.py) phân tích ngữ điệu. | `tts/0001.wav`, `tts/index.json`, `tts/rate.json`, `prosody.json` |
| `align` | [timeline.py](dub/timeline.py) xác định mốc cảnh và phân bổ thời gian trong cụm. [align.py](dub/align.py) căn giọng và nhịp nghỉ. [qc.py](dub/qc.py) đánh giá kết quả. | `tts_fit/`, `timeline.json`, `qc_report.json` |
| `mix` | [mix.py](dub/mix.py) kiểm tra timeline, trộn giọng và nền, chuẩn hóa âm lượng và xuất qua FFmpeg. [exports.py](dub/exports.py) quản lý cả bộ đầu ra. | `export.json`, `out/dubbed.mp4`, ba SRT và tùy chọn `out/nhac_nen.m4a` |

## Hợp đồng dữ liệu ở ba lượt thủ công

Python giữ ID và thời gian. [sync.py](dub/sync.py) kiểm tra ID nguyên duy nhất, `0 ≤ start < end` tính bằng giây, lời nguồn `text` và bản dịch `en`, `vi`. Khi nguồn đổi, `sync_manual` dùng `match_translations` ghép nguyên văn, câu lặp phải khớp cả hai mốc. Chỉ yêu cầu dịch lại phần thiếu.

1. **① Rà lời gốc, tùy chọn.** `review-source` tạo `manual/source_prompt.txt`. Đối chiếu `request_id` trong `source_reply.txt`, xem `--preview` trước `--apply`. Gộp, tách hoặc bỏ câu cần chọn ID rõ ràng. `protected_source` giữ lời đã sửa hoặc duyệt khi chạy bình thường. `--redo segment` chủ động chia lại sau `backup_edits`. Khi đổi tên thư mục sao lưu gặp `PermissionError`, hàm thử lại tối đa bốn lần. Nếu vẫn lỗi, giữ thư mục `.tmp` và dừng trước khi thay lời gốc.
2. **② Dịch, bắt buộc.** `export-translate` tạo `manual/prompt.txt` theo [mẫu V2](prompts/manual_translate.txt). `import-translate` nhận `reply.txt` đúng `source_id`. Giữ ý, điều kiện, số liệu và sắc thái từng ID. Tên riêng nằm trong `vi`, IPA trong `phonemes`, ngữ điệu trong `delivery`. Python tính âm tiết. Khi đổi định dạng, sửa cả mẫu, JSON ví dụ, bộ tạo, bộ đọc và kiểm thử.
3. **③ Sửa sau khi nghe, tùy chọn.** `qc-report` xem kết quả. `fix-qc` tạo `manual/qc_fix_prompt.txt`, nhận `qc_fix_reply.txt` qua `--apply`. Kiểm tra QC hiện hành, `request_id`, phiên bản và ID được phép theo `manual/qc_request.json`. Tạo lại prompt có thể khiến phản hồi đang chờ mất hiệu lực.

**Dịch từng phần** dùng [translation_parts.py](dub/translation_parts.py). Studio mặc định gửi cả bài hoặc chia tối đa 20, 40, 80 câu mỗi phần. CLI có `--part-size`. Các phần có thể đến khác thứ tự. `manual/source.json` mô tả nguồn, `translation_pending.json` trong `manual/` giữ phần đã nhận, `missing.txt` liệt kê phần thiếu. Giữ bản dịch và IPA chính đến khi đủ câu. Đối chiếu `manual/imported.json` để bảo vệ sửa tay. Bản sao phiên nhập ở `backups/translations/`.

**Tính nhất quán khi nhập và biên tập.** [translation_transaction.py](dub/translation_transaction.py) lưu bản sao tạm và `pending_translation_import.json` trong thư mục video. Nhập phản hồi ②, ③ và đồng bộ lời giữ lại dùng `_FILES`. Sửa lời, sửa IPA và khôi phục lịch sử dùng `edit_only=True` với `_EDIT_FILES`, tránh ghi đè phản hồi trong `manual/`. Nhật ký cũ thiếu cờ này dùng đủ bộ tệp nhập dịch. CLI và API phục hồi dưới `work_lock` trước khi ghi tiếp. Khi thêm đầu ra, cập nhật danh sách tương ứng và kiểm thử lỗi ghi. Tệp `manual/translation_pending.json` riêng giữ các phần dịch đang chờ.

Khi nguồn đổi, `_carry_imported` chuyển mốc lời và ngữ điệu trong `manual/imported.json` theo kết quả `match_translations`, kể cả khi đổi ID. Mỗi khối phản hồi ② cần `source_id`. `manual/source.json` ghi `require_source_id` cho prompt mới. Ở ② và yêu cầu ③ có `strict`, `_validate_manual_block` kiểm tra câu trong `sentences` và cả bảng IPA nếu dùng tên cũ `ipa`. Không ép ID thập phân hoặc boolean sang số nguyên. CLI hỗ trợ [xác nhận JSON cũ](so-tay.md#nhập-json-cũ) qua `--legacy`.

## Studio và biên tập

- **Phòng thu** dùng `projectStep` và `updateNavigation` theo dữ liệu đã lưu. **5 Biên tập** gọi `openEditor`, xóa tìm kiếm, chọn **Cần nghe lại** nếu có cảnh báo, nếu không chọn **Tất cả**. Vẫn vào được sau **6 Xuất MP4**.
- **Dịch & IPA** cho phép duyệt nguồn, nhập JSON và sửa phát âm. Khi chưa dịch, tab **Biên tập** dẫn về đây. Có thể sửa lời ngay khi đã nhập dịch, trước khi tạo giọng.
- **Biên tập** giữ nháp và bộ lọc khi đổi tab. `#91` tìm chính xác ID. Số cạnh tab đếm `manual_review`. **Mượn nhịp** dùng trị tuyệt đối của `borrowed_sec` từ 0,08 giây. `qc_failed` có thể trống khi chưa có QC. Phân biệt **Đối chiếu dịch** (`fidelity_issues`), **Rà lời gốc**, **Rà giọng** và **Trong prompt ③**.
- **Nháp trình duyệt.** [Studio](dub/web_ui.html) ghi `localStorage` khi sửa lời Việt, ngữ điệu, cụm nhấn và IPA. Khóa có tiền tố `vietdub:editor:1:`, mã `draft_scope` và số ngẫu nhiên riêng cho lần mở video. Bản ghi giữ trường đã sửa, dữ liệu gốc của các câu liên quan, bảng IPA ban đầu và chuỗi đang gõ nếu có, phiên bản, thời điểm và các xung đột chưa giải quyết. Không lưu phản hồi ①–③, sửa nguồn hoặc JSON của phiên nhập dở. Khi khởi động, ưu tiên dự án có nháp mới nhất. Xem [cách khôi phục](so-tay.md#bản-nháp-trên-máy).
- **Khôi phục nháp.** `recoveryPlan` kiểm tra dự án, `source_revision`, câu và mốc, dùng `mergeDrafts` đối chiếu từng trường với bản đang lưu. Chỉ cho sao chép nếu không ghép an toàn, kể cả khi lời nháp làm mất cụm nhấn vừa được duyệt. Khi chọn khôi phục, đọc lại dự án, giữ các mục xung đột cho người dùng chọn và ghi bản nháp mới trước khi bỏ bản được chọn. Không tự lưu vào dự án hoặc chạy tác vụ. **Lưu sửa đổi** và **Lưu & Kiểm tra IPA** dọn riêng phần đã lưu, giữ chữ gõ thêm trong khi chờ.
- **IPA.** `parsePhonemes` yêu cầu đối tượng JSON. Ô trống có thể lưu cục bộ, chỉ `{}` biểu thị bảng rỗng. API từ chối yêu cầu thiếu bảng hoặc sai kiểu. Khi gặp 409, chỉ thử lưu lại sau khi đối chiếu nếu chưa có lần sửa mới theo `ipaEditVersion`. Phải xử lý nháp lời và IPA trước khi lưu lời gốc.
- **Lưu sửa đổi.** [API](dub/web.py) trả `draft_scope` trong danh sách và chi tiết dự án, tính từ đường dẫn đã phân giải và mã thư mục trên hệ thống tệp. Studio gửi `draft_scope` và `source_revision` khi lưu lời hoặc IPA. API kiểm tra dưới khóa nếu có, cùng `translation_revision` cho lời và `ipa_revision` cho IPA. **Hoàn tác** bỏ nháp của câu. [edit_history.py](dub/edit_history.py) khôi phục phiên bản đã lưu từ `backups/edits/`. **Dựng lại video** lưu rồi chạy `redo-tts-mix`.
- **Đổi video.** `selectProject` bỏ phản hồi cũ theo `state.selection`, rồi kiểm tra `hasUnsavedDrafts()` ngay trước khi thay video. Chọn lại video đang mở sẽ hủy yêu cầu chuyển còn chờ. Hủy chuyển giữ cả phần gõ thêm trong lúc chờ. Tải lại cùng video dùng `mergeDrafts`.
- **Phục hồi khi lưu lỗi.** `edit_history.writing` dùng chung mã cho nhật ký và bản lịch sử. Lưu lời bao gồm SRT nháp và lời đọc riêng. API lưu IPA gồm cả bước rà thuật ngữ. Chỉ truyền `history=False` cho `save_rows` hoặc `save_phonemes` khi đã ở trong giao dịch của thao tác bao ngoài.
- **Sửa bằng AI** chỉ mở bảng. **Tạo và sao chép prompt** mới gửi POST `qc-fix-prompt`. **Áp dụng và kiểm tra lại** gọi `apply-partial` rồi chạy `review-qc`.

## Lời đọc, nghe thử và QC

- `tts.effective_text` dùng `shortened.json` khi mã băm còn khớp `vi`. `reading_plan` đối chiếu số với `en`. [textnorm.py](dub/textnorm.py) và [bilingual.py](dub/bilingual.py) xử lý lời đọc và IPA. Từ điển chung ở [phonemes_en.csv](dub/assets/phonemes_en.csv), ghi đè riêng ở `phonemes.json`.
- `textnorm.UNIT_NAMES`, `UNIT_ALIASES` và `UNIT_PATTERN` dùng chung cho cách đọc và rà đơn vị. `fidelity._measurements` giữ hoa thường khi tách ký hiệu để phân biệt bit với byte. `tts.audit_terms` bỏ qua số kèm đơn vị đã được đọc bằng tiếng Việt.
- `textnorm.localize_numbers` dùng lời Anh để phân biệt dấu thập phân và nhận diện đơn vị của một mốc thời lượng rõ nghĩa. `english_durations` nhận cặp giờ–phút hoặc phút–giây viết bằng chữ, bằng số hoặc kết hợp. TTS, ước tính âm tiết khi sửa lời và rà nghĩa dùng chung cách hiểu đơn vị, giữ số phía Việt. `expand_numbers` đọc trọn IPv4 kèm cổng, ngày/tháng/năm, phân số và chuỗi tỷ lệ. Xem [quy tắc thời lượng và giờ](so-tay.md#số-và-đơn-vị).
- Trong [fidelity.py](dub/fidelity.py), `_dates` chuẩn hóa ngày đủ ba thành phần trước khi tách khoảng và phân số. `_measurements` ghi giá trị năm, tháng, ngày ghép theo thứ tự đó với nhãn `date`. `_swapped_values` đối chiếu số và đơn vị theo nhãn chung xuất hiện duy nhất cạnh phép đo, cho phép đổi thứ tự trình bày. Khi nguồn ghi rõ nhiều cặp đơn vị thời lượng và bản dịch chỉ ghi các mốc dạng `01:30`, `_duration_advice` gộp cảnh báo và đề nghị viết rõ đơn vị.
- `_compare_condition` đối chiếu `if` hoặc `unless` với “nếu” hoặc “trừ khi”. Khi tách được một điều kiện đơn, `_check_polarity` rà riêng vế kết quả. Nếu điều kiện ghép nhiều hành động, hàm rà cả câu. `_positive_requirement` nhận một số cách diễn đạt tương đương như “chỉ … khi …” khi khớp cả hành động và điều kiện. Gợi ý trong `fidelity_issues` không tự sửa lời, đổi khóa WAV hay thêm ID vào prompt ③. Xem [kiểm thử đối chiếu dịch](tests/test_translation_quality.py) và D023 trong [DECISIONS.md](DECISIONS.md).
- `tts.natural_reading` mặc định tắt. [rhythm.py](dub/rhythm.py) gợi ngắt theo thời gian có tiếng và nối ngữ điệu khi phù hợp. [emphasis.py](dub/emphasis.py) ưu tiên cụm nhấn tay 1–8 từ. Khi căn, nếu Whisper không xác định được mốc đủ tin cậy thì giữ giọng cũ. Không ghi dấu ngắt tự động vào lời dịch.
- `tts.vieneu.seed` tùy chọn. Khi đặt, `Synth._key` và dấu vân tay TTS dùng `SEED_VERSION`. Bộ tạo đọc từng câu với cùng seed như bản thử. Lần thử lại thứ n dùng seed gốc cộng 1.000 × n theo modulo 2⁶⁴. `tts/index.json` ghi seed của WAV được chọn. Khi không đặt seed, lần đọc đầu vẫn ghép lô.
- `tts.voice_runtime` xác định bộ tạo, thiết bị và `precision` trước khi nạp mô hình. Với `auto`, kiểm tra CUDA để phân biệt PyTorch trên GPU và ONNX trên CPU. Dùng cùng kết quả trong `VieNeuEngine.signature`, `cli._tts_fingerprint` và `preview.VoicePreview`. Khóa WAV cũ thiếu thông tin này cần tạo lại một lần khi dựng. Sau đó chỉ tạo lại những câu có đầu vào thay đổi hoặc không còn WAV hợp lệ.
- Khi bật `dynamic_timeline` và `smart_pause`, [timeline.py](dub/timeline.py) tính tốc độ có xét thời gian nghỉ VAD. Sau xử lý WAV và trước QC, `balance_pauses` phân bổ lại khoảng trống theo thời lượng thật, giữ mốc ghim. `PAUSE_VERSION` và `prosody.CONTOUR_VERSION` nằm ở dấu vân tay `align` khi áp dụng. Phiên bản đường cao độ và ID nhấn tay cũng tham gia chữ ký `prosody.json`.
- [preview.py](dub/preview.py) dùng bản nháp để nghe một câu hoặc cùng câu kề, tách bản thử khỏi WAV chính. Bản thử chưa căn, chưa qua QC và chưa trộn nền. `render_mix_preview` trong Web dành cho thử bộ trộn.
- [mix.py](dub/mix.py) chuyển số đo loudnorm hai lượt cho `exports.publish` để lưu cùng chữ ký giọng trong `export.json` ở trường `loudnorm` tùy chọn. `preview_loudnorm` kiểm tra kích thước, thời điểm sửa và thiết lập trước khi dùng lại. Nếu phải đo, Studio giữ số đo trong RAM và trả `full_track_measured` qua `preview-mix`. Khi tắt hai lượt hoặc thiếu số đo, giao diện báo mức ước lượng.
- [voice_review.py](dub/voice_review.py) gợi ý nghe lại WAV đã căn. [fidelity.py](dub/fidelity.py) gợi ý rà nghĩa, số và thuật ngữ. Các gợi ý này độc lập với điều kiện dừng QC. Không suy chất lượng bản dịch từ tỷ lệ QC.
- `import-translate --run` và `fix-qc --apply --run` bật kiểm tra trước khi trộn. `--review-qc` có thể trả 0 khi còn câu cần sửa ở lượt ③. Số câu này có thể khác số `manual_review`. Khi giữ lời và chạy không có cờ này, vẫn phải bảo đảm giọng không vượt thời lượng video.

### Đối chiếu hình và lời trong Studio

- Khi mở dự án, [web.py](dub/web.py) gọi [visual_review.review](dub/visual_review.py) nếu có bản dịch và timeline còn phù hợp. Kết quả gồm `visual_revision` của dự án và `visual_review` trên từng câu xem được. Bộ lọc **Xem lại hình** chỉ lấy `flagged`. Xem [cách thao tác](so-tay.md#đối-chiếu-hình-và-lời).
- `analyze` ghép timeline theo ID, xếp theo mốc gốc và xét lời Việt hiệu lực. `offset_ms` là mốc bắt đầu WAV trừ mốc nguồn. `drift_ms` dùng để chọn gợi ý, trừ lặng đầu đo được bằng `vad.with_pauses` khi đọc muộn. Chỉ đọc cảnh từ `anchors.json` khớp dấu tệp video và `timeline.scene_config`. Không quét lại cảnh lúc mở.
- `POST /api/project/{vid}/preview-visual` nhận `id`, `revision`. Dưới `work_lock`, [preview.visual_clip](dub/preview.py) đối chiếu lại `sync.render_state`, `sync.validate_timeline(..., for_review=True)`, đường dẫn và phiên xem. FFmpeg ghép hình gốc và WAV của tối đa ba câu trong thư mục tạm. Phản hồi `video/mp4` có `Cache-Control: no-store`, mốc tuyệt đối `X-VietDub-Start-Ms` và `X-VietDub-End-Ms`. Khi đóng, Studio hủy yêu cầu, bỏ URL tạm và mốc tự đặt.
- Không thêm khâu dựng, dấu vân tay hay dữ liệu lưu lâu dài. `export_blocked` vẫn chặn xuất khi giọng vượt cuối video. Xem D026 trong [DECISIONS.md](DECISIONS.md).

## Chạy lại và xác định kết quả hiện hành

1. Xem `run.log`, `stages.json` và cấu hình hiệu lực. `download.video_id` dùng tên tệp chuẩn hóa hoặc mã YouTube, thêm `yt_` nếu mã bắt đầu bằng `-` hoặc `_`. `check_source` đối chiếu đường dẫn, dung lượng và thời điểm sửa tệp cục bộ. Dùng mã dự án để tiếp tục với bản đã nhập khi tệp ngoài di chuyển.
2. `_stamp` lưu mã băm cấu hình và kích thước, thời điểm sửa đầu vào. `stage_problem` kiểm tra thêm đầu ra. Sửa Python thường không tự làm mới cache. Kiểm tra phụ thuộc cụ thể, kể cả `bilingual.py` ở TTS và phiên bản thuật toán. Có thể giới hạn bằng `--until segment` hoặc buộc chạy bằng `--redo mix`, `--redo-from tts`.
3. `sync.mark_edited` ghi `pending_render.json`. Kiểm tra `tts.affected_ipa_ids`, `cli.tts_changes`, khóa từng câu, `current_wav` và `qc_complete`. `sync.render_state` trả `next_stage`, `reason`, `dirty_ids` và trạng thái bản xuất. Chỉ đổi mức nền có thể giữ nguyên WAV và QC. `require_current_qc` kiểm tra trước thao tác QC.
4. `exports.publish` ghi `export.json` sau khi chuẩn bị cả bộ. `pending_export.json` hỗ trợ phục hồi. Nếu tệp bị khóa, tên thực có thể là `dubbed_new.mp4` hoặc `nhac_nen_new.m4a`. Đọc `exports.video_path` và `exports.outputs`, kiểm tra `exports.current`. Dự án cũ thiếu thông tin cần đối chiếu thêm. Mở dự án không tự xuất lại.

## Phụ đề

`mix.subtitle_entries` lấy lời Việt hiệu lực và thời điểm đọc. `mix.subtitle_parts` chia khung chung cho xem trước và xuất, giữ ID cùng chữ của từng ngôn ngữ kể cả khi xuống nhiều dòng. `subtitle_cues` ghép các phần cho `write_subtitle_files`. Trong `out/`, `vi.srt` và `song_ngu.srt` dùng timeline, `en.srt` theo mốc nguồn. `vi_nhap.srt` là bản nháp khi nhập dịch.

`POST /api/project/{vid}/preview-subtitles` trả `aligned`, `tracks` và `cps_limit` (20). Trong từng khung, `cps` ánh xạ `vi` hoặc `en` sang ký tự/giây và `fast_languages` liệt kê các tiếng vượt mốc trước khi làm tròn số hiển thị. `issues` vẫn dành cho độ dài và mốc thời gian. [preview.py](dub/preview.py) tính trên khoảng hiện của khung SRT đến mili giây. [Studio](dub/web_ui.html) lọc tại chỗ. Không ghi các gợi ý này vào QC, prompt ③ hay dữ liệu dựng.

Trong [subtitles.py](dub/subtitles.py), `_break_cost` và `_partition` ưu tiên giữ cụm từ, tên, phân số, số kèm đơn vị, tránh để từ nối và mạo từ ở cuối rồi xét dấu câu và cân dòng. `_plan_cues` giới hạn số khung theo thời gian nói, `_fit_width` nới dòng khi thiếu chỗ. Mặc định 42 ký tự, hai dòng, tối thiểu 1,2 giây khi chia. Song ngữ mặc định một dòng mỗi tiếng, có thể bật `mix.subtitle_wrap_bilingual_overflow`. Giữ đủ chữ và thứ tự, không cắt giữa từ hoặc dùng lặng cuối để chia thêm khung.

Từ bố cục 5, `_bounds_ms` tính mốc trong câu bằng mili giây cho cả ba bản. Xem trước và ghi SRT dùng chung `srt_span_ms` để đảm bảo thời lượng dương sau khi làm tròn. `_bilingual_bounds` dời mốc theo phần dài hơn ở mỗi khung. Khi thiếu thời gian, `_share_time` giữ các mức tối thiểu rồi phân phần còn lại theo số ký tự. Chỉ khung cuối được tính cả lặng cuối câu.

`_bilingual_plan` thử chia lại tiếng Anh rồi tiếng Việt theo thời gian cần cho tiếng kia. Nếu vẫn thiếu, `_paired_cut` tìm cách dời cùng một ranh giới ở cả hai tiếng để cả câu đạt `CPS_LIMIT` dùng chung với xem trước. Xem D025 trong [DECISIONS.md](DECISIONS.md) và [đối chứng đợt 7.1](docs/ket-qua-chat-luong-dot-7-1.md).

Đổi cách ngắt thì tăng `subtitles.LAYOUT_VERSION`. Giữ `subtitle_layout` riêng ở `mix` và cả ba SRT trong đầu ra. Bản sửa ngoài được sao lưu trong `backups/subtitles-*/` khi cần thay. Áp dụng cho video cũ bằng **Lưu & xuất lại MP4** hoặc `--redo mix`.

## Môi trường và kiểm thử

Cài theo [README](README.md). Dùng Python 3.11, cài torch và torchaudio 2.5.1 CUDA 12.1 trước, tiếp đến [requirements.txt](requirements.txt) với [constraints.txt](constraints.txt), sau đó `demucs==4.0.1 vieneu --no-deps`. Giữ `transformers<5`. [requirements-dev.txt](requirements-dev.txt) dùng cùng constraints. Lần đầu tải mô hình cần mạng. Có FFmpeg dự phòng từ `imageio-ffmpeg`.

Chọn tệp trong [tests/](tests/) và chạy theo [AGENTS.md](AGENTS.md).

[Kiểm thử chuyển video](tests/test_studio_browser.py) dùng Chrome và gói Python `playwright` tùy chọn. Pytest bỏ qua tệp này nếu thiếu gói. Có thể cài riêng bằng `& $py -m pip install --target build/test-browser-deps playwright`, đặt `$env:PYTHONPATH = (Resolve-Path build/test-browser-deps).Path` rồi chạy `& $py -m pytest -q tests/test_studio_browser.py`. Các yêu cầu của trình duyệt đi qua TestClient và chỉ truy cập dự án tạm.

| Phạm vi | Tệp kiểm thử |
| --- | --- |
| CLI, Web, cấu hình, khóa | `test_cli_and_io.py`, `test_web.py`, `test_misc.py` |
| Bảo toàn dữ liệu, đồng bộ, cache, xuất | `test_project_safety.py`, `test_pipeline_integrity.py`, `test_export_state.py` |
| Nguồn, dịch, phản hồi, khôi phục | `test_segment.py`, `test_manual_reviews.py`, `test_manual_pipeline.py`, `test_translate.py`, `test_translation_parts.py` |
| Thời lượng, căn, QC | `test_manual_length.py`, `test_timing_review.py`, `test_align.py` |
| Rà nghĩa, lời đọc, nhấn, nhịp, nghe thử, lịch sử | `test_translation_quality.py`, `test_textnorm.py`, `test_voice_seed.py`, `test_expression.py`, `test_rhythm.py`, `test_editor_tools.py` |
| Đối chiếu hình với WAV, mốc cảnh và thao tác Studio | `test_visual_review.py`, `test_studio_browser.py` |
| Chất lượng giọng, trộn, phụ đề | `test_dubbing_quality.py`, `test_stage6_7.py`, `test_subtitles_split.py` |
