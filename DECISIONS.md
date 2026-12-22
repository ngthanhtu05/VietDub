# VietDub · Quyết định kỹ thuật

[Quy tắc AI](AGENTS.md) · [Kiến trúc hiện tại](PROJECT.md) · [Bàn giao](HANDOFF.md)

Các mục dưới đây ghi lựa chọn đã áp dụng, lý do và hệ quả cần cân nhắc khi sửa. Ngày kèm mã Git là mốc có bằng chứng trong lịch sử. Mục ghi “bản làm việc” dùng ngày đối chiếu tại máy, có thể chứa mã chưa commit. Các mục còn hiệu lực cho đến khi có mục thay thế.

## D001 · Dịch thủ công và dựng trên máy

**2026-12-18 · `a5eb813`, `21775d3`**

Người dùng chuyển prompt và JSON giữa VietDub với ChatGPT hoặc Claude. Python giữ ID, mốc giờ và kiểm tra phản hồi. Cả video dùng một giọng VieNeu v3 Turbo. Quy trình này cho phép người dùng duyệt lời và dựng tại máy mà không phải cấu hình khóa API.

Lượt ② bắt buộc. Lượt ① và ③ có thể bỏ qua. Khi thay đổi định dạng, [mẫu dịch](prompts/manual_translate.txt), mã nhập và kiểm thử phải thống nhất. Giữ cách viết tên riêng trên phụ đề và tách cách đọc qua IPA.

## D002 · Thiết lập chung và lựa chọn riêng cho từng video

**2026-12-19 · `3804f5b`**

Một video có thể cần giọng, mức nền và phong cách khác các video còn lại. [CLI](dub/cli.py) gộp YAML nâng cao và thường dùng, sau đó áp dụng cấu hình riêng và cờ người dùng truyền rõ ràng.

Lưu trong Phòng thu chỉ tác động đến dự án đang mở. Đặt mặc định có thể ảnh hưởng các dự án chưa ghi đè giá trị đó. Lệnh chỉ xem phải tránh ghi cấu hình. Đổi phong cách prompt không được làm mất lời đã duyệt.

## D003 · Dùng chung mốc cảnh cho ngữ điệu và căn giờ

**2026-12-19 · `9456653`**

Câu dài có thể tận dụng thời gian còn trống của câu kề trong cùng cụm. Dùng chung mốc cảnh trong [timeline.py](dub/timeline.py), TTS và căn giờ để tránh nối ngữ điệu hoặc mượn nhịp qua chỗ chuyển cảnh.

Khi sửa cách chọn mốc, kiểm tra cả câu liền kề, dự báo thời lượng, khóa tái sử dụng và WAV sau căn. Một thay đổi ở một câu có thể dịch chuyển câu khác.

## D004 · Chia phụ đề ở khâu trộn

**2026-12-19 · `2e6fc8a`, bổ sung `56b36de`**

Phụ đề Việt cần bám thời điểm thực sự đọc. Việc đổi cách xuống dòng không cần tạo lại giọng. [subtitles.py](dub/subtitles.py) chia theo thời gian nói, ưu tiên giữ trọn chữ và cụm từ. Khi thiếu thời gian, mặc định có thể vượt chiều rộng. Song ngữ có tùy chọn xuống thêm dòng.

Chỉ đưa `LAYOUT_VERSION` vào dấu vân tay `mix`. Giữ ba SRT trong bộ đầu ra và dùng cùng cách chia khi xem trước. Dự án cũ chỉ áp dụng quy tắc mới khi xuất lại.

## D005 · Xác minh nguồn và bảo vệ lời đã sửa

**2026-12-19 · `5ec16fa`, bổ sung `56b36de`**

Hai tệp khác nhau có thể cùng mã dự án. [download.py](dub/download.py) xác minh nguồn trước khi thay bộ tệp và cho phép tiếp tục bằng mã dự án với bản sao đã nhập. Nhập qua thư mục tạm giúp phục hồi khi FFmpeg lỗi hoặc tiến trình bị dừng.

Chạy lại bình thường giữ lời đã duyệt hoặc sửa tay. Chủ động chia lại cần sao lưu. [sync.py](dub/sync.py) giữ bản dịch theo nguyên văn, bắt buộc khớp thêm thời gian với câu lặp. Trường hợp không đủ căn cứ phải dịch bổ sung. Xem [kiểm thử bảo toàn dự án](tests/test_project_safety.py).

## D006 · Phân biệt bản xuất đã lưu với bản còn khớp đầu vào

**2026-12-19 · `5ec16fa`**

Windows có thể khóa tệp đang phát. [exports.py](dub/exports.py) chuẩn bị cả bộ đầu ra và ghi tên thực tế vào `export.json`. Trình phát, tải xuống và kiểm tra cache cùng dựa vào bản ghi này. Không chọn tệp bằng cách tìm tên mới nhất hoặc đuôi `_new`.

`render_state` và `stage_problem` đối chiếu dữ liệu với cấu hình hiện hành. Có thể xem bản cũ khi cần dựng lại. Chỉ đổi âm lượng có thể giữ giọng và QC, còn khi đổi giọng phải đánh giá lại WAV và căn giờ. Xem [kiểm thử trạng thái xuất](tests/test_export_state.py).

## D007 · Lưu riêng phản hồi từng phần và đối chiếu phiên bản

**2026-12-19 · `5ec16fa`, `56b36de` · mở rộng ở bản làm việc ngày 2026-12-22**

Bản dịch dài có thể đến sai thứ tự, lặp hoặc bị gián đoạn. [translation_parts.py](dub/translation_parts.py) lưu phần đã nhận theo nguồn và tập ID, giữ bản dịch chính đến khi đủ câu. Khi nhập lại hoặc có hai cửa sổ cùng sửa, đối chiếu phiên bản để giữ các sửa đổi độc lập và báo xung đột.

Bản sao phiên nhập tách khỏi lịch sử biên tập. Khi phục hồi sang nguồn khác chỉ giữ câu trùng ID, chữ và cả hai mốc. Bỏ IPA của bản sao nếu khác nguồn hoặc chỉ khôi phục được một phần. Nháp chưa gửi vẫn có thể mất nếu đóng trang.

## D008 · Tách cảnh báo biên tập khỏi điều kiện dừng xuất

**2026-12-19 · `5ec16fa` · mở rộng ở bản làm việc ngày 2026-12-22**

Nghe lại âm thanh, rà nghĩa và viết lại lời là các việc khác nhau. [qc.py](dub/qc.py) đánh giá kỹ thuật. [fidelity.py](dub/fidelity.py) và [voice_review.py](dub/voice_review.py) chỉ gợi ý chỗ cần kiểm tra. Các quy tắc này có thể bỏ sót hoặc cảnh báo nhầm.

Giữ riêng số câu `manual_review` và tập câu cần sửa trong prompt ③. Khi bật `--review-qc`, tập cần sửa quyết định việc chờ trước khi trộn. Không nới ngưỡng QC để tăng tỷ lệ đạt. Kể cả khi bỏ qua lượt ③, timeline vẫn phải hợp lệ.

## D009 · Tách bản nghe thử khỏi dữ liệu đã dựng

**2026-12-22 · bản làm việc · [kiểm thử biên tập](tests/test_editor_tools.py)**

Người dùng cần nghe một thay đổi trong ngữ cảnh trước khi lưu. [preview.py](dub/preview.py) dùng chung cách chuẩn bị lời đọc với TTS chính, có thể dùng lại câu kề và giữ WAV thử riêng. Thử hoặc hủy không được thay chỉ mục TTS, QC, yêu cầu ③ hay MP4.

Bản thử chưa phản ánh thời gian sau căn và mức nền khi trộn. [edit_history.py](dub/edit_history.py) lưu các phiên bản đã biên tập để có thể khôi phục cả lời đọc riêng và IPA.

## D010 · Nhịp tự nhiên là tùy chọn, cụm nhấn tay được ưu tiên

**2026-12-22 · bản làm việc · [kiểm thử nhịp](tests/test_rhythm.py) và [nhấn cụm](tests/test_expression.py)**

Tự thêm nhịp có thể làm câu chật hơn hoặc thay đổi cách đọc đã duyệt. Giữ `natural_reading` tắt mặc định và tương thích với cache cũ khi tắt. Khi bật, dùng thời gian có tiếng theo VAD để gợi ngắt. Giữ lời hiển thị nguyên vẹn.

Người dùng có thể chọn cụm nhấn riêng ngay cả khi tắt tự động. [emphasis.py](dub/emphasis.py) xử lý trên bản WAV dùng để căn và giữ WAV thô. Nếu mốc từ không đáng tin cậy, bỏ qua hiệu ứng và báo cho người biên tập.

## D011 · Lưu ngữ cảnh làm việc trong bốn tệp Markdown ở gốc

**2026-12-22 · yêu cầu của người dùng**

Tách quy tắc điều phối, kiến thức dự án, lý do kỹ thuật và tiến độ vì chúng thay đổi với tần suất khác nhau. [AGENTS.md](AGENTS.md) hướng dẫn AI đọc đầu phiên và tự cập nhật theo loại thay đổi. [HANDOFF.md](HANDOFF.md) chỉ giữ trạng thái cần để tiếp tục.

Cơ chế này dựa vào AI đọc và thực thi hướng dẫn trong kho mã, có quyền ghi và dùng chung phiên bản các tệp. Không cần dịch vụ nền. Nếu phiên bị ngắt trước lúc ghi, phiên sau đối chiếu lại Git và thư mục làm việc.

## D012 · Giữ mốc phản hồi và phục hồi cả bộ dữ liệu khi nhập

**2026-12-22 · bổ sung D007 · [bằng chứng trước khi sửa](docs/ra-soat-chat-luong-2026-12-22.md)**

Mốc để đối chiếu bản sửa tay là lời và ngữ điệu do phản hồi cung cấp. Khi nguồn thay đổi, chuyển mốc theo câu khớp nguyên văn và thời gian nếu cần. Nếu dùng giá trị đang biên tập làm mốc, lần nhập lại cả bài có thể ghi đè bản sửa. Bắt buộc kiểm tra mã nguồn trên từng khối JSON. Dữ liệu cũ chưa có mã cần được đối chiếu và xác nhận rõ ràng qua CLI.

Một lần nhập có thể thay lời, IPA, SRT nháp, lịch sử, phiên chờ và thông tin dựng. Thay từng tệp nguyên tử vẫn có thể để cả bộ lệch phiên bản. [Cơ chế phục hồi](dub/translation_transaction.py) sao lưu các tệp liên quan dưới khóa dự án trước khi ghi và xóa nhật ký sau khi thành công. Đổi lại cần chỗ trống tạm cho dữ liệu biên tập. WAV và MP4 không nằm trong bản sao này.

## D013 · Dùng chung cách nhận diện đơn vị cho giọng đọc và đối chiếu dịch

**2026-12-22 · bổ sung D008 · [kiểm thử đối chứng](tests/test_translation_quality.py)**

Hạ chữ thường trước khi tách đơn vị khiến bộ rà nghĩa đánh đồng `Mb` với `MB`. Tách ký hiệu đúng hoa thường và quy về cùng đơn vị trước khi so sánh. Chỉ chuyển số, tỷ lệ và đơn vị thành chữ ở đầu vào giọng đọc để giữ nguyên tên, ký hiệu và chữ số trên phụ đề.

Các dấu hiệu ngôn ngữ như “unless” hoặc “a 50% drop” vẫn cần người biên tập đối chiếu. Giữ các gợi ý độc lập với điều kiện dừng QC. Khi thay quy tắc, thử cả câu sai lẫn cách dịch tương đương và kiểm tra khóa WAV của những câu không bị ảnh hưởng.
