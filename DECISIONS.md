# VietDub · Quyết định kỹ thuật

[Quy tắc AI](AGENTS.md) · [Kiến trúc hiện tại](PROJECT.md) · [Bàn giao](HANDOFF.md)

Các mục dưới đây ghi lựa chọn đã áp dụng, lý do và hệ quả cần cân nhắc khi sửa. Mã commit cho biết nơi đối chiếu trong lịch sử Git. Các mục còn hiệu lực cho đến khi có mục thay thế.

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

**2026-12-19 · `5ec16fa` · bổ sung `56b36de`, `f307391` và D012 · D024 cập nhật phạm vi nháp khi đóng trang**

Bản dịch dài có thể đến sai thứ tự, lặp hoặc bị gián đoạn. [translation_parts.py](dub/translation_parts.py) lưu phần đã nhận theo nguồn và tập ID, giữ bản dịch chính đến khi đủ câu. Khi nhập lại hoặc có hai cửa sổ cùng sửa, đối chiếu phiên bản để giữ các sửa đổi độc lập và báo xung đột.

Bản sao phiên nhập tách khỏi lịch sử biên tập. Khi phục hồi sang nguồn khác chỉ giữ câu trùng ID, chữ và cả hai mốc. Bỏ IPA của bản sao nếu khác nguồn hoặc chỉ khôi phục được một phần. Nháp chưa gửi vẫn có thể mất nếu đóng trang.

## D008 · Tách cảnh báo biên tập khỏi điều kiện dừng xuất

**2026-12-19 · `5ec16fa` · mở rộng ngày 2026-12-22 tại `f307391` và D013**

Nghe lại âm thanh, rà nghĩa và viết lại lời là các việc khác nhau. [qc.py](dub/qc.py) đánh giá kỹ thuật. [fidelity.py](dub/fidelity.py) và [voice_review.py](dub/voice_review.py) chỉ gợi ý chỗ cần kiểm tra. Các quy tắc này có thể bỏ sót hoặc cảnh báo nhầm.

Giữ riêng số câu `manual_review` và tập câu cần sửa trong prompt ③. Khi bật `--review-qc`, tập cần sửa quyết định việc chờ trước khi trộn. Không nới ngưỡng QC để tăng tỷ lệ đạt. Kể cả khi bỏ qua lượt ③, timeline vẫn phải hợp lệ.

## D009 · Tách bản nghe thử khỏi dữ liệu đã dựng

**2026-12-22 · `f307391` · [kiểm thử biên tập](tests/test_editor_tools.py)**

Người dùng cần nghe một thay đổi trong ngữ cảnh trước khi lưu. [preview.py](dub/preview.py) dùng chung cách chuẩn bị lời đọc với TTS chính, có thể dùng lại câu kề và giữ WAV thử riêng. Thử hoặc hủy không được thay chỉ mục TTS, QC, yêu cầu ③ hay MP4.

Bản thử chưa phản ánh thời gian sau căn và mức nền khi trộn. [edit_history.py](dub/edit_history.py) lưu các phiên bản đã biên tập để có thể khôi phục cả lời đọc riêng và IPA.

## D010 · Nhịp tự nhiên là tùy chọn, cụm nhấn tay được ưu tiên

**2026-12-22 · `f307391` · [kiểm thử nhịp](tests/test_rhythm.py) và [nhấn cụm](tests/test_expression.py)**

Tự thêm nhịp có thể làm câu chật hơn hoặc thay đổi cách đọc đã duyệt. Giữ `natural_reading` tắt mặc định và tương thích với cache cũ khi tắt. Khi bật, dùng thời gian có tiếng theo VAD để gợi ngắt. Giữ lời hiển thị nguyên vẹn.

Người dùng có thể chọn cụm nhấn riêng ngay cả khi tắt tự động. [emphasis.py](dub/emphasis.py) xử lý trên bản WAV dùng để căn và giữ WAV thô. Nếu mốc từ không đáng tin cậy, bỏ qua hiệu ứng và báo cho người biên tập.

## D011 · Lưu ngữ cảnh làm việc trong bốn tệp Markdown ở gốc

**2026-12-22 · `ed73569` · yêu cầu của người dùng**

Tách quy tắc điều phối, kiến thức dự án, lý do kỹ thuật và tiến độ vì chúng thay đổi với tần suất khác nhau. [AGENTS.md](AGENTS.md) hướng dẫn AI đọc đầu phiên và tự cập nhật theo loại thay đổi. [HANDOFF.md](HANDOFF.md) chỉ giữ trạng thái cần để tiếp tục.

Cơ chế này dựa vào AI đọc và thực thi hướng dẫn trong kho mã, có quyền ghi và dùng chung phiên bản các tệp. Không cần dịch vụ nền. Nếu phiên bị ngắt trước lúc ghi, phiên sau đối chiếu lại Git và thư mục làm việc.

## D012 · Giữ mốc phản hồi và phục hồi cả bộ dữ liệu khi nhập

**2026-12-22 · `823e141` · bổ sung D007 · [bằng chứng trước khi sửa](docs/ra-soat-chat-luong-2026-12-22.md)**

Mốc để đối chiếu bản sửa tay là lời và ngữ điệu do phản hồi cung cấp. Khi nguồn thay đổi, chuyển mốc theo câu khớp nguyên văn và thời gian nếu cần. Nếu dùng giá trị đang biên tập làm mốc, lần nhập lại cả bài có thể ghi đè bản sửa. Bắt buộc kiểm tra mã nguồn trên từng khối JSON. Dữ liệu cũ chưa có mã cần được đối chiếu và xác nhận rõ ràng qua CLI.

Một lần nhập có thể thay lời, IPA, SRT nháp, lịch sử, phiên chờ và thông tin dựng. Thay từng tệp nguyên tử vẫn có thể để cả bộ lệch phiên bản. [Cơ chế phục hồi](dub/translation_transaction.py) sao lưu các tệp liên quan dưới khóa dự án trước khi ghi và xóa nhật ký sau khi thành công. Đổi lại cần chỗ trống tạm cho dữ liệu biên tập. WAV và MP4 không nằm trong bản sao này.

## D013 · Dùng chung cách nhận diện đơn vị cho giọng đọc và đối chiếu dịch

**2026-12-22 · `4a7db61` · bổ sung D008 · [kiểm thử đối chứng](tests/test_translation_quality.py)**

Hạ chữ thường trước khi tách đơn vị khiến bộ rà nghĩa đánh đồng `Mb` với `MB`. Tách ký hiệu đúng hoa thường và quy về cùng đơn vị trước khi so sánh. Chỉ chuyển số, tỷ lệ và đơn vị thành chữ ở đầu vào giọng đọc để giữ nguyên tên, ký hiệu và chữ số trên phụ đề.

Các dấu hiệu ngôn ngữ như “unless” hoặc “a 50% drop” vẫn cần người biên tập đối chiếu. Giữ các gợi ý độc lập với điều kiện dừng QC. Khi thay quy tắc, thử cả câu sai lẫn cách dịch tương đương và kiểm tra khóa WAV của những câu không bị ảnh hưởng.

## D014 · Phân biệt thời lượng với giờ trong lời đọc

**2026-12-22 · `0bddcff` · bổ sung D013 · [kiểm thử đối chứng](tests/test_translation_quality.py)**

Hai nhóm số như `01:30` có thể chỉ giờ trong ngày hoặc độ dài một đoạn video. Giữ cách đọc giờ khi thiếu ngữ cảnh. Với dấu hiệu thời lượng rõ trong câu Việt, mặc định đọc phút và giây. Nếu chỉ có một mốc và nguồn ghi rõ định dạng giờ và phút hoặc cặp số kèm đơn vị tương ứng, ưu tiên cách hiểu từ nguồn.

Dùng chung [localize_numbers](dub/textnorm.py) khi chuẩn bị lời đọc, ước tính âm tiết và rà đơn vị để tránh báo nhầm khi bản dịch viết gọn. Giữ các giá trị số của bản dịch để vẫn phát hiện sai số. Không sửa phụ đề. Nếu có nhiều mốc hoặc nguồn mơ hồ, người biên tập cần kiểm tra lại đơn vị.

## D015 · Thử lại có giới hạn khi thư mục sao lưu bị khóa

**2026-12-22 · `0bddcff` · bổ sung D005 · [kiểm thử bảo toàn](tests/test_project_safety.py)**

Trên Windows, giữ mở một tệp trong thư mục sao lưu tạm tái hiện được `WinError 5` khi đổi tên thư mục. Trong [backup_edits](dub/source_review.py), chỉ thử lại thao tác đổi tên trên cùng bản sao dưới khóa dự án khi gặp `PermissionError`. Tổng thời gian chờ thêm tối đa 0,75 giây. Nếu vẫn lỗi, giữ thư mục tạm để kiểm tra và dừng trước khi thay lời gốc. Cách này không che lỗi sao chép hoặc cho phép chia câu khi sao lưu chưa hoàn tất.

## D016 · Đặt lại seed cho từng câu khi người dùng cấu hình

**2026-12-22 · `0bddcff` · bổ sung D009 · [kiểm thử seed](tests/test_voice_seed.py) · D021 thay thế phần tương thích khóa cũ**

Seed gắn với câu đầu lô khiến kết quả phụ thuộc thứ tự và câu được đọc lại. Khi đặt `tts.vieneu.seed`, mỗi câu dùng cùng seed khởi đầu qua đường đọc đơn như nghe thử. Trên PyTorch CUDA, chạy nóng cùng câu rồi đặt lại seed vì lần suy diễn đầu có thể khác. Đổi lại, tạo giọng chậm hơn. Không đặt seed vẫn đọc theo lô và giữ khóa WAV cũ.

Khóa của câu gồm seed cấu hình và phiên bản thuật toán. Chỉ mục lưu seed thực của bản được chọn sau QC. Cách này cho phép dùng lại WAV đã qua QC mà không cần biết trước lần thử nào sẽ thắng. Mức lặp lại phụ thuộc thiết bị và phiên bản bộ tạo.

## D017 · Cân khoảng nghỉ theo thời lượng WAV sau xử lý

**2026-12-22 · `0bddcff` · bổ sung D003 và D010 · [số đo và giới hạn](docs/ket-qua-chat-luong-dot-3.md)**

Khoảng nghỉ VAD trong lời gốc có thể không trùng điểm ngắt an toàn của giọng Việt. Khi căn động và nghỉ thông minh cùng bật, tránh trừ thời gian nghỉ hai lần. Sau xử lý WAV, chỉ cân những khoảng dài từ 750 ms còn dư ít nhất 300 ms. Mỗi bên nhận tối đa nửa phần dư, trong giới hạn 240 ms và biên mượn của dự án. Giữ mốc ghim, cảnh, nhịp nghỉ gốc, chỗ đã chèn nghỉ và ranh giới người nói. Tính QC sau bước này.

Giữ nét riêng của câu hỏi, câu có sắc thái riêng và cụm nhấn tay khi làm mượt cao độ và năng lượng. Đổi phiên bản căn và ngữ điệu có thể yêu cầu căn và trộn lại. Chỉ tạo lại WAV thô khi khóa hoặc dữ liệu kiểm tra giọng yêu cầu.

## D018 · Dùng chung số đo âm lượng với bản nghe thử

**2026-12-22 · `0bddcff` · bổ sung D006 và D009 · [kiểm thử bộ xuất](tests/test_export_state.py)**

Đo riêng đoạn ngắn làm sai mức tương đối giữa những phần đọc to và nhỏ. Khi xuất hai lượt, công bố số đo cùng bộ tệp qua `export.json`. Khi thử lại, đối chiếu chữ ký giọng và thiết lập chuẩn hóa. Bản cũ thiếu số đo có thể mất thêm thời gian trong lần thử đầu. Chỉ giữ phép đo bổ sung trong RAM để tránh sửa bản xuất khi kéo thanh âm lượng. Nếu thiếu số đo toàn bài, Studio báo ước lượng. Giữ nguyên mức trộn và định dạng mặc định.

## D019 · Đo tốc độ đọc từng ngôn ngữ trong khung phụ đề

**2026-12-22 · `0bddcff` · bổ sung D004 và D008 · D025 thay thế phần giữ cách chia cũ · [đối chứng đợt 4](docs/ket-qua-chat-luong-dot-4.md)**

Hai tiếng trong khung song ngữ có độ dài khác nhau và mỗi tiếng có thể xuống nhiều dòng. Giữ riêng hai phần từ khi chia khung. Đếm ký tự sau khi gộp khoảng trắng, kể cả một dấu cách giữa hai từ, rồi chia cho thời gian hiển thị của chính khung theo mốc SRT. So ngưỡng trước khi làm tròn.

Dùng mốc trên 20 ký tự/giây để lọc trong Studio. Khung ngắn chứa vài chữ số có thể đọc kịp, còn khung dài vừa dòng vẫn có thể quá nhanh. Giữ riêng gợi ý tốc độ, độ dài và QC kỹ thuật. Giữ cách chia hiện tại vì 15 tệp SRT đối chứng có nội dung và mốc ổn định, các trường hợp cắt cụm cần thử thêm trước khi đổi cách chia cho mọi video.

## D020 · Kiểm tra nháp khi video mới sẵn sàng và phục hồi trọn lần lưu

**2026-12-22 · `6ee51e5` · bổ sung D007, D009 và D012 · D024 thay thế phần chỉ giữ nháp biên tập trên trang · [kiểm thử trình duyệt](tests/test_studio_browser.py) và [kiểm thử lỗi ghi](tests/test_editor_tools.py)**

Trong lúc tải video khác, người dùng vẫn có thể gõ ở video hiện tại. Studio chỉ hỏi một lần sau khi nhận đúng phản hồi mới nhất và trước khi thay dữ liệu trên trang. Hủy chuyển giữ nguyên trình biên tập. Phản hồi đến muộn của yêu cầu đã bị thay thế không được hỏi bỏ nháp.

Lỗi ghi lời, SRT hoặc rà thuật ngữ có thể xảy ra sau khi đã thay lời đọc riêng, IPA hoặc dấu chờ dựng. Lưu trực tiếp và khôi phục lịch sử dùng chung nhật ký của lượt nhập dịch dưới khóa dự án. Chỉ sao lưu và phục hồi nhóm tệp biên tập vì người dùng có thể tự dán phản hồi vào `manual/` trong lúc Studio đang đóng. Bản lịch sử mang mã của giao dịch để khi phục hồi có thể bỏ đúng mục của lần lỗi. Mỗi lần lưu cần thêm dung lượng tạm cho bản sao. Nháp chưa gửi vẫn chỉ nằm trên trang.

## D021 · Phân biệt bộ tạo giọng trong khóa WAV

**2026-12-22 · `abedbbc` · thay thế phần giữ khóa cũ của D016 · [kiểm thử WAV](tests/test_voice_seed.py) và [trạng thái xuất](tests/test_export_state.py)**

Với cùng lời và seed, đổi PyTorch sang ONNX rồi đổi `fp32` sang `int8` từng làm khâu TTS chạy nhưng dùng lại WAV đã tạo bằng cấu hình khác. Dùng `tts.voice_runtime` cho cả dấu vân tay khâu TTS, chữ ký của từng câu và phiên nghe thử. Khi để `auto`, lựa chọn phụ thuộc vào thiết bị có sẵn. Nếu VieNeu đổi cách chọn bộ tạo, cần đối chiếu lại hàm này.

Khóa trước thay đổi không cho biết bộ tạo thực sự đã dùng. Đổi chữ ký cho cả câu có và không có seed, kể cả khi đối chiếu từ điển IPA cũ. Lần dựng đầu có thể phải đọc lại toàn bộ, căn và trộn lại. Giữ nguyên quy tắc chọn seed, ghép lô, thử lại và QC của D016. Mở dự án chỉ đối chiếu dữ liệu.

## D022 · Nhận diện thời lượng viết bằng chữ và so sánh trọn ngày

**2026-12-22 · `abedbbc` · bổ sung D008, D013 và D014 · [kiểm thử đọc và rà nghĩa](tests/test_translation_quality.py)**

Với “one hour and thirty minutes”, chỉ tìm chữ số trong nguồn khiến `01:30` bị đọc thành phút và giây. Chuẩn hóa cặp đơn vị tiếng Anh trước khi lập lời đọc và đối chiếu. Dùng đơn vị nguồn cho một mốc thời lượng rõ nghĩa và giữ giá trị phía Việt để phát hiện dịch sai.

Nhận diện ngày đủ ba thành phần trước khi tách phân số để `7/2026` trong `24/7/2026` không bị chia. So sánh theo đúng vị trí năm, tháng và ngày. Với nguồn viết bằng dấu gạch chéo, chỉ đảo cách ghi tháng trước ngày khi số thứ hai lớn hơn 12. Phủ định được rà thêm theo cụm từ và ngữ cảnh nguồn. Các gợi ý có thể nhầm khi câu có nhiều vế, vẫn cần xét bằng mắt và không tham gia điều kiện dừng QC.

## D023 · Đối chiếu phủ định theo hành động và số liệu theo đối tượng

**2026-12-23 · Đợt 6.1 · `b91481e` · bổ sung D008, D013 và D022 · [kiểm thử hồi quy](tests/test_translation_quality.py)**

Một câu có thể vừa cho phép đăng nhập vừa cấm chỉnh sửa. Chỉ tìm từ phủ định trên toàn câu sẽ bỏ sót khi hai quyền bị đảo. Tương tự, đổi thời gian của A và B cho nhau vẫn giữ nguyên các số và đơn vị. [Bộ rà nghĩa](dub/fidelity.py) đối chiếu từng hành động nhận diện được và xét riêng vế điều kiện. Với số liệu, chỉ gợi ý đổi chỗ khi ghép được ít nhất hai nhãn chung rõ ràng và các nhãn thay đổi vẫn có cùng bộ giá trị kèm đơn vị. Đổi thứ tự trình bày vẫn hợp lệ.

Khi có nhiều mốc thời lượng viết tắt dễ nhầm, đề nghị người dịch ghi rõ đơn vị. Không tự diễn giải theo thứ tự vế vì bản dịch có thể đổi thứ tự. Các quy tắc dựa trên mẫu từ nên vẫn có thể bỏ sót hoặc báo nhầm. Giữ `fidelity_issues` độc lập với `manual_review`, tập ID mặc định ở lượt ③ và điều kiện dừng trước khi trộn. Không thay dữ liệu nhập, đầu vào TTS hay dấu vân tay dựng chỉ vì thay đổi gợi ý.

## D024 · Giữ nháp biên tập trong trình duyệt và khôi phục theo lựa chọn

**2026-12-23 · `1896660` · Mở rộng đợt 5 · bổ sung D007, thay thế phần lưu nháp trên trang của D020 · [kiểm thử Chrome](tests/test_studio_browser.py) và [kiểm thử API](tests/test_editor_tools.py)**

Mở lại trang từng làm mất nháp dù đổi tab vẫn giữ được. [Studio](dub/web_ui.html) lưu ngay vào `localStorage` để có thể mở lại sau khi đóng trình duyệt. Mỗi lần mở trình biên tập dùng khóa riêng để hai cửa sổ không ghi đè nháp của nhau. Mã thư mục tách các dự án trùng tên video. Đổi địa chỉ Studio, hồ sơ trình duyệt hoặc di chuyển thư mục có thể khiến nháp cũ không còn hiển thị.

Khôi phục cần người dùng chọn. Studio đối chiếu nguồn, lời, ngữ điệu, cụm nhấn và IPA với dữ liệu mới tải, giữ nháp cho sao chép nếu không ghép an toàn. [API](dub/web.py) kiểm tra lại thư mục và nguồn dưới khóa khi nhận các mã này để chặn thay đổi xảy ra sau khi xem nháp. Chỉ thao tác lưu vào dự án mới thay dữ liệu đã duyệt. Giữ nguyên giao dịch lưu và lịch sử của D020.

Ô IPA trống có thể là bước trung gian khi thay cả bảng. Chỉ nhận đối tượng JSON hợp lệ để lưu vào dự án, dùng `{}` để xóa hết. Không tự gửi lại IPA nếu người dùng đã gõ thêm trong lúc chờ đối chiếu. Khi kho trình duyệt hết chỗ, bản xem có thể thiếu phần mới gõ nên phải chặn thao tác bỏ nháp đang sửa từ bản xem cũ.

Kho trình duyệt có giới hạn, có thể bị chặn hoặc bị xóa. Khi ghi lỗi, báo rõ để người dùng sao chép hoặc lưu trực tiếp. Nháp chứa nội dung biên tập có thể đọc được trong cùng hồ sơ trình duyệt. Giới hạn phạm vi ở lời Việt, ngữ điệu, cụm nhấn và IPA. Giữ phần nhập phản hồi, duyệt lời gốc và phiên dịch từng phần theo quy trình cũ.

## D025 · Chia thời gian khung song ngữ theo cả hai tiếng

**2026-12-23 · Đợt 7.1 · `6442ad8` · bổ sung D004 và D008, thay thế phần giữ cách chia cũ của D019 · [đối chứng 15 SRT](docs/ket-qua-chat-luong-dot-7-1.md)**

Mốc chuyển tính riêng từ độ dài lời Việt có thể khiến dòng Anh phải đọc gấp. Ở mẫu SO, chỉ thêm cụm “cửa hàng” vào danh sách giữ liền khiến dòng Anh đầu cần 21,6 ký tự/giây. [Bố cục 5](dub/subtitles.py) giữ trọn cụm và dời mốc chuyển đến 2,244 giây, đủ cho 38 ký tự trong 1,9 giây.

Giữ biên câu và giới hạn thời gian nói. Dùng 20 ký tự/giây của D019 làm mục tiêu cho từng tiếng. Khi mốc theo lời Việt đã đáp ứng, giữ nguyên mốc đó. Nếu dời mốc vẫn thiếu, thử ngắt lại một tiếng trong thời gian của tiếng kia. Chỉ nhận cách ngắt lại khi ít nhất một chỉ số tốt hơn và các chỉ số còn lại không xấu đi. Các chỉ số gồm số mili giây thiếu, số khung nhanh từng tiếng, số khung nhanh tính chung và tốc độ đỉnh trong câu. Phép so này xét các phương án sau khi đã ưu tiên giữ cụm. Một số câu có thể nhanh hơn bố cục 4.

Ở SO 23, đổi riêng từng tiếng đều không giải quyết được phần thiếu 10 ms. Thử thêm các vị trí ngắt giữa hai khung liền nhau ở cả hai tiếng. Chỉ đổi khi cả câu đọc kịp, hai khung vừa dòng và chỗ ngắt mới không tách cụm được nhận diện hay để lại từ nối. Giữ số khung, ưu tiên chuyển ít từ. Cả ba bản dùng cùng mốc mili giây từ khi chia đến lúc xem trước và ghi SRT. Giới hạn thời lượng tối thiểu được áp dụng trên mốc đã làm tròn để tránh chồng khung 1 ms.

Phiên bản bố cục chỉ đi vào dấu vân tay `mix`. Mục tiêu đọc không tham gia chọn câu cho lượt ③, thay đổi ngưỡng QC, kéo giọng hay rút lời. [Kiểm thử](tests/test_export_state.py) kiểm tra dùng lại WAV, timeline và QC, rồi xác minh cả bộ xuất.

## D026 · Đối chiếu hình bằng giọng đã căn trước khi trộn

**2026-12-23 · Đợt 7.2 · bổ sung D003, D008 và D009 · [đối chứng hình và lời](docs/ket-qua-chat-luong-dot-7-2.md)**

Các câu 3–5 của mẫu SO bắt đầu muộn 136, 454 và 713 ms. Cả ba vẫn đạt giới hạn mượn thời gian và biểu đồ hiển thị đúng số ở các mốc đọc. Độ lệch đầu câu chỉ giúp chọn chỗ cần xem. Người biên tập đặt mốc trên hình và trong lời để so phần thực sự liên quan.

[Bộ gợi ý](dub/visual_review.py) dùng 400 ms cho số liệu hoặc thao tác, 150 ms khi hai đầu câu ở hai cảnh khác nhau. Trừ lặng đầu câu gốc khi xét độ muộn. Với ít nhất ba câu số dài tối đa 3 giây mỗi câu, xét độ lệch cùng chiều tăng dần từ ít nhất 80 ms, tăng tổng cộng ít nhất 250 ms và kết thúc từ 400 ms. Ngắt dãy khi đổi cảnh, đổi vai, gặp mốc ghim, nghỉ chuyển ý hoặc cách câu trước hơn 600 ms. Các ngưỡng phục vụ biên tập và có thể bỏ sót hoặc báo nhầm.

[Đoạn xem](dub/preview.py) lấy hình nguồn và WAV đã căn vì người dùng có thể đang chờ sửa trước lần trộn đầu hoặc chỉ còn MP4 cũ. Kiểm tra phiên, mốc và tệp âm thanh dưới khóa. Giới hạn 30 giây, ưu tiên câu được chọn. Khi lời vượt cuối video chỉ xem phần còn hình. Đổi lại, mỗi lần xem cần thời gian ghép tạm và giữ khóa dự án trong lúc ghép. Không đưa mốc tự đặt hoặc gợi ý vào WAV, phụ đề, QC, yêu cầu ③ hay chữ ký dựng.
