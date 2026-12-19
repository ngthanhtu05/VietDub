# VietDub

Hướng dẫn cho agent làm việc trong toàn bộ kho mã. Giữ tiếng Việt có dấu và UTF-8 cho giao diện, thông báo, prompt và tài liệu. Xem [README](README.md) để cài đặt, [sổ tay](so-tay.md) để thao tác với video và [dub/cli.py](dub/cli.py) để xác định thứ tự xử lý thực tế.

VietDub lồng tiếng Việt cho video YouTube hoặc tệp trên máy. Mặc định nguồn là tiếng Anh, cả video dùng một giọng VieNeu v3 Turbo. Máy người dùng xử lý âm thanh và dựng MP4. Người dùng tự chuyển prompt sang ChatGPT hoặc Claude rồi nhập JSON trả về. Luồng này không cần khóa API.

## Ngữ cảnh hiện tại

- Giao diện, tài liệu và prompt dùng tiếng Việt. Giữ luồng thủ công, cấu hình theo video và dữ liệu đã biên tập khi nâng cấp. Dự án không cần frontend build hoặc dịch vụ LLM chạy nền.
- Studio có ba tab **Phòng thu**, **Dịch & IPA**, **Biên tập**. Sáu bước hiển thị trong Phòng thu mô tả tiến độ của video. Ba lượt ①–③ là các lần trao đổi với LLM. Khâu xử lý và điều kiện chạy lại do `build_stages` và `_run_pipeline_locked` quyết định.
- Những thay đổi gần nhất tập trung vào lối vào biên tập, bộ lọc câu và ngắt phụ đề khi xuất. Giữ nguyên quy tắc dịch, điều kiện dừng QC, mô hình giọng đọc, cách căn WAV và mức âm lượng. Sửa tên nút hoặc luồng thao tác thì cập nhật cả [README](README.md) và [sổ tay](so-tay.md).

## Chạy từ thư mục gốc trên Windows

```powershell
$env:PYTHONUTF8 = "1"
$py = ".\.venv\Scripts\python.exe"
& $py -m dub --help
& $py -m dub check
& $py -m pytest -q
```

- Dùng môi trường hiện có nếu có. Biến UTF-8 giúp `argparse` in tiếng Việt trên terminal dùng bảng mã cũ.
- Khi cài mới, theo đúng thứ tự trong README. Dùng Python 3.11, cài trước `torch` và `torchaudio` 2.5.1 CUDA 12.1, rồi cài với `-c constraints.txt -r requirements.txt`. Cài riêng `demucs==4.0.1 vieneu --no-deps` để tránh xung đột torchaudio và Gradio. Giữ `transformers<5`. Dùng `requirements-dev.txt` với cùng constraints để có pytest và httpx.
- Mở Studio bằng `start.bat` hoặc `& $py -m dub web` tại http://127.0.0.1:8765. Lần đầu tải mô hình cần mạng. Nếu thiếu FFmpeg hệ thống, có thể dùng bản từ `imageio-ffmpeg`.

## Điểm vào và cấu hình

- `dub/__main__.py` gọi `dub.cli.main`. Xem `build_stages` để biết đầu vào, đầu ra và cấu hình ảnh hưởng mỗi khâu. Xem `_run_pipeline_locked` để biết khi nào chạy lại hoặc tạm dừng.
- `dub/web.py:create_app` phục vụ FastAPI và `dub/web_ui.html` chứa HTML, CSS, JavaScript thuần. Không có bước build frontend. `JobManager` chạy một tiến trình CLI qua `sys.executable -u -m dub`. UI theo dõi `/api/jobs/current`. Khi đổi tác vụ, kiểm tra cả `api_jobs_run`, tham số CLI và nơi gọi trong HTML.
- Thứ tự ưu tiên từ thấp đến cao là `config.advanced.yaml` → `config.yaml` → `work/<id>/project.json` → cờ CLI được truyền rõ ràng. `read_config` gộp đệ quy, tìm `advanced_config` cạnh YAML chính và hỗ trợ cấu hình cũ một tệp. `work_dir` tương đối tính từ gốc ứng dụng.
- `--mode`, `--voice`, `--style` có thể lưu vào dự án. Dùng `persist=False` khi chỉ xem. Trong Studio, **Lưu** áp dụng cho video hiện tại, **Đặt làm mặc định** sửa YAML chung và cần giữ chú thích. Khi thêm tùy chọn riêng cho video, kiểm tra `PROJECT_CFG_KEYS`, `apply_project_config`, API và UI.

## Studio và biên tập

1. **Nhập video** và **Nhận diện** dùng dữ liệu nguồn. Từ **Dịch & IPA** có thể duyệt lời gốc trước khi **Dịch lời**. Sau khi nhập JSON, có thể chỉnh câu bằng tay ngay cả trước bước **Tạo giọng**.
2. **5 Biên tập** ở Phòng thu gọi `openEditor`, xóa truy vấn tìm kiếm và mở bộ lọc **Cần nghe lại** nếu có cảnh báo, nếu không thì mở **Tất cả**. Đây vẫn là lối vào hợp lệ sau **6 Xuất MP4**. Tab **Biên tập** (`sentences`) giữ bộ lọc và bản nháp khi đổi tab. `#91` tìm đúng ID. Trước khi nhập bản dịch, tab dẫn sang **Dịch & IPA**.
3. `projectStep` và `updateNavigation` dựa trên kết quả đã lưu. Số cạnh **Biên tập** đếm `rows[].manual_review`. Bộ lọc **Đối chiếu dịch** dùng `fidelity_issues` riêng. **Lọc thêm → Mượn nhịp** dùng trị tuyệt đối của `borrowed_sec` từ 0,08 giây. Đọc `qc_failed` trong danh sách dự án để phân biệt đã có cảnh báo với chưa tạo giọng.
4. **Lưu sửa đổi** gửi văn bản, ngữ điệu và `translation_revision`. **Dựng lại video** lưu rồi chạy `redo-tts-mix`. **Sửa bằng AI** cần QC hiện hành để tạo prompt. Mở bảng chỉ thay đổi giao diện. **Tạo và sao chép prompt** mới gửi POST `qc-fix-prompt`, **Áp dụng và kiểm tra lại** dùng `apply-partial` rồi chạy `review-qc`. Tránh làm mất bản nháp khi làm mới cùng dự án, xóa trạng thái riêng của dự án trước khi chuyển sang video khác.

## Luồng dữ liệu

Mỗi video có một thư mục dưới `work_dir`, mặc định là `work/<id>/`. Các đường dẫn đầu ra dưới đây tính từ thư mục video. `download.video_id` dùng mã YouTube hoặc tên tệp cục bộ đã chuẩn hóa, bỏ phần mở rộng. Hai tệp cùng tên ở hai thư mục có thể trùng dự án.

| Khâu | Mã trong `dub/` và dữ liệu |
| --- | --- |
| `download` | `download.py` dùng yt-dlp hoặc nhập tệp cục bộ. Tạo `video.mp4`, `audio.wav`, `meta.json` và có thể có `subs_en.vtt`. |
| `separate` | Chế độ `long_tieng` dùng Demucs trong `separate.py` để tạo `stems/vocals.wav` và `stems/no_vocals.wav`. `thuyet_minh` bỏ qua khâu này và trộn tiếng gốc ở mức mặc định 12%. |
| `asr` | `asr.py` ưu tiên phụ đề do người làm, nếu thiếu dùng faster-whisper, ưu tiên giọng đã tách khi có. `subtitles.py` đọc VTT. `vad.py` dùng Silero xác định khoảng nói và nghỉ. Xem `asr.json` và `vad.json`. |
| `segment` | `segment.py` chia và gộp câu theo từ, dấu câu và khoảng nghỉ. Xem `sentences.json`, `asr_review.json` và `source_review.py` khi sửa lời gốc. |
| `translate` | `translate.py` xuất prompt, nhập và đồng bộ bản dịch thủ công. Khâu này cần `translated.json`. `timing.py` dự báo độ dài theo giọng. Xem `timing_plan.json` và `manual/`. |
| `tts` | `textnorm.py` chuẩn hóa lời đọc, số và IPA. `tts.py` tổng hợp từng câu và kiểm tra lại bằng Whisper khi bật. `prosody.py` phân tích ngữ điệu. Xem `tts/0001.wav`, `tts/index.json`, `tts/rate.json`, `prosody.json`. |
| `align` | `timeline.py` tìm mốc cảnh và phân bổ thời gian giữa các câu trong cùng cụm. `align.py` căn WAV, xử lý nhịp nghỉ và tạo `timeline.json`. `qc.py` đánh giá thời gian và âm thanh trong `qc_report.json`. `fidelity.py` rà nghĩa, số liệu và thuật ngữ riêng. |
| `mix` | `mix.py` kiểm tra timeline, trộn giọng và nền, chuẩn hóa âm lượng và xuất bằng FFmpeg. `subtitles.py` chia dòng và căn phụ đề. Xem `out/dubbed.mp4`, `vi.srt`, `song_ngu.srt`, `en.srt` trong `out/` và `nhac_nen.m4a` khi bật xuất nền. Nếu MP4 bị khóa, kiểm tra `out/dubbed_new.mp4`. |

## Phụ đề khi xuất

- `mix.subtitle_entries` lấy lời Việt theo `tts.effective_text` và thời điểm đọc. `mix.write_subtitle_files` tạo ba SRT. Việt và song ngữ dùng timeline, tiếng Anh riêng dùng mốc nguồn. `out/vi_nhap.srt` là bản nháp ở lượt nhập dịch.
- `subtitles._break_cost` dùng chung khi xuống dòng và chuyển khung. Ưu tiên dấu câu, tránh tách cụm quen thuộc, số với đơn vị, phân số và tên viết hoa. Đây là quy tắc dựa trên từ và dấu câu. Tên lạ hoặc câu quá chật có thể vẫn bị ngắt. Giữ nguyên chữ, thứ tự và ID trong dữ liệu đầu vào.
- `_plan_cues` giới hạn số khung theo thời gian nói. `_partition` tính chỗ trống theo từng dòng. Mặc định `mix.subtitle_max_chars=42`, `subtitle_max_lines=2`, `subtitle_min_duration=1.2` trong `config.advanced.yaml`. Song ngữ dùng một dòng mỗi tiếng, mốc chung. Khi thiếu thời gian, `_fit_width` nới dòng để giữ đủ chữ. Không cắt giữa từ, không tạo khung chớp, không dùng lặng cuối để chia thêm khung.
- Thay quy tắc ngắt SRT thì tăng `subtitles.LAYOUT_VERSION`. Khóa `subtitle_layout` chỉ thuộc dấu vân tay `mix`. Giữ ba SRT trong `Stage.outputs`. Mở dự án cũ không tự ghi lại đầu ra. Khi cần áp dụng, dùng **Phòng thu → Lưu & xuất lại MP4** hoặc `--redo mix`. Sao lưu nếu người dùng có SRT chỉnh tay.

## Ba lượt thủ công

Ví dụ trong PowerShell, đặt `$src` thành URL hoặc đường dẫn video. Các tệp trao đổi nằm trong `manual/`. Python quản lý ID câu và mốc thời gian.

1. **Rà lời gốc, tùy chọn.** Chạy `& $py -m dub review-source $src --clip`, lưu `source_reply.txt` đúng `request_id`, dùng `--preview` trước `--apply`. Gộp, tách hoặc bỏ câu cần chọn ID rõ ràng. Giữ lời gốc đã duyệt khi chạy lại.
2. **Dịch, bắt buộc.** Chạy `& $py -m dub export-translate $src --clip`, dùng `prompt.txt`, lưu `reply.txt` đúng `source_id`, rồi chạy `& $py -m dub import-translate $src --run`. Nếu thiếu câu, xem `missing.txt`. Khi đổi định dạng, sửa đồng bộ [mẫu dịch](prompts/manual_translate.txt), phần tạo JSON mẫu, bộ phân tích và kiểm thử. Mẫu V2 ưu tiên mạch kể, giữ ý từng ID, số liệu, điều kiện và sắc thái. Giữ tên riêng trong `vi`, cách đọc trong `phonemes`, ngữ điệu trong `delivery`. Python tự tính âm tiết và độ dài.
3. **Sửa sau khi nghe, tùy chọn.** Xem `& $py -m dub qc-report $src --all`. Dùng `& $py -m dub fix-qc $src --clip`, lưu `qc_fix_reply.txt` rồi chạy `& $py -m dub fix-qc $src --apply --run`. Đối chiếu `qc_request.json`, phiên bản và tập ID được phép sửa. Tạo lại prompt khi đang chờ có thể làm phản hồi cũ mất hiệu lực.

`import-translate --run` và `fix-qc --apply --run` bật kiểm tra trước khi trộn. Với `--review-qc`, mã thoát 0 có thể là tạm dừng để biên tập. Kiểm tra trạng thái xuất trước khi báo đã có MP4. Chạy `& $py -m dub $src` để xuất với lời hiện tại khi người dùng muốn giữ lời.

## Bảo toàn dữ liệu và chạy lại

- Xem `run.log` và `stages.json` trước khi xử lý lỗi. Mỗi khâu lưu mã băm cấu hình cùng kích thước và thời điểm sửa đầu vào. Khi thay đổi phụ thuộc, cập nhật `Stage.inputs`, `outputs` và `fingerprint` tương ứng. Thay mã Python đơn thuần không tự làm mới cache. Dùng `--until segment`, `--redo mix` hoặc `--redo-from tts` tùy phạm vi cần thử.
- `sync.py` kiểm tra ID nguyên duy nhất và mốc giây hợp lệ. Câu nguồn có `text`, bản dịch có `en` và `vi`. Khi nguồn đổi, `sync_manual` dùng `match_translations` để giữ câu trùng nguyên văn. Câu lặp cần khớp thêm thời gian. Không ghép theo vị trí. Giữ sửa tay khi nhập bổ sung và chỉ yêu cầu dịch lại phần thiếu.
- Phân biệt lời hiển thị và lời đọc thực tế qua `tts.effective_text` và `shortened.json`. IPA chung ở `dub/assets/phonemes_en.csv`, IPA riêng ở `phonemes.json`. Khi đổi IPA, xác định câu bị ảnh hưởng bằng `affected_ipa_ids`. Kiểm tra khóa cache từng câu, WAV và `qc_complete` trước khi dùng lại.
- Sau khi sửa lời, kiểm tra `sync.mark_edited`, `pending_render.json` và `sync.render_state`. Giữ kiểm tra `validate_timeline` trước khi dùng lại hoặc trộn. Tránh hiển thị audio, QC hay MP4 cũ như kết quả hiện tại.
- Dùng `utils.work_lock` khi ghi dự án và `utils.write_json` để thay tệp nguyên tử. Giữ kiểm tra đường dẫn dự án, danh sách thư mục media cho phép và kiểm tra nguồn bắt đầu bằng `-` ở Web. Dùng `tmp_path` hoặc `work_dir` riêng khi thử. Trước khi chủ động chia lại câu hoặc xóa dự án, sao lưu lời gốc, bản dịch và IPA. Không đưa dữ liệu `work/`, mô hình, môi trường ảo hay bí mật vào Git.

## Điểm cần lưu ý khi tiếp tục

- Studio chặn tạo mới nếu trùng mã tệp cục bộ. Qua CLI, cùng tên ở hai thư mục hoặc thay nội dung ngay trên đường dẫn cũ vẫn có thể dùng nhầm cache. Khi nhập lại, `download.run` có thể xóa bản sao trong dự án trước khi có bản thay thế hợp lệ. Không thử tình huống này trên video đang dùng.
- Nếu FFmpeg xuất sang `dubbed_new.mp4` do khóa tệp, kiểm tra đường dẫn thực trong nhật ký. `sync.render_state` và trình phát Studio vẫn dựa vào `dubbed.mp4`. Lưu cấu hình trộn riêng có thể chưa làm trạng thái MP4 thay đổi.
- Tỷ lệ QC đo chất lượng kỹ thuật. Rà riêng chiều tăng giảm, mức so sánh, tỷ lệ và độ tự nhiên. `fidelity.check` có thể bỏ sót đảo nghĩa. Số câu `manual_review` và số câu cần viết lại trong prompt ③ có thể khác nhau.

## Chọn kiểm thử

Chạy `& $py -m pytest -q tests/test_pipeline_integrity.py` khi sửa đồng bộ hoặc cache. Chọn thêm theo phạm vi dưới đây và chạy toàn bộ bộ kiểm thử khi thay đổi ảnh hưởng nhiều khâu.

| Phạm vi | Tệp trong `tests/` |
| --- | --- |
| CLI, I/O, Web, khóa, cấu hình | `test_cli_and_io.py`, `test_web.py`, `test_misc.py` |
| Nguồn, dịch, phản hồi từng phần | `test_segment.py`, `test_manual_reviews.py`, `test_manual_pipeline.py`, `test_translate.py` |
| Độ dài, nhịp, QC | `test_manual_length.py`, `test_timing_review.py`, `test_align.py` |
| Phát âm, ngữ điệu, trộn và phụ đề | `test_textnorm.py`, `test_dubbing_quality.py`, `test_stage6_7.py`, `test_subtitles_split.py` |

Khi đổi Studio, thử dự án chưa dịch, đã dịch chưa có QC, đang chờ biên tập và đã xuất có hoặc không có cảnh báo. Kiểm tra cả màn hình hẹp và giữ bản sửa khi chuyển tab. Khi đổi SRT, tạo đầu ra tạm và đối chiếu lại toàn văn, mốc đầu cuối, thời lượng, chồng lấn, số dòng và cụm từ ở ranh giới khung.

Khi thay đổi chất lượng âm thanh, nghe thử một đoạn ngắn nếu có nguồn và mô hình phù hợp. So sánh cùng đầu vào, kiểm tra cả câu liền kề, nền và phụ đề. Báo rõ nếu chỉ chạy kiểm thử tự động.
