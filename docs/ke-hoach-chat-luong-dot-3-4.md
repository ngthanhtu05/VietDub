# VietDub · Kế hoạch nâng chất lượng đợt 3 và 4

**22/12/2026 · Đã hoàn thành đợt 3 và đợt 4.**

[Báo cáo đợt 3](ket-qua-chat-luong-dot-3.md) ghi số đo, mẫu nghe, kết quả kiểm thử và các giới hạn đã xác định.

[Báo cáo đợt 4](ket-qua-chat-luong-dot-4.md) ghi danh mục tám đoạn đối chứng, tốc độ từng ngôn ngữ, so sánh 15 SRT và phân loại các gợi ý biên tập.

Kế hoạch này tiếp nối [báo cáo rà soát](ra-soat-chat-luong-2026-12-22.md), sau đợt 1 bảo vệ bản dịch (`823e141`) và đợt 2 cải thiện dịch, phát âm (`4a7db61`). [Kế hoạch cải thiện trước đây](../ke-hoach-cai-thien.md) đã hoàn thành và dùng số đợt riêng.

## Đợt 3 · Nâng độ tự nhiên của giọng đọc

### 3.1. Đo trước khi sửa

- [x] Kiểm tra Git, cấu hình hiệu lực và `sync.render_state`. Dùng hai thư mục thử riêng, cùng nguồn, giọng, lời và IPA. Ghi phiên bản mã, thiết bị, cấu hình, thời gian xử lý và số WAV tạo lại.
- [x] Nếu còn video Docker 71 câu, nghe cụm 27–29, 57–59 và 66–68 cùng hình, tiếng gốc và tiếng Việt. Lần rà trước có 10 khóa TTS khác bản xuất cũ. Đo lại trên bản sao bằng mã hiện tại trước khi chỉnh thuật toán.
- [x] Ghi mốc đầu cuối, tốc độ, thời gian mượn, khoảng lặng sau câu và mốc cảnh. Phân biệt nghỉ có chủ ý, lặng theo VAD và khoảng nghỉ chèn khi căn.

| Mẫu từ bản xuất cũ | Khoảng cách mốc gốc | Nghỉ sau căn | Dư lặng theo QC |
| --- | ---: | ---: | ---: |
| Sau câu 28 | 382 ms | 1.020 ms | 638 ms |
| Sau câu 58 | 160 ms | 1.113 ms | 813 ms |

### 3.2. Kiểm soát khả năng tái tạo giọng khi đặt seed

- [x] Viết kiểm thử tái hiện trường hợp đặt seed 42, tạo theo lô rồi đổi sang 43. Kiểm tra seed thực truyền vào mô hình, seed trong `tts/index.json` và khóa WAV.
- [x] Đối chiếu `Synth._key`, `Synth.ensure`, `synth_many` và lần đọc lại sau QC trong [tts.py](../dub/tts.py) với [preview.py](../dub/preview.py). Xác định cách gán seed ổn định theo câu khi thay kích thước lô hoặc chỉ dựng lại một phần.
- [x] Thử một câu, nhiều câu, đổi thứ tự lô và sửa riêng một câu. Kiểm tra đổi seed có tác dụng, giữ khả năng dùng lại cache cũ khi không đặt seed. Ghi rõ mức lặp lại thực tế trên thiết bị đã thử.

### 3.3. Cải thiện khoảng nghỉ và ngữ điệu

- [x] Đối chiếu [rhythm.py](../dub/rhythm.py), [vad.py](../dub/vad.py), [prosody.py](../dub/prosody.py), [timeline.py](../dub/timeline.py) và [align.py](../dub/align.py). Xác định chỗ phát sinh lặng dư trước khi chỉnh.
- [x] Thử câu nối ý, cuối đoạn, câu hỏi, câu có cụm nhấn tay và câu sát mốc cảnh. So sánh khi bật và tắt **Nhịp đọc tự nhiên**. Giữ nhịp nghỉ có chủ ý, tránh thêm chữ để lấp lặng.
- [x] Nghe trước và sau trên cùng đoạn, cả câu kề, âm cuối, cao độ, nền và phụ đề. Kiểm tra chồng tiếng, cắt âm cuối, mượn qua mốc cảnh và vượt thời lượng video. Giữ ngưỡng dừng QC.

### 3.4. Đồng nhất mức âm nghe thử với bản xuất

- [x] So sánh `render_mix_preview` trong [web.py](../dub/web.py) với `measure_loudnorm` và `build_mix_filter` trong [mix.py](../dub/mix.py). Thử lại ba đoạn 6 giây có mức âm khác nhau và bốn đoạn 15 giây bắt đầu ở giây 25, 198, 361, 409 của mẫu Docker nếu còn nguồn.
- [x] Dùng chung số đo loudnorm toàn bài khi phù hợp. Đo lại khi `vi_voice.wav` hoặc thiết lập chuẩn hóa thay đổi. Nếu chỉ có thể ước lượng, thông báo rõ trong Studio.
- [x] Đo chênh lệch trên cùng đoạn đã giải mã, nghe giọng và nền ở hai chế độ trộn. Thử nền yếu, nhạc và tiếng gốc. Giữ mức âm mặc định. Khi chỉ đổi mức trộn, kiểm tra số WAV câu tạo lại bằng 0 nếu các đầu vào khác còn hợp lệ.

**Nghiệm thu đợt 3** bằng mẫu nghe trước và sau, bảng số đo, kết quả kiểm thử và phần chưa xác minh. Ưu tiên `test_rhythm.py`, `test_align.py`, `test_expression.py`, `test_editor_tools.py`, `test_export_state.py` và `test_pipeline_integrity.py`. Nếu người dùng chỉ yêu cầu đợt 3, dừng sau khi bàn giao đợt này.

## Đợt 4 · Phụ đề, QC và bộ video đối chứng

### 4.1. Lập bộ mẫu cố định

- [x] Chọn video kỹ thuật có thuật ngữ Việt–Anh, hội thoại, bài giảng có số liệu và video có nhạc. Tận dụng lại các đoạn đối chứng đợt 3.
- [x] Ghi mã mẫu, mốc đoạn, cấu hình, phiên bản mã, vấn đề cần quan sát và kết quả mong đợi. Giữ video, WAV, bản dịch riêng và mô hình ngoài Git. Dùng dữ liệu tổng hợp cho kiểm thử tự động.

### 4.2. Đo tốc độ đọc phụ đề

- [x] Trong [preview.py](../dub/preview.py), tính số ký tự sau khi chuẩn hóa khoảng trắng, kể cả dấu cách, chia cho thời gian hiện khung. Tính riêng tiếng Việt và tiếng Anh trong khung song ngữ. Xử lý an toàn mốc lỗi hoặc thời lượng bằng 0.
- [x] Trong [Studio](../dub/web_ui.html), hiển thị tốc độ, ngôn ngữ, ID câu và mốc khung. Cho lọc khung khó đọc rồi quay lại câu để sửa. Phân biệt mốc dự kiến với mốc đã căn.
- [x] Thử dùng mốc **trên 20 ký tự/giây** để gợi ý biên tập. Chưa dùng mốc này làm điều kiện dừng xuất. Bản Docker cũ có 28/129 khung Việt, 36/236 khung song ngữ tính riêng dòng Việt và 23/129 khung Anh vượt mốc. Đo lại trên phiên bản đang thử.
- [x] Đối chiếu ba SRT về toàn văn, thứ tự, mốc đầu cuối, số dòng, độ dài, cụm từ, khung chớp và chồng lấn. Chỉ cân nhắc đổi thuật toán chia sau khi xem mẫu. Nếu đổi, tăng `subtitles.LAYOUT_VERSION` và chỉ làm mới `mix`.

### 4.3. Đánh giá từng mặt chất lượng

- [x] Đánh giá riêng **phát âm** qua IPA và nghe lại, **nhịp đọc** qua tốc độ và khoảng nghỉ, **độ chính xác bản dịch** qua nghĩa và số liệu, **đồng bộ hình ảnh** qua độ lệch mốc và chuyển cảnh. Ghi thêm tốc độ đọc phụ đề theo ngôn ngữ.
- [x] Đối chiếu [qc.py](../dub/qc.py), [voice_review.py](../dub/voice_review.py) và [fidelity.py](../dub/fidelity.py). Tách cảnh báo kỹ thuật, gợi ý rà giọng, đối chiếu dịch và tập ID gửi prompt ③. Ghi cả báo nhầm và lỗi bị bỏ sót.
- [x] Chạy cùng bộ mẫu trước và sau. Với mỗi vấn đề, ghi mẫu, ID, mốc, số đo trước và sau, nhận xét khi nghe hoặc xem và kết luận. Kiểm tra Studio trên màn hình rộng, hẹp và các trạng thái dự án theo [AGENTS.md](../AGENTS.md).

**Nghiệm thu đợt 4** bằng bộ mẫu dùng lại được, báo cáo so sánh từng mặt và kiểm thử hồi quy. Ưu tiên `test_subtitles_split.py`, `test_stage6_7.py`, `test_editor_tools.py`, `test_translation_quality.py`, `test_timing_review.py` và `test_web.py`.

## Khi kết thúc mỗi đợt

Chạy bộ kiểm thử đầy đủ theo [AGENTS.md](../AGENTS.md). Đánh dấu các mục đã xác minh trong kế hoạch này. Cập nhật [HANDOFF.md](../HANDOFF.md) với kết quả, giới hạn và bước còn lại. Nếu thay kiến trúc hoặc chốt phương án kỹ thuật, cập nhật [PROJECT.md](../PROJECT.md) và [DECISIONS.md](../DECISIONS.md). Nếu thay cách thao tác, cập nhật [README](../README.md) và [sổ tay](../so-tay.md).
