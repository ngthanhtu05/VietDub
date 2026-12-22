# Kế hoạch cải thiện VietDub

Mốc rà soát ban đầu là `2e6fc8a`. **Cả bốn đợt đã triển khai và kiểm thử.** Phần căn cứ ghi lại hiện trạng trước khi sửa.

**Ưu tiên đầu tiên là giữ đúng video, giữ lời đã sửa và phát đúng bản vừa xuất.** Khi ba điều này ổn định, người biên tập có thể tin vào cảnh báo QC, nghe thử và dựng lại từng phần.

## Thứ tự triển khai

| Đợt | Kết quả người dùng nhận được | Công việc | Điều kiện chuyển đợt |
|---|---|---|---|
| 1 · Bảo toàn dữ liệu | Nhập lại an toàn, giữ lời gốc đã sửa, mở được các dự án còn tốt | 1–3 | Thử lỗi nhập, chạy lại và tệp hỏng đều bảo toàn dữ liệu |
| 2 · Xuất và chạy lại | Biết bản nào đang xem, vì sao cần dựng lại và khâu nào sẽ chạy | 4–6 | CLI, thư viện, trình phát và nút tải cùng chỉ đến đúng kết quả |
| 3 · Dịch và biên tập | Nhập tiếp bản dịch dài, bảo vệ bản nháp, rà đúng câu đáng nghi | 7–9 | Thử được cả ba lượt thủ công, kể cả khi tải lại trang hoặc có hai cửa sổ |
| 4 · Nghe thử và phụ đề | Nghe câu vừa sửa trong ngữ cảnh, rà nhanh khung phụ đề khó đọc | 10–11 | Nghe so sánh trên mẫu cố định và đối chiếu đủ ba SRT |

Đề xuất phát hành riêng từng đợt. Các mục 1, 2, 4 và 5 có ưu tiên cao nhất vì có thể ảnh hưởng trực tiếp đến bản đang làm. Có thể làm mục 9 độc lập với phần xuất video.

## Căn cứ để ưu tiên

- `dub check` đạt trên Python 3.11.9, RTX 3050 Laptop 4 GB, FFmpeg đi kèm có rubberband. Bộ kiểm thử hiện có đạt 273/273, với hai cảnh báo thư viện sắp ngừng hỗ trợ API cũ.
- Trên dữ liệu tạm, CLI chấp nhận hai đường dẫn khác nhau cùng tên qua nhánh tương thích cache cũ. Thay kích thước tệp tại cùng đường dẫn cũng không đổi dấu vân tay khâu nhập. Khi FFmpeg từ chối nguồn thử, bản video và VTT trước đó trong dự án tạm đều mất.
- Sau khi lưu lời gốc qua API Studio rồi đổi `segment.max_words`, lần chạy bình thường đến `segment` lấy lại lời nhận diện. Bản sửa chỉ còn ở `sentences.prev.json`. Thử với một `qc_report.json` hỏng cũng làm việc liệt kê cả thư viện phát sinh lỗi.
- Trên dự án tạm đã có MP4, lưu mức nền mới hoặc đổi giọng vẫn trả về `has_dubbed=true` và `needs_export=false`. Khi giả lập tệp bị khóa, khâu trộn trả về `dubbed_new.mp4` trong khi trình phát vẫn dùng đường dẫn cố định. Nhật ký cũ có hai cảnh báo lưu sang tên dự phòng.
- Hai dự án đã xuất có tổng cộng 303 câu. Báo cáo đã lưu đánh dấu 21 câu cần nghe lại, trong đó 19 câu liên quan đến dư lặng và 2 câu liên quan đến tốc độ. Đối chiếu nội dung bằng mã hiện tại đánh dấu 8 câu. Hai nhóm có thể giao nhau. Đây là số liệu của hai dự án ở các phiên bản khác nhau, chưa phải đánh giá chất lượng giọng.
- Trong dự án 170 câu, Studio báo đã có MP4 nhưng `validate_timeline` dừng ở câu 30. Đối chiếu toàn bộ chỉ mục TTS cũ thấy câu 30 và 35 khác chữ hoa/thường so với văn bản chuẩn hóa hiện tại. Chưa có căn cứ kết luận phát âm sai.
- Tạo riêng ba SRT cho mỗi timeline đã lưu bằng bộ chia hiện tại cho 1.695 khung, đủ chữ sau khi chuẩn hóa khoảng trắng, không chồng mốc và tối đa hai dòng. Có 23 dòng song ngữ vượt 42 ký tự. Quy tắc hiện tại cho phép nới dòng để giữ đủ chữ khi thiếu chỗ. Phép thử này chỉ kiểm tra cách chia phụ đề.

## Đợt 1 · Bảo toàn dữ liệu

Đã bổ sung [26 ca kiểm thử](tests/test_project_safety.py). Toàn bộ 299 kiểm thử đạt, còn hai cảnh báo từ thư viện. Đã thử nhập bằng FFmpeg với video tạo trong thư mục tạm, lỗi tệp, ngắt giữa lúc thay tệp và phục hồi sau khi tiến trình bị dừng cưỡng bức. Lỗi tải YouTube được mô phỏng. Chưa tải lại video trực tuyến, dựng toàn trình hay nghe thử âm thanh trong đợt này.

Đã thử Studio trên trình duyệt ở chiều rộng 1.440 và 390 px, kiểm tra chuyển tab, giữ nháp, lỗi dự án và trạng thái chờ dịch bổ sung. Ba dự án hiện có mở được qua API chỉ đọc. Dấu kiểm của 5.592 tệp trong `work/` trùng khớp trước và sau kiểm thử, gồm đường dẫn, kích thước, thời điểm sửa và nội dung.

Khi nhận lại đường dẫn cục bộ, CLI đối chiếu đường dẫn, dung lượng và thời điểm sửa. Nếu thông tin đã đổi hoặc dự án cũ thiếu dấu xác minh, dùng mã dự án để mở bản đã nhập. Xem [hướng dẫn phục hồi](so-tay.md#chạy-lại-an-toàn).

### 1. Xác định đúng nguồn và nhập lại an toàn

Mã liên quan gồm [download.py](dub/download.py), [cli.py](dub/cli.py) và [web.py](dub/web.py).

- [x] Dùng chung cách phân biệt đường dẫn tệp, mã dự án đã tồn tại và liên kết YouTube. So sánh đường dẫn chuẩn hóa, kích thước và thời điểm sửa khi người dùng đưa tệp vào. Giới hạn việc chấp nhận bí danh YouTube trong `_legacy_download_ok`. Kiểm tra trước khi ghi cấu hình riêng.
- [x] Nếu nguồn khác trùng mã, dừng trước khi ghi và nêu cách giữ cả hai video. Khi chỉ mở theo mã dự án, vẫn dùng được bản sao đã nhập nếu tệp ngoài đã chuyển chỗ. Giữ khả năng mở dự án cũ thiếu thông tin nguồn.
- [x] Nhập vào thư mục tạm cùng ổ đĩa. Xác nhận có hình, tiếng và thời lượng hợp lệ trước khi thay bộ video, WAV, VTT và metadata. Giữ bản trước để phục hồi nếu lỗi giữa các lần thay tệp. Chỉ cập nhật `stages.json` khi hoàn tất.

**Nghiệm thu** bằng hai tệp trùng tên, tệp đổi nội dung tại chỗ, nhập bằng mã dự án, URL YouTube tương đương, FFmpeg lỗi và dừng giữa chừng. Khi thất bại, đối chiếu lại nội dung tệp nguồn trong dự án, lời gốc, bản dịch, IPA và cấu hình.

### 2. Giữ lời gốc sửa tay khi nhận diện hoặc chia câu lại

- [x] Ghi nhận phiên bản lời gốc sau cả thao tác sửa tay ở `api_edit_source` và duyệt lượt ① trong [source_review.py](dub/source_review.py). Lưu riêng dấu hiệu đã sửa để không tự gán trạng thái đã duyệt bằng AI.
- [x] Trong `_run_pipeline_locked`, khi dữ liệu nhận diện hay cấu hình chia câu thay đổi, giữ bản đã sửa của cùng nguồn và báo lý do. Nếu nguồn thực sự đổi, yêu cầu đối chiếu trước khi dùng lại lời. Trước khi chủ động chia lại, sao lưu đồng bộ lời gốc, bản dịch, IPA và thông tin duyệt.
- [x] Dùng lại `match_translations` và `sync_manual`. Khi có câu lặp, chỉ tự ghép nếu khớp mốc. Hiển thị số câu giữ được và danh sách cần dịch lại.

**Nghiệm thu** bằng sửa tay, duyệt lượt ① rồi sửa tiếp, gộp, tách, bỏ và đổi cấu hình. Chạy bình thường giữ bản sửa. Chạy lại có chủ đích phục hồi được bộ dữ liệu trước đó.

### 3. Cô lập lỗi theo dự án

- [x] Trong `list_projects`, bắt lỗi đọc từng dự án, ghi rõ tên tệp cần kiểm tra và cho mở các dự án khác. Khi JSON hỏng, giữ nguyên tệp và tránh ghi cấu hình mặc định đè lên dữ liệu cũ.
- [x] Rà các lệnh CLI có ghi dữ liệu như `qc-report --recompute` và `audit-terms`. Dùng `work_lock` khi ghi, tránh tạo yêu cầu ③ mới trong lúc dự án đang chạy.

**Nghiệm thu** với hai dự án tốt, một dự án hỏng và một tác vụ đang giữ khóa. Hai dự án tốt vẫn mở được, thao tác ghi xung đột có thông báo rõ ràng.

## Đợt 2 · Xuất và chạy lại

Đã bổ sung [24 ca kiểm thử](tests/test_export_state.py). Tổng cộng 323 kiểm thử đạt, còn hai cảnh báo thư viện. Đã kiểm tra cả trường hợp mở đồng thời MP4 và M4A trên Windows, lỗi ghi thông tin bản xuất và phục hồi sau khi thay dở bộ tệp. Xuất thử bằng FFmpeg với WAV tổng hợp thay cho mô hình giọng thật. Đổi riêng âm lượng tạo lại 0 WAV. Sửa một câu tạo lại đúng 1 WAV. Việc dừng giữa TTS được mô phỏng ở bộ quản lý tác vụ.

Đã kiểm tra Studio ở chiều rộng 1.440 và 390 px. Trình phát và nút tải cùng trỏ tới bản dự phòng, sau lần xuất tiếp theo cùng trở về tên chính. Khi đổi dự án, kết quả của tác vụ trước có lối mở riêng và bản nháp vẫn được bảo vệ. Xem [cách nhận biết bản đang xem](so-tay.md#nhận-biết-bản-đang-xem).

Ba dự án hiện có mở được qua API chỉ đọc. Cả hai MP4 đã lưu trả về đúng đoạn dữ liệu được yêu cầu. Dấu kiểm 5.592 tệp trong `work/` khớp trước và sau thử nghiệm. Không dựng lại hoặc đánh giá chất lượng giọng trên các dự án thật.

### 4. Lưu đúng bản xuất thành công

- [x] Trong [mix.py](dub/mix.py), trả về các đường dẫn thực tế của MP4, nhạc nền và ba SRT. Chuẩn bị tệp tạm rồi công bố cả bộ khi FFmpeg thành công. Phát hiện SRT sửa ngoài và giữ bản sao trước khi thay.
- [x] Ghi kết quả xuất bằng `write_json`. Dùng chung thông tin này cho `Stage.outputs`, `render_state`, API và `mediaPath` của Studio. Chỉ chấp nhận đường dẫn hợp lệ trong thư mục đầu ra. Dự án cũ vẫn đọc được `dubbed.mp4` khi chưa có thông tin mới.

**Nghiệm thu** khi khóa MP4, khóa M4A, xuất lỗi giữa chừng, mở lại Studio và chạy lại sau khi bỏ khóa. Phát, tải xuống và kiểm tra cache phải cùng dùng bản thành công gần nhất. Không chọn tệp chỉ vì có đuôi `_new`.

### 5. Đồng nhất trạng thái giữa CLI và Studio

Dùng chung quy tắc từ `build_stages`, [sync.py](dub/sync.py) và cấu hình có hiệu lực của video. Tách việc có bản xuất cũ khỏi việc bản đó khớp dữ liệu hiện tại. Trả lý do cùng khâu cần chạy lại. Việc mở dự án chỉ đọc dữ liệu.

| Thay đổi | Hành vi mong muốn |
|---|---|
| Mức nền, âm gốc, nhúng phụ đề, phiên bản chia SRT | Giữ WAV và QC còn hợp lệ, báo cần xuất lại khi phù hợp |
| Lời Việt, ngữ điệu, IPA có dùng, lời đọc trong `shortened.json` | Đánh dấu đúng câu chịu ảnh hưởng, kiểm tra khóa TTS và căn lại các câu liên quan |
| Giọng đọc | Báo cần tạo lại giọng, tránh phát WAV hoặc hiển thị QC cũ như kết quả hiện hành |
| Mượn thời gian, ngữ điệu gốc, chuyển chế độ trộn | Tính lại theo phụ thuộc thực tế, kể cả tách nền và các mốc ảnh hưởng đến giọng |
| Chỉ đổi phong cách cho prompt tiếp theo | Giữ bản dịch và âm thanh đã duyệt |
| Dự án cũ thiếu thông tin đối chiếu | Cho xem bản đã xuất kèm trạng thái cần kiểm tra trước khi dùng lại |

- [x] Dùng chung cách xác định ID chịu ảnh hưởng của IPA khi sửa trực tiếp, nhập lượt ② và áp dụng lượt ③. Kiểm tra cả từ điển chung và tính hợp lệ của WAV trước khi dùng lại.
- [x] Cập nhật ngay thư viện, trình phát, bước hiện tại và nút nghe thử sau khi lưu cấu hình. Giữ kiểm tra `validate_timeline` trước khi trộn. Giữ điều kiện dừng hiện có của `--review-qc`.

**Nghiệm thu** bằng từng hàng trong bảng trên cả CLI và Web. Sửa một câu rồi đo số WAV thực sự tạo lại. Đổi riêng âm lượng phải tạo lại 0 WAV khi các đầu vào khác còn hợp lệ.

### 6. Theo dõi đúng tác vụ

- [x] Bổ sung mã tác vụ, mã dự án, khâu đang chạy và kết quả cuối cho `JobManager`. Phân biệt đã dừng, lỗi, chờ biên tập và đã xuất. Khôi phục trạng thái nếu không khởi chạy được tiến trình.
- [x] Khi tạo video mới trong lúc mở video khác, hiện liên kết đến đúng dự án vừa xong. Giữ bản nháp đang sửa. Hiển thị khâu sẽ tiếp tục và nguyên nhân khi phải chạy lại.

**Nghiệm thu** với tác vụ kết thúc nhanh, hủy giữa TTS, chờ lượt ③ dù mã thoát bằng 0 và đổi dự án trong khi tác vụ chạy.

## Đợt 3 · Dịch và biên tập

Đã bổ sung [31 ca kiểm thử](tests/test_translation_parts.py). Toàn bộ 354 kiểm thử đạt, còn hai cảnh báo thư viện. Cách nhập mặc định vẫn là một prompt. Xem [cách chia phần, dán và nhập tiếp](so-tay.md#dịch-từng-phần). Phản hồi hợp lệ đã nhập được lưu riêng cho từng phiên bản nguồn. Bản nháp đang gõ chỉ tồn tại trên trang.

Đã thử hai cửa sổ Studio trên dữ liệu tạm. Các sửa đổi độc lập được giữ lại. Khi trùng lời hoặc mục IPA, người biên tập được chọn giữa bản nháp và bản đã lưu. Thử gõ tiếp trong lúc lưu, chuyển tab, đổi dự án, Ctrl+S, màn hình 390 và 1.440 px. Nhập phần cuối trước rồi tải lại trang vẫn ghi nhận đúng 5/45 câu. Kiểm tra các nhóm cảnh báo, phép trừ lặng theo VAD và việc xem dự án không thay yêu cầu ③.

Bộ ví dụ định lượng bắt đúng cả 7 trường hợp sai và không cảnh báo nhầm trên 10 cách dịch tương đương đã chọn. Đây là kiểm tra quy tắc với số liệu cụ thể, chưa đo được độ chính xác trên mọi thể loại video. Điều kiện dừng QC giữ nguyên.

Ba dự án thật mở được qua API chỉ đọc. Giới hạn 40 câu chia hai dự án 133 và 170 câu thành 4 và 5 phần. Dấu kiểm nội dung, đường dẫn, kích thước và thời điểm sửa của toàn bộ 5.592 tệp trong `work/` trùng khớp trước và sau. Không gửi lời thoại ra ngoài hoặc dựng lại video thật.

### 7. Nhập tiếp phản hồi dài

Trước đợt 3, hai prompt ② đã lưu dài khoảng 33–34 nghìn ký tự. Trong thử nghiệm riêng với hai câu, khi chỉ gửi một câu qua tham số `raw_text` mà Studio sử dụng, [translate.py](dub/translate.py) tạo được `missing.txt`. Tuy nhiên, phần đã dán chưa được ghi vào `reply.txt` và danh sách chờ trong `source.json` vẫn trống. Tải lại trang lúc này có thể làm mất phần vừa nhập.

- [x] Lưu riêng phần hợp lệ đang chờ theo `source_id` và tập ID. Khi mở lại, hiển thị số câu đã nhận, còn thiếu và xung đột. Giữ bản dịch đang dùng đến khi đủ câu.
- [x] Sau khi lưu tiếp ổn định, thêm lựa chọn chia prompt theo cụm ý, dùng lại `only_ids`, câu liền kề và ngữ cảnh đã duyệt. Giữ cách gửi cả bài mặc định. Nếu thay định dạng, cập nhật đồng thời [mẫu dịch](prompts/manual_translate.txt), bộ tạo, bộ đọc và kiểm thử.

**Nghiệm thu** với phản hồi đến sai thứ tự, dán lại cùng phần, ID ngoài phạm vi, IPA xung đột và sửa nguồn giữa chừng. Không mất lời, ngữ điệu hay IPA sửa tay.

### 8. Giữ bản nháp và xử lý xung đột

- [x] Trong [web_ui.html](dub/web_ui.html), giữ phiên bản gốc lúc bắt đầu biên tập. Khi làm mới cùng dự án, so sánh từng trường với bản mới trước khi thay `translation_revision`. Cho chọn giữa hai bản khi cùng sửa một câu. Áp dụng kiểm tra phiên bản cho IPA.
- [x] Chỉ xóa nội dung đã lưu thành công nếu ô nhập vẫn khớp dữ liệu vừa gửi và người dùng còn ở đúng dự án. Giữ bộ lọc, tìm kiếm, vị trí câu và bản nháp khi đổi tab.

**Nghiệm thu** với hai cửa sổ sửa cùng câu và khác câu, gõ tiếp khi đang lưu, chuyển dự án khi phản hồi API về muộn, Ctrl+S và màn hình hẹp.

### 9. Rà nghĩa và phân loại cảnh báo

- [x] Mở rộng [fidelity.py](dub/fidelity.py) và thêm kiểm thử cho ba cặp hiện chưa có cảnh báo, gồm “rose by 20%” dịch thành “giảm 20%”, “at least 4 GB” thành “tối đa 4 GB” và “from 10% to 20%” bị đảo hai đầu.
- [x] So sánh theo cụm số và quan hệ. Thử cả cách diễn đạt đúng như “không dưới 4 GB”, “giảm còn” và “giảm đi”. Đo cả cảnh báo nhầm. Chỉ gợi ý đối chiếu, giữ quyền quyết định cho người dịch.
- [x] Tách rõ các câu cần nghe, cần rà nghĩa, cần kiểm tra lời gốc và được đưa vào prompt ③. Với dư lặng, cho thấy khoảng lặng đo được, phần đã trừ theo VAD và giới hạn của câu.

**Nghiệm thu** khi bắt được ba ca đảo nghĩa, các mẫu đúng đã chọn không bị báo nhầm và tập câu làm dừng trước khi trộn không đổi.

## Đợt 4 · Nghe thử và phụ đề

Đã bổ sung [21 ca kiểm thử](tests/test_editor_tools.py) cho nghe thử, phụ đề, lịch sử chỉnh sửa và số đo nền. Toàn bộ 423 kiểm thử đạt. Đã kiểm tra Studio ở 390 và 1.440 px, bao gồm hoàn tác bản nháp, xem phiên bản trước, khôi phục, nghe câu kề và chuyển từ khung phụ đề về câu cần sửa.

Trên RTX 3050 Laptop 4 GB, khi thay lời câu 28 trên bản sao tạm của video Docker, hai WAV liền kề được dùng lại. Bản thử tạo một WAV mới trong 19,4 giây, nghe lại cùng nội dung mất 0,23 giây. Các mốc này chỉ áp dụng cho lần thử trên máy này. Kích thước và thời điểm sửa các tệp dự án thử giữ nguyên. Đã nghe thêm các cụm có câu mượn nhịp 19 và mốc chuyển cảnh gần câu 58. Xem [cách so sánh và khôi phục](so-tay.md#nghe-và-so-sánh-lời-vừa-sửa).

Ba bản xem trước khớp toàn văn, cách ngắt và thời gian của 129 khung Việt, 236 khung song ngữ và 129 khung Anh đã xuất trên video này. Có 3 khung song ngữ vượt chiều rộng và một khung ngắn ở mỗi bản. Các cảnh báo chỉ dùng để biên tập.

### 10. Nghe bản sửa trước khi dựng cả video

- [x] Dùng lại chuẩn hóa, IPA, giọng và ngữ điệu hiện hành của [tts.py](dub/tts.py). Tách WAV thử khỏi chỉ mục TTS chính. Ghi rõ câu nào đang nghe là bản thử, bản đã lưu hay bản đã căn.
- [x] Cho nghe thêm câu trước và sau. Với nghe thử bộ trộn, kiểm tra trạng thái giọng trước khi gọi FFmpeg, dùng lại số đo nền khi tệp chưa đổi và nêu rõ nếu âm lượng thử chỉ gần đúng.

**Nghiệm thu** trên GPU 4 GB với câu chứa tên riêng, số, câu sát chuyển cảnh và câu mượn nhịp. Đo thời gian chờ lần đầu và lần sau. Hủy nghe thử phải giữ nguyên WAV chính, QC, yêu cầu ③ và MP4.

### 11. Rà phụ đề trước khi xuất

- [x] Báo ID và mốc các khung vượt chiều rộng, khung nguồn quá ngắn hoặc mốc chồng nhau. Cho xem trước cách xuống dòng Việt và song ngữ bằng chính hàm xuất SRT.
- [x] Giữ cách chia hiện tại trong đợt đầu. Nếu sau này đổi quy tắc, tăng `LAYOUT_VERSION` và chỉ làm mới khâu trộn.

**Nghiệm thu** bằng cách so lại toàn văn, thứ tự, mốc đầu cuối, thời lượng, số dòng và ranh giới cụm từ trên ba SRT. Tách câu nguồn vốn ngắn khỏi khung bị chia quá ngắn.

## Kiểm tra trước mỗi lần phát hành

1. Tái hiện lỗi bằng dữ liệu tạm trước khi sửa. Bắt đầu với `tests/test_cli_and_io.py`, `tests/test_pipeline_integrity.py` và `tests/test_web.py` cho hai đợt đầu. Thêm kiểm thử đúng nhóm chức năng và chạy toàn bộ bằng môi trường trong [README](README.md).
2. Kiểm tra Studio trên màn hình rộng và hẹp ở các trạng thái chưa dịch, đã dịch chưa có QC, chờ biên tập, đã xuất có và không có cảnh báo. Kiểm tra thêm bản xuất cũ sau khi sửa. Dùng thử trình duyệt thực cho thao tác lưu và đổi tab.
3. Với thay đổi âm thanh, dùng cùng đoạn nguồn trong hai thư mục thử riêng, nghe cả câu kề, nền và phụ đề. Ghi lại số WAV tạo lại, thời gian xử lý, số cảnh báo theo nguyên nhân và nhận xét khi nghe. Không điều chỉnh ngưỡng QC chỉ để tăng tỷ lệ đạt.
4. Giữ ba tab, ba lượt thủ công, một giọng VieNeu v3 Turbo và cấu hình theo video. Giữ quy tắc dịch, căn WAV, âm lượng và điều kiện dừng QC. Cập nhật [README](README.md) và [sổ tay](so-tay.md) cùng thay đổi thao tác. Không tự dựng lại dự án cũ khi mở.
