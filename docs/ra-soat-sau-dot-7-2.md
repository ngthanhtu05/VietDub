# VietDub · Rà soát sau đợt 7.2

**23/12/2026 · `main` tại `8c9c3e9` · Kết quả điều tra và đề xuất, chưa sửa mã ứng dụng.**

Nên sửa trước hai lỗi ghi dữ liệu khi thao tác thất bại, sau đó xử lý IPA và cấu hình Phòng thu. Cả bốn nhóm đều có thể làm dữ liệu dùng ở lần dựng sau khác với điều người biên tập mong đợi. Các phép thử có ghi dữ liệu dùng dự án tạm. Mức ưu tiên dựa trên hậu quả và khả năng phục hồi.

## Lỗi đã tái hiện

### 1. Một lần lưu thất bại có thể làm mất dấu bảo vệ lời gốc

Trong [save_source](../dub/source_review.py#L46), ứng dụng thay `manual/source_edit.json` trước `sentences.json`. Đã sửa tay một câu, lưu thành công, sau đó mô phỏng lỗi quyền ghi tại đúng lần ghi `sentences.json` của lần sửa thứ hai. API trả HTTP 400. Lời trên đĩa vẫn là lần đầu, còn dấu sửa tay đã chuyển sang lần hai. `protected_source` đổi từ đúng sang sai trên chính bộ lời cũ.

Khi khâu chia câu cần chạy lại, [CLI](../dub/cli.py#L635) dựa vào dấu này để giữ lời chỉnh tay. Có nguy cơ chia lại ngoài ý muốn. Phép thử dừng ngay sau khi kiểm tra dấu, chưa chạy chia lại và chưa làm mất câu nào.

**Đề nghị sửa trước tiên.** Khôi phục đồng bộ lời gốc, dấu sửa, trạng thái duyệt và bản trước nếu ghi lỗi hoặc bị ngắt. Thử lỗi tại từng bước ghi, mở lại dưới khóa, xác nhận lời cũ vẫn được bảo vệ. Giữ quy tắc sao lưu riêng khi chủ động thay cấu trúc câu.

### 2. Phiên dịch từng phần đã thay dù Studio báo lỗi

Nhập câu 1 và 2 trong bài ba câu, sau đó bỏ câu 2 khỏi phần đã nhận để yêu cầu dịch lại. Mô phỏng khóa `manual/missing.txt` lúc tạo prompt bổ sung. [change_translation_session](../dub/translate.py#L1188) đã gọi [replace](../dub/translation_parts.py#L80) trước khi tạo xong prompt.

API trả HTTP 400. Phiên đang nhập chỉ còn câu 1, danh sách thiếu là 2 và 3 nhưng prompt trên đĩa vẫn chỉ hỏi câu 3. Gửi lại yêu cầu ban đầu bị từ chối vì phiên bản đã đổi. Có một bản sao để khôi phục. Không có nhật ký giao dịch đang chờ phục hồi.

**Đề nghị.** Cho thao tác sửa, hủy và khôi phục phần dịch cùng dùng cơ chế phục hồi trọn lần ghi của lượt ②. Kiểm tra cả trường hợp nguồn đã đổi để tránh lồng hai giao dịch. Khi thất bại, phiên, danh sách còn thiếu, prompt và mã phiên bản phải cùng trở về trạng thái trước thao tác.

### 3. Bảng IPA nhận dữ liệu sai và có thể ghi đè cách đọc khi mở hai cửa sổ

- [Studio](../dub/web_ui.html#L3027) chỉ kiểm tra đối tượng JSON ngoài cùng. [API](../dub/web.py#L973) đổi giá trị thành chuỗi và lọc mục trống. Đã lưu thử `{"Demo":null}` thành `{"Demo":"None"}`, `{"Demo":false}` thành `{"Demo":"False"}`. Bảng chỉ có một giá trị toàn dấu cách được lưu thành `{}` dù người dùng chưa chủ động gửi bảng rỗng.
- Hai cửa sổ cùng thêm `Sample` và `SAMPLE` với cách đọc khác nhau. [mergeDrafts](../dub/web_ui.html#L2042) không báo xung đột, cả hai khóa được lưu. Khi [nạp IPA](../dub/translate.py#L117), mô hình chỉ nhận mục thứ hai.

**Đề nghị.** Dùng chung quy tắc kiểm tra từng tên và chuỗi IPA sau khi làm sạch ở xem trước, lưu và nhập phản hồi. Giữ cách viết tên để hiển thị. Đối chiếu các khóa theo cùng quy tắc hoa thường khi ghép nháp và khi đọc. Nếu hai cách đọc khác nhau, cho người dùng chọn. Khi có lỗi, giữ nguyên cả bảng đã duyệt và bản nháp.

### 4. Lưu cấu hình có thể làm đổi âm lượng và mất thiết lập khác

| Thử trên Chrome | Kết quả thực tế |
| --- | --- |
| Mở dự án có âm gốc 120%, nhạc nền 173%, nền phòng 47%. Chỉ bấm **Lưu**. | Tệp cấu hình thành 100%, 150%, 45%. [Giới hạn và bước thanh trượt](../dub/web_ui.html#L701) khác [giới hạn API](../dub/web.py#L541). |
| Kéo âm gốc xuống 35%, chuyển tab, sửa và lưu một câu. | Studio báo không có nháp ngay sau khi kéo. Khi tải lại dữ liệu sau lưu lời, thanh trượt trở về 100%. |
| Hai cửa sổ cùng mở một video. Cửa sổ A bật và lưu nhịp tự nhiên. Cửa sổ B chỉ đổi âm gốc rồi lưu. | Cấu hình cuối có mức âm của B nhưng nhịp tự nhiên bị tắt lại, không có cảnh báo. |

[saveConfig](../dub/web_ui.html#L3464) gửi toàn bộ điều khiển. [API cấu hình dự án](../dub/web.py#L760) chưa kiểm tra phiên bản như khi lưu lời và IPA.

**Đề nghị.** Giữ chính xác mức đã lưu nếu người dùng chưa sửa thanh tương ứng. Gửi riêng trường đã đổi, giữ phần đang chỉnh khi tải lại cùng video và so phiên bản dưới khóa. Với hai cửa sổ, tự ghép hai trường khác nhau và hỏi khi sửa cùng trường. Chưa cần đổi mức âm lượng mặc định.

### 5. Nghe thử 15 giây có thể báo thành công dù tệp không phát được

[Ô bắt đầu](../dub/web_ui.html#L719) mặc định ở giây 15. Thử với nguồn 4 giây và WAV hợp lệ, bắt đầu tại giây 0 và 3 cho lần lượt 4 giây và 1 giây tiếng. Bắt đầu tại giây 4 hoặc 15 đều trả HTTP 200 và `ok=true`, tạo MP3 620 byte mà FFmpeg không giải mã được. [Bộ trộn thử](../dub/web.py#L153) chỉ kiểm tra mã thoát. [Trình phát](../dub/web_ui.html#L3479) bỏ qua lỗi phát và luôn báo đã tạo 15 giây.

**Đề nghị.** Chọn điểm đầu hợp lệ theo từng video, ưu tiên vị trí đang xem. Kiểm tra còn âm thanh trước khi ghép và kiểm tra tệp tạm trước khi thay đoạn thử cũ. Hiện số giây thực tế và báo nếu trình duyệt không phát được.

## Những tính năng nên cải thiện tiếp

### Dựng lại với đúng dữ liệu đã nghe

[Nghe thử](../dub/web_ui.html#L2705) có thể dùng IPA đang gõ. Đã chặn yêu cầu khởi chạy ngay trong trình duyệt thử và xác nhận [Dựng lại video](../dub/web_ui.html#L3519) vẫn gửi `redo-tts-mix` khi IPA còn nháp, trong khi bảng trên đĩa vẫn rỗng. Nháp được giữ lại. Không khởi chạy TTS thật. Việc lưu IPA riêng phù hợp với sổ tay, nhưng người dùng có thể kỳ vọng bản dựng giống đoạn vừa nghe.

Nên cho biết **còn gì chưa lưu**, **bao nhiêu câu cần đọc hoặc kiểm tra lại**, **có cần căn lại hay chỉ trộn** ngay cạnh nút dựng. Cho chọn lưu IPA trước hoặc tiếp tục với bản đã lưu. Không tự ghi đè IPA.

Đã đọc trạng thái dự án Docker gốc và bản mẫu KT riêng bằng `sync.render_state` và [cli.tts_changes](../dub/cli.py#L381). Cả hai đều báo khâu kế tiếp là TTS. Khi chưa đối chiếu khóa, kiểm tra WAV và QC không chọn câu nào. Khi đối chiếu đủ khóa, cả 71/71 câu đều được chọn. Đây là số câu cần xử lý theo kiểm tra hiện tại, chưa phải số WAV đã tạo lại. Dự án gốc giữ nguyên danh sách, kích thước và thời điểm sửa tệp trước và sau khi đọc.

### Đối chiếu dịch theo ý nghĩa của số và điều kiện

Chạy [fidelity.check](../dub/fidelity.py#L473) với 16 câu Anh, mỗi câu kèm một bản đúng và một bản cố ý dịch sai. Cả 16 bản đúng đều không bị cảnh báo. Bảy bản sai có cảnh báo, chín bản sai dưới đây bị bỏ sót. Đây là bộ tình huống chọn có chủ đích, không dùng làm tỷ lệ lỗi chung.

| Lời gốc | Bản sai chưa bị cảnh báo |
| --- | --- |
| Use port 80, not 8080. | Dùng cổng 8080, không phải 80. |
| If the key is missing, stop. | Nếu có khóa, hãy dừng. |
| It costs $12 per month. | Giá 12 đô la mỗi năm. |
| Use version 3 or later. | Dùng phiên bản 3 trở xuống. |
| Set the timeout to 5 seconds and the delay to 10 seconds. | Đặt thời gian chờ là 10 giây và độ trễ là 5 giây. |
| It takes 5 ms. | Mất 5 ms, cộng thêm 3 giây. |
| You must log in. | Bạn có thể đăng nhập. |
| You can log in. | Bạn phải đăng nhập. |
| A is faster than B. | B nhanh hơn A. |

Ưu tiên ba cặp đầu vì có thể chọn sai cổng, thực hiện sai điều kiện hoặc hiểu sai giá. Với mỗi quy tắc, thử cả bản đúng, bản đảo nghĩa và bản đổi thứ tự nhưng giữ nguyên ý. Giữ cảnh báo riêng với QC kỹ thuật. Các ví dụ sai đơn vị phút–giây, đổi đô la thành euro, đảo khoảng 10%–20% và bỏ phủ định trong lệnh xóa tệp đã được phát hiện.

### Giải thích cảnh báo đọc nhanh trong Xem phụ đề

Đã kiểm tra timeline của năm mẫu [đợt 7.1](ket-qua-chat-luong-dot-7-1.md), lấy lời đọc hiệu lực và chia lại trong bộ nhớ bằng [mix.subtitle_parts](../dub/mix.py#L77). Có 81/375 câu chứa khung song ngữ trên 20 ký tự/giây. Với mỗi tiếng, cộng số ký tự sau khi gộp khoảng trắng trong từng khung rồi nhân 50 ms. So với tổng thời gian hiện của các khung cùng câu, giữ nguyên toàn văn, mốc ngoài và số khung.

| Nhu cầu thời gian vượt phần hiện có | Số câu | Gợi ý nên hiện |
| --- | ---: | --- |
| Chỉ tiếng Việt | 41 | Xem lại lời Việt và số ký tự cần giảm nếu vẫn giữ mốc. |
| Chỉ tiếng Anh | 27 | Ghi rõ giới hạn do nguồn tiếng Anh, để người biên tập khỏi rút lời Việt vô ích. |
| Cả hai tiếng | 9 | Cảnh báo giới hạn của cả hai dòng trước khi sửa lời. |
| Không tiếng nào vượt khi xét riêng | 4 | Kiểm tra mốc chung và ranh giới cụm từ. |

Trong 77 câu thuộc ba hàng đầu, chỉ đổi cách ngắt và mốc bên trong không đủ để mọi khung đạt 20 ký tự/giây. KT 64 thiếu tối thiểu 440 ms cho tiếng Anh và 40 ms cho tiếng Việt. QC 20 thiếu ít nhất 240 ms cho tiếng Việt.

Thử riêng bốn câu còn lại bằng cách xét đồng thời mọi ranh giới từ của hai tiếng, mỗi dòng tối đa 42 ký tự, giữ tối thiểu 1.200 ms khi chia và chừa lặng cuối như [bộ chia](../dub/subtitles.py#L414). Loại chỗ ngắt có chi phí từ `_DANGLING_WORD` trở lên. Trong phạm vi này, KT 38 vẫn thiếu 18 ms, BG 10 thiếu 70 ms. KT 2 và SO 54 có phương án vừa thời gian, lần lượt dư 30 và 22 ms. Tuy nhiên phương án SO 54 tách “tập train”. Cần kiểm tra thêm độ tự nhiên và sự tương ứng hai dòng trước khi đổi thuật toán. Nên cải thiện lời giải thích trước.

### Xem lại hình trong video hướng dẫn

Ở cùng độ muộn 450 ms, không có lặng đầu hoặc chuyển cảnh, [bộ nhận diện](../dub/visual_review.py#L34) nhận được “Nhấn Lưu”, “Nhấn Ctrl+C”, “Cuộn xuống” và “Quét mã QR này”. Bốn cặp dưới đây chưa được chọn.

| Lời gốc | Lời Việt |
| --- | --- |
| Select Save As. | Chọn Lưu thành. |
| Open Docker Desktop. | Mở Docker Desktop. |
| Choose Settings. | Chọn Cài đặt. |
| Run docker compose up. | Chạy docker compose up. |

Nên ưu tiên động từ có tên nút, ứng dụng hoặc lệnh cụ thể đi sau. Giữ các câu như “nhấn mạnh điều này” ngoài nhóm thao tác. Ở chiều ngược lại, “We can't use version 3.” dịch thành “Không thể dùng phiên bản này.” vẫn bị xếp vào số liệu vì có chữ “không”. Nên chuyển trường hợp bỏ mất số sang đối chiếu dịch. Không tự dời WAV theo gợi ý này.

### Hạng mục nên đo thêm

Giữ nguyên cách làm nóng CUDA khi đặt seed và các ngưỡng rà phát âm cho tới khi có mẫu đối chứng. Giọng đọc thuật ngữ nên thử trước với `eval` ở SO 1 theo [ghi nhận đợt 4](ket-qua-chat-luong-dot-4.md), kèm cùng từ ở giữa và cuối câu. Chưa có phép đo GPU hoặc đánh giá nghe mới trong lần rà soát này.

## Phạm vi kiểm tra

Dùng Python trong `.venv` trên Windows, `PYTHONUTF8=1`, `PYTHONPATH` trỏ đến `build/test-browser-deps`. Trợ giúp CLI và `-m dub check` thành công. Chạy lại chín tệp kiểm thử liên quan, đạt **509/509** trong 211,06 giây.

```powershell
& $py -m pytest -q --tb=short tests/test_studio_browser.py tests/test_translation_parts.py tests/test_project_safety.py tests/test_editor_tools.py tests/test_web.py tests/test_visual_review.py tests/test_subtitles_split.py tests/test_export_state.py tests/test_translation_quality.py
```

Các phép thử riêng về lỗi ghi, hai cửa sổ Chrome 390 và 1366 px, dựng với nháp IPA, giải mã MP3, các cặp bản dịch và thời gian phụ đề nằm ngoài 509 ca trên. Chưa bổ sung kiểm thử vào mã nguồn, chưa thay đổi ứng dụng hoặc dựng lại video.
