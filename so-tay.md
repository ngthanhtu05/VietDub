# Sổ tay VietDub

[Cài đặt và dùng Web](README.md) · [Cấu hình](config.yaml) · [Nâng cao](config.advanced.yaml) · [Mẫu dịch](prompts/manual_translate.txt)

## VietDub xử lý video thế nào?

| Khâu | Công việc | Tệp trong `work/<id>/` |
|---|---|---|
| Lấy lời gốc | Demucs tách giọng và nền. VietDub ưu tiên phụ đề tiếng Anh do người làm, nếu thiếu thì dùng Whisper. | `asr.json`, `sentences.json` |
| Lập kế hoạch | Silero tìm khoảng nghỉ, FFmpeg dò cảnh. Python tính thời gian nói cho từng câu và nhóm câu. | `timing_plan.json` |
| Dịch và đọc | Python kiểm tra nội dung, dự báo độ dài. VieNeu v3 Turbo đọc từng câu, Whisper nghe lại. | `translated.json`, `tts/` |
| Căn giờ và xuất | Cân thời gian giữa các câu, khôi phục nhịp nghỉ, kiểm tra chất lượng (QC) rồi trộn tiếng và phụ đề. | `timeline.json`, `qc_report.json`, `out/dubbed.mp4` |

## Biên tập trong Studio

Trong **Phòng thu**, thanh tiến độ đi từ **1 Nhập video → 2 Nhận diện → 3 Dịch lời → 4 Tạo giọng → 5 Biên tập → 6 Xuất MP4**. Bước được tô đậm dựa trên kết quả đã lưu. Xem nhật ký để theo dõi tác vụ đang chạy.

Khi tác vụ vừa xong thuộc video khác, **Mở kết quả** trong thanh nhật ký đưa bạn đến đúng dự án. Studio hỏi trước khi chuyển nếu bạn còn thay đổi chưa lưu. Nếu gặp **Đã dừng** hoặc **Có lỗi**, xem khâu cuối trong nhật ký và bấm **Mở dự án**. **Chờ biên tập** nghĩa là quy trình đã dừng trước khi trộn. Chỉ trạng thái **Đã xuất MP4** xác nhận tác vụ dựng đã có tệp video.

- Bấm **5 Biên tập** để bỏ tìm kiếm cũ và mở các câu **Cần nghe lại**. Nếu không còn cảnh báo âm thanh, bạn sẽ thấy **Tất cả**. Lối tắt này vẫn dùng được sau khi xuất MP4.
- Mở tab **Biên tập** để tiếp tục với bộ lọc và nội dung đang sửa. Tìm bằng từ khóa hoặc nhập `#91` để lấy đúng câu 91. Chọn **Tất cả** nếu câu đó nằm ngoài bộ lọc đang dùng.
- Số cạnh **Biên tập** đếm câu cần nghe lại theo QC âm thanh. **Đối chiếu dịch** liệt kê riêng những câu nên rà nghĩa. **Lọc thêm → Mượn nhịp** giúp tìm câu được điều chỉnh thời gian.
- **Lọc thêm → Rà lời gốc** liệt kê các câu cần nghe lại nguồn hoặc kiểm tra mốc. **Trong prompt ③** cho biết câu nào được đề nghị viết lại, kể cả những ID bạn thêm khi tạo prompt. Một câu có thể thuộc nhiều nhóm. Chỉ xem bộ lọc sẽ giữ nguyên mã yêu cầu. Báo cáo cũ thiếu số đo có thể chưa phân nhóm được.
- Với câu dư lặng, xem số mili giây đo được sau khi trừ nhịp nghỉ dự kiến, phần được trừ thêm theo VAD, phần còn lại và giới hạn của câu. Dấu gạch ngang chỉ số đo còn thiếu. Cảnh báo nghĩa gồm chiều tăng giảm, mức tối thiểu hoặc tối đa và thứ tự hai đầu khoảng. Hãy đối chiếu từng câu với nguồn. Những cảnh báo này không làm quy trình dừng trước khi trộn.
- Sau khi nhập bản dịch, có thể sửa ngay lời Việt và ngữ điệu. Bấm **Nghe** khi đã có âm thanh. Chọn **Lưu sửa đổi** hoặc nhấn Ctrl+S trong tab này để lưu. **Dựng lại video** lưu rồi đọc lại, căn giờ và xuất MP4.
- Đổi tab giữ bản nháp, tìm kiếm và bộ lọc. Khi hai cửa sổ cùng sửa, Studio đối chiếu riêng lời Việt, ngữ điệu, cụm nhấn, từng mục IPA và từng thiết lập trong Bộ trộn âm. Nếu hai giá trị khác nhau cho cùng một mục, chọn **Giữ bản nháp** hoặc **Dùng bản đã lưu**, sau đó kiểm tra và lưu lại.
- Khi chọn video khác, bạn vẫn có thể gõ trong lúc chờ tải. Nếu còn nháp khi video mới sẵn sàng, chọn **Hủy** để ở lại. Nếu chuyển, có thể mở lại nháp đã lưu trên máy bằng cách chọn đúng video.
- Khi đã có QC, dùng **Sửa bằng AI** nếu muốn nhờ ChatGPT hoặc Claude. Nhập thêm ID vào **Sai nội dung**, **Thiếu tự nhiên** hoặc **Sai phát âm** nếu cần. Bấm **Tạo và sao chép prompt**, gửi prompt rồi dán JSON và chọn **Áp dụng và kiểm tra lại**. Số câu cần viết lại có thể ít hơn số cảnh báo. Mở bảng không tạo yêu cầu mới. Khi đang chờ phản hồi, tránh tạo lại prompt vì mã yêu cầu có thể thay đổi.

### Bản nháp trên máy

Studio tự lưu nháp lời Việt, ngữ điệu, cụm nhấn, bảng IPA và thiết lập Bộ trộn âm riêng của video ngay khi bạn sửa. Thanh dưới ba tab cho biết tình trạng lưu nháp. Lời gốc đang sửa, ô trả lời của các lượt ①–③ và JSON của phiên dịch từng phần chưa gửi không nằm trong nháp này. Hãy lưu hoặc sao chép các phần đó trước khi đổi video hay đóng trang.

1. Sau khi tải lại hoặc mở lại trình duyệt, truy cập đúng địa chỉ Studio bằng cùng hồ sơ trình duyệt. Studio ưu tiên mở video có nháp mới nhất. Thư viện đánh dấu **Nháp** cạnh các video còn nháp.
2. Chọn **Xem nháp**. Mỗi cửa sổ có bản riêng. Chọn theo thời điểm, kiểm tra nội dung rồi bấm **Khôi phục**. **Đóng** giữ nháp để xem sau. **Bỏ bản nháp** yêu cầu xác nhận và chỉ bỏ bản đang chọn.
3. Khôi phục đưa nội dung vào ô sửa, chưa ghi lời đã duyệt hay dựng lại video. Nếu nguồn hoặc mốc đã đổi, hoặc lời nháp không còn cụm nhấn vừa được duyệt, hãy sao chép phần cần giữ trong ô xem nháp. IPA đang gõ dở có thể khôi phục khi bảng đã lưu chưa đổi. Nếu bảng đã đổi, hãy sao chép JSON dở để đối chiếu.
4. Chọn giá trị cần giữ nếu có xung đột. Bấm **Lưu sửa đổi** cho lời, ngữ điệu và cụm nhấn. Bấm **Lưu & Kiểm tra IPA** cho IPA và **Phòng thu → Lưu** cho Bộ trộn âm. Lưu một phần vẫn giữ nháp phần còn lại và thay đổi thêm trong lúc chờ lưu.

Trước khi lưu thay đổi lời gốc, hãy lưu hoặc bỏ phần chỉnh sửa lời Việt và IPA. Nếu muốn xóa hết bảng IPA riêng, nhập `{}` rồi bấm **Lưu & Kiểm tra IPA**. Để trống ô IPA sẽ giữ nháp đang gõ dở và chặn lưu bảng vào dự án. Tên và phiên âm phải là chuỗi có nội dung. Ví dụ, `Sample` và `SAMPLE` là cùng một thuật ngữ. Chỉ giữ một cách viết tên và một cách đọc cho mỗi mục.

Nháp nằm trong dữ liệu trang web của trình duyệt. Người dùng chung hồ sơ có thể xem nháp. Hãy bỏ nháp không cần giữ, nhất là trước khi xóa hoặc di chuyển dự án. Xóa dữ liệu trang web, đóng phiên riêng tư hoặc đổi máy có thể khiến bạn mất quyền truy cập nháp. Nếu trình duyệt chặn lưu hoặc hết chỗ, giữ trang mở và lưu vào dự án hoặc sao chép nội dung trước khi thoát. Khi bản xem thiếu phần vừa gõ do lỗi lưu nháp, Studio tạm khóa **Bỏ bản nháp** để tránh mất phần đó.

### Trước khi dựng video

Trong Phòng thu và Biên tập, Studio liệt kê các phần chưa lưu. Số câu cần đọc hoặc kiểm tra lại được ước tính theo dữ liệu đã lưu. Một WAV còn phù hợp có thể chỉ cần kiểm tra lại. Việc căn giờ có thể ảnh hưởng cả câu kề nên số câu cần căn có thể lớn hơn số câu phải đọc.

- **Phòng thu → Lưu** chỉ ghi những thiết lập bạn vừa đổi cho video hiện tại. Ví dụ, cửa sổ A bật nhịp tự nhiên và cửa sổ B chỉnh nhạc nền thì khi lưu cả hai, hai thay đổi đều được giữ. Nếu cùng chỉnh nhạc nền, hãy chọn mức muốn giữ khi Studio báo xung đột.
- **Lưu & xuất lại MP4** lưu thiết lập và chỉ trộn lại khi giọng, thời gian và các đầu vào khác còn khớp. **Biên tập → Dựng lại video** lưu lời sửa, kiểm tra giọng và chạy lại phần căn giờ, kể cả khi có thể dùng lại toàn bộ WAV.
- Khi hộp **Trước khi dựng video** hiện ra, kiểm tra dự báo mới. **Quay lại** dừng trước lúc chạy tác vụ. Những phần vừa lưu vẫn được giữ. Nếu còn nháp IPA, chọn **Lưu IPA và xem lại** để lưu bảng rồi xem dự báo đã cập nhật, hoặc **Dùng IPA đã lưu** để dựng bằng bảng trên đĩa. Những nháp khác vẫn nằm trong trình duyệt. Nếu muốn áp dụng chúng, quay lại lưu ở tab tương ứng.
- Nếu chưa đủ dữ liệu, hãy hoàn tất khâu Studio yêu cầu trước. Sau khi chạy, theo dõi trạng thái chờ biên tập hoặc bản xuất thực tế trong Phòng thu.

### Nghe và so sánh lời vừa sửa

1. Sửa lời Việt hoặc ngữ điệu trong **Biên tập**. Bấm **Nghe thử** ngay dưới ô lời Việt. Bạn có thể dùng ngay sau khi nhập bản dịch. Kiểm tra mục **Lời gửi cho TTS** để biết VieNeu nhận văn bản nào sau khi chuẩn hóa số, đơn vị, tên và cách viết tắt. IPA được truyền riêng cho mô hình. Nếu lời hiển thị khác lời đọc, dòng **Phụ đề** cho biết cách viết trên video.
2. Chọn **Một câu** hoặc **Cùng câu kề**. Studio lấy câu liền trước và liền sau theo thứ tự thời gian, kể cả khi bộ lọc đang ẩn chúng. Ở đầu hoặc cuối video chỉ có một câu kề.
3. Bấm **Giọng gốc** để nghe đoạn âm thanh gốc. **Bản đã căn** phát các WAV đã căn và khoảng nghỉ đã lưu khi còn hợp lệ. **Nghe bản thử** dùng giọng đã lưu cho video, lời, ngữ điệu và bảng IPA đang sửa. Nếu muốn thử giọng khác, hãy lưu lựa chọn giọng trong **Phòng thu** trước. Cách nhấn giọng còn phụ thuộc thiết lập **Giữ ngữ điệu gốc**.
4. **Dừng** hoặc đóng bảng để hủy. Giọng thử được tạo cục bộ trong thư mục tạm. Studio giữ các đoạn thử gần đây trong RAM để nghe lại nhanh. Lần đầu hoặc khi đổi lời có thể cần nạp lại mô hình. Các câu có WAV thô phù hợp được dùng lại. Khi đang tạo giọng thử, hãy đợi hoặc bấm **Dừng** trước khi bắt đầu tác vụ dựng.

Bản thử dùng khoảng nghỉ rút gọn giữa các câu và chưa qua căn giờ, xử lý cao độ, QC hay trộn nền. Hãy nghe lại bản đã căn sau khi dựng. Nghe thử không lưu bản nháp, thay WAV chính, tạo yêu cầu ③ hoặc thay MP4. Để so mức nền, dùng **Phòng thu → Nghe thử 15s** khi giọng đã xuất còn khớp. Âm lượng đoạn ngắn có thể khác đôi chút so với chuẩn hóa cả video.

### Đối chiếu hình và lời

1. Sau khi căn giờ, vào **Biên tập → Lọc thêm → Xem lại hình**. Bộ lọc gợi ý những câu có số liệu hoặc thao tác bắt đầu sớm, muộn hoặc lệch dần trong một dãy số. Dấu **—** nghĩa là chưa có đủ dữ liệu phù hợp. Nếu hiện **0**, bạn vẫn có thể mở **Tất cả** và bấm **Xem hình** dưới câu muốn kiểm tra.
2. Bấm **Xem hình** để phát tối đa 30 giây hình gốc với giọng Việt đã căn, gồm câu trước và sau khi còn chỗ. Lời dưới đoạn phim là lời đã dùng để đọc. Bản nháp và nhạc nền chưa tham gia. Nếu vừa sửa và lưu lời hoặc thay giọng, hãy dựng lại để có mốc mới.
3. Bấm **Gốc**, **Đọc** hoặc **Chuyển cảnh** nếu có để dừng ở mốc tương ứng trên video. Dùng **−100 ms** và **+100 ms** để dịch từng bước. Nếu thanh phát che nội dung, chọn **Ẩn thanh phát**, sau đó **Hiện thanh phát** để tiếp tục phát.
4. Khi thấy số hiện ra hoặc thao tác diễn ra, bấm **Đặt mốc hình**. Phát tiếp hoặc tua đến khi nghe đúng phần đó rồi bấm **Đặt mốc lời**. Ví dụ, nếu hình hiện tại 12,300 giây và giọng đọc con số lúc 12,550 giây, Studio báo lời muộn 250 ms. **Đặt lại** trở về hai mốc đầu câu. Đóng cửa sổ sẽ xóa mốc tự đặt.

Độ lệch ban đầu so sánh hai đầu câu. Một con số có thể xuất hiện giữa câu hoặc đã có sẵn trên màn hình. Hãy xem hình trước khi quyết định sửa. Studio chỉ gợi ý, không tự dịch chuyển giọng hay thay đổi QC và prompt ③. Nếu câu cuối vượt video, vẫn có thể xem phần nằm trong video. Muốn xuất, bạn vẫn cần xử lý phần vượt.

### Nhấn cụm và phát âm Việt–Anh

1. Trong **Biên tập**, bôi đen một cụm trong ô lời Việt, chẳng hạn “không cần phải” hoặc “môi trường biệt lập”, rồi chọn **Nhấn cụm**. Chọn nguyên từ, tối đa 8 từ và 90 ký tự. Nếu cụm lặp lại, chọn thêm từ liền kề để xác định đúng chỗ. Với câu có lời đọc riêng, cụm phải có mặt trong cả hai bản.
2. Mở **Nghe thử**. Bấm **Nghe bản thử** hai lần, một lần bật và một lần tắt **Nhấn cụm đang chọn**. Công tắc này chỉ dùng để nghe so sánh. Lần đầu có thể phải đợi Whisper đo mốc từ. Bản thử chưa qua bước căn giờ và trộn nền.
3. Bấm **Đặt lại** để về lựa chọn theo cấu hình hoặc **Tắt nhấn** để bỏ nhấn riêng câu này. **Hoàn tác** bỏ các thay đổi chưa lưu của câu. Dùng **Lưu sửa đổi** hoặc **Dựng lại video** khi đã hài lòng. **Lịch sử chỉnh sửa** lưu cả cụm nhấn. Nếu sửa lời khiến cụm không còn khớp hoặc xuất hiện nhiều lần, hãy chọn lại.
4. Với **Nhịp đọc tự nhiên**, VietDub tự tìm một cụm phù hợp ở câu đủ dài, chẳng hạn một ý phủ định, số kèm đơn vị hoặc tên mới được giới thiệu. Khi không có cụm phù hợp, câu giữ cách đọc hiện tại. Cụm chọn tay dùng được cả khi tắt chế độ tự động.

Whisper đo mốc trên WAV Việt trước khi căn giờ. Bước nhấn tăng tương phản âm lượng của cụm tối đa 2,2 dB với hai mép chuyển êm, giữ thời lượng, cao độ và mức RMS toàn câu. Nếu nhận dạng không đủ chắc chắn, thiếu mốc hoặc cụm bị lặp, hãy xem thông báo **Chưa khớp mốc từ** và thử chọn một cụm rõ hơn. Việc đo mốc này độc lập với kiểm tra CER. Khi chỉ đổi cụm, VietDub có thể dùng lại WAV thô và số đo từ trong `tts_fit/emphasis.json`.

**Kiểm tra phát âm tiếng Anh.** Mở **Nghe thử** và xem IPA dưới lời gửi cho VieNeu. Bảng chỉ liệt kê các mục có cách đọc được áp dụng riêng. Các từ khác được bộ đọc xử lý tự động. Tên ghép như `GitHub`, `MongoDB` hoặc `RabbitMQ` được ưu tiên khớp cả cụm. Tên miền như `NetNinja.dev` được đọc với “dot”. Giữ đúng chữ hoa trong `AI`, `CPU`, `GPU` và `RAM`. VietDub phân biệt “Ai” trong câu hỏi với “AI” chỉ công nghệ.

Để đổi cách đọc, vào **Dịch & IPA** và sửa từ điển của video. Bạn có thể nghe thử bảng IPA đang sửa trước khi lưu. Sau khi lưu, kiểm tra danh sách câu bị ảnh hưởng và dựng lại. Khi nâng cấp, Studio có thể hiển thị **Tải bản cũ** do cách đọc một số thuật ngữ đã thay đổi. Mở dự án không tự thay MP4.

### Đặt seed và kiểm tra khoảng nghỉ

Để so sánh cùng một câu qua nhiều lần tạo giọng, bỏ dấu `#` trước dòng `seed: 42` trong mục `tts.vieneu` của [cấu hình nâng cao](config.advanced.yaml). Đây là thiết lập chung. Khi đổi hoặc bỏ seed, các câu đã đọc với thiết lập khác sẽ cần tạo lại. Mặc định dòng này được chú thích để giữ cách đọc theo lô.

Khi đặt seed, VietDub đọc riêng từng câu với cùng giá trị khởi đầu. Trên GPU PyTorch, VietDub chạy thêm một lượt làm nóng cho mỗi câu nên có thể chậm hơn. Nếu QC cần thử lại, chương trình thay seed và giữ bản có điểm tốt hơn. Kết quả còn phụ thuộc thiết bị, mô hình và phiên bản phần mềm.

Khi đổi bộ tạo giọng giữa PyTorch và ONNX hoặc đổi độ chính xác từ `fp32` sang `int8`, VietDub sẽ tạo lại các WAV liên quan khi dựng. Điều này cũng áp dụng nếu chế độ `auto` chọn bộ tạo khác trên máy mới. Với dự án cũ thiếu thông tin về bộ tạo, lần dựng đầu sau khi nâng cấp có thể cần đọc lại toàn bộ. Bạn vẫn có thể mở bản xuất cũ để xem.

Khi bật mượn thời gian và `align.smart_pause`, VietDub có thể chuyển một phần khoảng nghỉ dài sang chỗ kết câu bên cạnh. Giới hạn dịch thêm tối đa 240 ms và vẫn tuân theo biên mượn đã đặt. Mốc chuyển cảnh được ghim. Hãy nghe cả câu trước và sau ở bản đã căn. Bản nghe thử lời nháp chưa có bước này.

Trong **Phòng thu → Bộ trộn âm**, tua video tới đoạn cần nghe rồi chọn **Nghe thử 15s**. Ô **Bắt đầu từ** theo vị trí đang phát cho đến khi bạn nhập mốc riêng. Xóa mốc để theo trình phát trở lại. Khi đổi video, mốc bắt đầu được đặt lại. Nếu chỉ còn một giây, Studio tạo đoạn thử dài một giây. Chọn mốc trước lúc hết tiếng. Studio giữ đoạn trước khi không tạo được đoạn mới.

Đoạn thử ưu tiên số đo toàn bài khi bật chuẩn hóa hai lượt. Với bản cũ, lần nghe đầu có thể cần đo lại giọng. Nếu chỉ ước lượng theo đoạn, Studio ghi rõ dưới trình phát. Khi chỉ đổi mức nền hoặc âm gốc, có thể giữ WAV và QC còn hợp lệ.

### Nhịp đọc tự nhiên và rà giọng

1. Mở **Biên tập → Nghe thử → Cùng câu kề**. Tắt **Nhịp đọc tự nhiên**, bấm **Nghe bản thử**, sau đó bật và nghe lại. Hãy giữ nguyên lời và giọng khi so sánh. Công tắc trong bảng nghe thử chỉ tác động đến lần nghe, không ghi vào cấu hình.
2. Kiểm tra **Lời gửi cho TTS**. Với câu dài còn đủ thời gian, VietDub có thể thêm một hoặc hai dấu phẩy trước vế kết quả, nguyên nhân hay ý tương phản, chẳng hạn “Nếu bạn đã cài phiên bản mới, thì chỉ cần mở lại ứng dụng để thử”. Bảng nghe thử ghi vị trí và lý do ngắt. Đây là gợi ý nhịp cho VieNeu, không ấn định độ dài khoảng nghỉ hay cao độ từng từ. Lời dịch, số liệu, IPA và chữ trên phụ đề vẫn giữ nguyên.
3. Để nối giọng giữa hai câu, bật **Giữ ngữ điệu gốc** cùng **Nhịp đọc tự nhiên**. VietDub xét khoảng cách giữa hai phần có tiếng theo mili giây, kể cả đuôi lặng của câu trước và đầu lặng của câu sau khi VAD đủ tin cậy. Hai câu liền ý cách nhau đúng 450 ms vẫn có thể nối. Từ 451 ms trở lên, khi gặp mốc chuyển cảnh đã ghim, đổi người nói, chuyển chủ đề hoặc nhãn nhấn giọng riêng, VietDub dừng nối. Giữ thiết lập tự động điều chỉnh độ biểu cảm và xử lý ngữ cảnh trong cấu hình nâng cao. **Chi tiết kỹ thuật** chỉ hiện nhãn **Nối ngữ điệu** nếu cặp câu thực sự làm thay đổi tham số biểu cảm sau khi làm tròn.
4. Nếu muốn áp dụng, vào **Phòng thu**, bật **Nhịp đọc tự nhiên** rồi chọn **Lưu** để dựng sau hoặc **Lưu & xuất lại MP4** để dựng ngay. **Đặt làm mặc định** thay đổi lựa chọn chung trong `tts.natural_reading` của `config.yaml`. Tắt tùy chọn này để về cách đọc cũ. Khi dựng lại, VietDub dùng lại những WAV có khóa còn khớp. Các câu gần đó có thể được căn giờ lại. Do mô hình có biến thiên khi tạo giọng, lần dựng có thể khác bản thử.

Khi gợi dấu ngắt, VietDub giữ liền những cụm dễ nhầm như “ý nghĩa là”, “lý do đó”, “một điều quan trọng” và tên các thì trong ngữ pháp. VietDub dựa vào số âm tiết và thời gian có tiếng theo VAD. Khi thiếu số đo đủ tin cậy, phần mềm dùng mốc câu và thông tin nghỉ sẵn có. Dấu ngắt có thể khác giữa hai câu cùng số chữ nhưng khác thời lượng nói. Việc này giữ nguyên mốc câu gốc và nội dung phụ đề.

**Rà giọng** đo WAV Việt sau khi căn giờ. Trong **Biên tập**, bấm **Rà giọng** hoặc mở **Lọc thêm → Nhịp và ngữ điệu**. Với báo cáo cũ, bấm **Rà giọng** để cập nhật `qc_report.json` mà không tạo lại giọng hoặc thay yêu cầu ③ nếu bản đã căn vẫn hợp lệ. Nếu đã sửa lời, đổi giọng hoặc thay quy tắc đọc đang dùng, hãy dựng lại trước. Bản nháp đang gõ chưa tham gia phép đo.

| Gợi ý | Cách nghe lại |
|---|---|
| Nghỉ giữa câu lâu | Mở **Chi tiết kỹ thuật** để xem các khoảng nghỉ từ 350 ms. Chỉ phần trùng thời gian với chỗ nghỉ gốc hoặc khoảng chèn đã biết mới được trừ, phần giao nhau chỉ tính một lần. Bản cũ chỉ có tổng thời gian chèn sẽ chưa được trừ phần đó nếu thiếu mốc cụ thể. |
| Có thể lấy hơi hoặc ngập ngừng | Nghe tại mốc ghi trên video hoặc chọn **Nghe thử → Cùng câu kề → Bản đã căn**. Tiếng gió nhẹ nằm giữa hai khoảng yên có thể là hơi thở. Hai nhịp nghỉ gần nhau có thể do ngập ngừng hoặc do người nói chủ động nhấn ý. Hãy nghe trước khi quyết định sửa. |
| Cao độ ít thay đổi hoặc thay đổi đột ngột | Nghe cả câu trước để kiểm tra điểm nhấn, câu hỏi và ý chuyển tiếp. |
| Nhịp hoặc mức giọng thay đổi | Đối chiếu số âm tiết mỗi giây và mức giọng ước tính trước khi trộn với nền. |
| Âm cuối còn lớn hoặc giọng quá nhỏ | Nghe bản đã căn để xác định có cụt tiếng hay mất âm. |

Các số đo chỉ giúp chọn câu để nghe. Chúng không kết luận phát âm đúng sai, không thay tỷ lệ QC, không đưa câu vào prompt ③ và không chặn xuất. Nếu muốn sửa bằng lượt ③, thêm ID đã xác nhận vào **Thiếu tự nhiên**. Qua CLI, dùng `& $py -m dub qc-report $src --all`. Thêm `--recompute` để đo lại trên timeline còn hợp lệ.

### Hoàn tác và khôi phục

- Khi chưa lưu, bấm **Hoàn tác** dưới câu để trả cả lời Việt và ngữ điệu về bản đã lưu. Các câu khác vẫn giữ bản nháp.
- Nếu lỗi ghi tệp hoặc rà thuật ngữ làm lần lưu lời hay IPA thất bại, Studio hoàn lại bộ tệp trước khi lưu và bỏ mục lịch sử của lần lỗi. Lời gốc và dấu duyệt được phục hồi cùng nhau. Khi sửa, hủy hoặc khôi phục phần dịch, phiên đang nhập và prompt bổ sung cũng được phục hồi cùng nhau. Giữ trang mở, xử lý nguyên nhân rồi lưu lại. Nếu ứng dụng bị ngắt giữa chừng, giữ nguyên nhật ký `pending_translation_import.json` và thư mục sao lưu đi kèm để VietDub phục hồi trước lần ghi tiếp theo.
- Sau khi lưu, mở **Biên tập → Lịch sử chỉnh sửa**. Chọn thời điểm để xem nội dung hiện tại và bản trước của từng câu, ngữ điệu, lời đọc riêng và IPA. Chọn **Hoàn tác lần lưu gần nhất** hoặc **Khôi phục phiên bản**. Lưu hoặc bỏ các bản nháp trước khi khôi phục. Nếu một cửa sổ khác đã sửa dữ liệu, hãy mở lại lịch sử để đối chiếu.
- Studio lưu bản trước trong `backups/edits/` của từng video khi thay đổi lời hoặc IPA sau khi đã có bản dịch, kể cả khi nhập lại lượt ② hoặc áp dụng lượt ③. Khôi phục cũng tạo một bản sao, nên có thể hoàn tác lần khôi phục. Dự án cũ chỉ có `translated.prev.json` sẽ khôi phục lời và giữ bảng IPA hiện tại.
- Chỉ có thể khôi phục khi ID, lời gốc và mốc thời gian còn khớp. Lịch sử này không thay nguồn, cấu hình, WAV, QC hay MP4. Chọn **Dựng lại video** sau khi kiểm tra lời. Để khôi phục phiên dịch chưa đủ câu, dùng **Dịch & IPA → Phần đã nhận và bản sao**.

### Mượn thời gian và giữ ngữ điệu

Khi bật **Mượn thời gian**, VietDub ưu tiên tăng tốc câu quá dài. Nếu câu đó đã chạm trần QC, VietDub thử tăng nhẹ tốc độ câu liền kề trong cùng cụm để giữ khoảng nghỉ và mốc bắt đầu. Nếu vẫn không thể xếp vừa, hãy xem cảnh báo QC và nghe lại cả cụm.

Khi bật **Giữ ngữ điệu gốc**, hai câu nối ý có thể được làm mượt cao độ và âm lượng. VietDub dừng nối giọng khi đổi người nói, chuyển ý hoặc gặp mốc chuyển cảnh đã ghim. Nếu chỉ sửa lời hay nhãn ngữ điệu, VietDub dùng lại số đo từ âm thanh gốc khi tệp âm thanh và mốc câu vẫn giữ nguyên.

## Ba lượt với ChatGPT hoặc Claude

**Nếu video có nhạc lớn hoặc nhiều giọng chồng nhau**, nên rà lời gốc trước khi dịch. Khi nhận dạng trên giọng đã tách, VietDub có thể thử nghe lại một số khoảng dài không có từ nào. Trong **Dịch & IPA → Rà lời gốc → Nghe và sửa trực tiếp**, bấm **Nghe gốc** ở các mục sau.

- **Lời bổ sung khi bỏ lọc VAD** là những từ Whisper nhận được khi nghe riêng đoạn đó. Nghe cả hai đầu đoạn, kiểm tra từ lặp và tên riêng trước khi giữ.
- **Có tiếng nhưng chưa rõ lời** có thể là tiếng người, tiếng nhạc hoặc hiệu ứng. Ứng dụng không tự thêm lời từ lần thử này.

Khi dùng phụ đề do người làm, ứng dụng vẫn ưu tiên nội dung của phụ đề. Với dự án cũ, mở lại Studio không tự nhận dạng lại. Xem [cách chạy lại an toàn](#chạy-lại-an-toàn) trước khi dùng `--redo asr`. Muốn tắt cả hai loại thử lại của Whisper, đặt `asr.review_retries` bằng `0` trong cấu hình.

**Chỉ lượt ② bắt buộc.** Chạy PowerShell tại thư mục dự án. Thay ví dụ bằng đường dẫn video hoặc liên kết YouTube. Với tệp trên máy, dùng tên riêng để tránh trùng dự án.

Nếu mã YouTube bắt đầu bằng `_` hoặc `-`, hãy nhập liên kết đầy đủ. Khi chạy tiếp, dùng liên kết đó hoặc tên thư mục có thêm `yt_`, chẳng hạn `yt_-abcdefghij`. Thư mục nội bộ có tên bắt đầu bằng `_` vẫn được giữ riêng.

Khi chia câu, VietDub đánh dấu từ có ít nhất ba ký tự mà Whisper nhận diện với độ tin cậy dưới 45%, kể cả từ viết thường. Trong ngữ cảnh phù hợp, VietDub có thể sửa “sunlight star” thành “Sun-like star” khi nói về thiên văn, hoặc “long fronts” thành “long trunks” khi nói về voi và Whisper không chắc về từ “fronts”. Xem **Dịch & IPA → Rà lời gốc → Nghe và sửa trực tiếp** để nghe lại. Bản nhận diện thô nằm trong `asr.json`, cặp lời trước và sau khi sửa nằm trong `asr_review.json`. Quét lại ASR chỉ hiện gợi ý, không thay lời đã lưu.

```powershell
$py = ".venv\Scripts\python.exe"
$src = "D:\Video\bai-hoc.mp4"
```

`--clip` sao chép prompt để bạn gửi đi. Lưu JSON trả về trong `work/<id>/manual/` theo tên dưới đây. Giữ nguyên ID câu và mã `request_id` hoặc `source_id`.

**① Rà lời gốc.** Đối chiếu thuật ngữ với cả bài, kể cả những từ đúng chính tả nhưng lệch nghĩa. Khi thấy `uncertain` hoặc `asr_warnings`, nghe lại câu và đoạn liền kề. `duration_ms` là thời lượng của cả câu. Với đoạn nghi chỉ có nhạc, dùng `flag` để kiểm tra trước, chỉ chọn bỏ sau khi đã nghe xác nhận. Mặc định `--apply` chỉ duyệt sửa chữ có căn cứ và độ tin cậy cao. Thêm `--ids 2 5` để duyệt riêng hai câu, kể cả đề xuất gộp, tách hoặc bỏ. Python giữ mốc giờ.

```powershell
& $py -m dub review-source $src --clip
# Lưu JSON vào source_reply.txt
& $py -m dub review-source $src --preview
& $py -m dub review-source $src --apply --clip
```

**② Dịch và tạo giọng.** Giữ ngôi kể, đúng nghĩa, số liệu và mức độ chắc chắn. Với mã chữ và số, giữ nguyên số 0 ở đầu trên phụ đề. Kiểm tra mọi chỗ dùng cùng chữ cái trước khi đặt IPA riêng. VietDub tự tính số âm tiết từ bản dịch và IPA. Dùng dấu câu để ngắt nhịp, `delivery` cho ngữ điệu và `phonemes` cho phát âm.

```powershell
# Bỏ qua dòng export nếu đã duyệt ①
& $py -m dub export-translate $src --clip
# Lưu JSON dịch vào reply.txt
& $py -m dub import-translate $src --run
```

**③ Sửa sau khi nghe.** Lượt này tương ứng với **Biên tập → Sửa bằng AI** ở bước 5. Khi có câu cần viết lại, chế độ kiểm tra trước khi xuất sẽ dừng trước lúc trộn. Prompt trong `manual/qc_fix_prompt.txt` ghi thời lượng WAV, mục tiêu và câu liền kề. Có thể thêm `--content 4 --natural 8 --pronunciation 12` vào lệnh tạo prompt để báo sai nghĩa, lời thiếu tự nhiên hoặc sai phát âm.

```powershell
& $py -m dub qc-report $src --all
& $py -m dub fix-qc $src --clip
# Lưu JSON vào qc_fix_reply.txt
& $py -m dub fix-qc $src --apply --run
```

## Dịch từng phần

1. Trong **Dịch & IPA**, để **Gửi cả bài** nếu muốn gửi một lần. Với video dài, chọn giới hạn 20, 40 hoặc 80 câu mỗi phần. VietDub ưu tiên ngắt trước mốc chuyển ý, giữ ID gốc và kèm ngữ cảnh câu liền kề. Mỗi phần có thể ngắn hơn giới hạn.
2. Chọn phần rồi **Sao chép prompt**. Dán JSON đúng `source_id` vào ô trả lời. Chọn **••• → Chỉ nhập JSON**. Có thể nhập phần cuối trước. Danh sách phần sẽ được tính lại từ các câu còn thiếu, vì vậy hãy căn cứ vào ID gốc khi đối chiếu.
3. Kiểm tra số câu đã nhận và còn thiếu. Chỉ các phần đã nhập thành công được lưu trong `manual/translation_pending.json`. Bạn có thể mở lại dự án và dán riêng phần kế tiếp. Nếu gửi lại cùng nội dung, mỗi ID vẫn chỉ được tính một lần. Nếu hai phần cho lời, ngữ điệu hoặc IPA khác nhau, phần cũ được giữ. Bỏ mục trùng trong JSON mới hoặc sửa cho khớp rồi nhập lại.
4. Với phần cuối, chọn **Nhập bản dịch và dựng video** nếu muốn chạy tiếp. Khi đủ câu, VietDub gộp lời, ngữ điệu và IPA, lưu phản hồi đầy đủ vào `manual/reply.txt` và kết thúc phiên nhập. Nếu sửa nguồn giữa chừng, hãy lấy prompt mới. Phần đang chờ của phiên bản khác sẽ không được gộp vào lời mới.

### Nhập JSON cũ

Studio kiểm tra `source_id` trên từng khối, kể cả khi tất cả ID câu đều khớp. Với prompt đã có mã, hãy dùng phản hồi đúng phiên bản. Giữ câu trong danh sách `sentences`, với `id` là số nguyên và `vi` là văn bản. Nếu thiếu mã, gửi lại prompt và yêu cầu trả đủ JSON. Không chép mã của video đang mở vào một phản hồi chưa rõ nguồn.

Nếu dự án cũ chưa có prompt yêu cầu `source_id`, dùng PowerShell để xem từng cặp lời gốc và bản dịch, ngữ điệu và IPA trước khi quyết định nhập. Với `$py` và `$src` đã đặt ở trên, chạy lệnh sau.

```powershell
& $py -m dub import-translate $src --legacy
```

Lệnh đọc `manual/reply.txt`. Có thể thêm đường dẫn JSON cũ sau `$src`. Gõ `NHAP` khi đã đối chiếu đúng video, hoặc nhấn Enter để hủy. Cờ này không cho phép bỏ mã của prompt mới, trộn các khối có và không có mã hay dùng mã sai. Các bản dịch đã lưu vẫn mở được mà không cần nhập lại.

### Sửa hoặc khôi phục phần đã nhận

Mở **Dịch & IPA → Phần đã nhận và bản sao** ở phía trên ô dán JSON. Mục này xuất hiện khi có phần đang chờ hoặc có bản sao.

- **Lưu phần đã nhận** lưu lại toàn bộ JSON trong ô của phiên đang nhập. Bạn có thể sửa lời, ngữ điệu, IPA hoặc bỏ riêng câu cần dịch lại. Giữ nguyên `source_id` và ID câu. Dán phần cuối vào ô trả lời chính để hoàn tất.
- **Hủy phiên nhập** sao lưu phần đang chờ rồi xóa phần này khỏi phiên hiện tại. Bản dịch và IPA đang dùng được giữ nguyên.
- Để quay lại, chọn bản sao theo thời gian, xem số câu phù hợp rồi bấm **Khôi phục**. Phần phục hồi thay thế phiên đang chờ sau khi sao lưu. Nếu lời gốc đã đổi, chỉ câu trùng ID, nguyên văn và cả hai mốc được lấy lại. Khi chỉ khôi phục được một phần hoặc khác phiên bản nguồn, hãy kiểm tra lại IPA vì bảng cũ sẽ không được nhập kèm.
- Nếu phần đã nhận xung đột với lời sửa tay, sửa giá trị trong phiên đang nhập rồi dán lại phần cuối. Nếu cửa sổ khác vừa lưu, sao chép bản nháp trước khi bấm **Tải lại**.

Sau khi sửa nguồn, VietDub giữ riêng giá trị đã nhận ban đầu cho những câu ghép lại được. Nếu nhập lại lời hoặc ngữ điệu cũ, bản sửa tay được giữ. Nếu cả hai bên cùng thay đổi một trường theo hai cách khác nhau, VietDub báo xung đột để bạn chọn.

Khi nhập lượt ② hoặc áp dụng lượt ③, nếu ghi tệp thất bại, VietDub phục hồi dữ liệu trước lần ghi. Nếu chương trình bị dừng giữa chừng và còn `pending_translation_import.json`, giữ nguyên tệp này cùng thư mục `.translation-…`. Chạy lại lệnh nhập tương ứng bằng mã dự án. VietDub phục hồi trước khi xử lý phản hồi. Nếu cần giữ riêng một JSON mới, đặt ở tệp khác và truyền đường dẫn vào lệnh nhập. Khi CLI báo đã nhận một phần và liệt kê ID còn thiếu, phần hợp lệ đã được lưu.

VietDub lưu bản sao trong `backups/translations/` trước khi thay phiên hoặc đổi nguồn đang dịch dở. Các thay đổi trong ô JSON của phiên đang nhập chỉ tồn tại trên trang cho đến khi bấm **Lưu phần đã nhận**. Trong **Dịch & IPA**, Ctrl+S ưu tiên phần đã nhận đang sửa, tiếp đến là bảng IPA, lời gốc và ô trả lời chính. Lệnh tắt không khởi chạy dựng video.

Qua CLI, cờ `--part-size` nhận giới hạn từ 1 đến 500 câu. Mỗi lần xuất tạo một thư mục riêng trong `manual/parts/`. Cờ `--clip` chỉ sao chép phần đầu. Thay nội dung `manual/reply.txt` bằng từng phản hồi rồi chạy lệnh nhập tương ứng.

```powershell
& $py -m dub export-translate $src --part-size 40 --clip
# Chạy sau mỗi phần. Khi còn thiếu, CLI báo các ID cần bổ sung và trả mã 1.
& $py -m dub import-translate $src
# Dùng lệnh này thay lệnh trên cho phần cuối nếu muốn dựng ngay.
& $py -m dub import-translate $src --run
```

## Số và đơn vị

Giữ chữ số trong `vi`. Lời đọc và phần đối chiếu số liệu dùng chung cách tách hàng nghìn và thập phân. Nếu dấu phân cách đứng trước đúng ba chữ số, VietDub ưu tiên cách viết tiếng Việt, trừ khi cả số được chép nguyên từ lời tiếng Anh. Ví dụ, với nguồn `1.234 seconds`, cả `1,234 giây` và `1.234 giây` đều đọc là “một phẩy hai ba bốn giây”. Với nguồn `1,234 seconds`, giá trị là một nghìn hai trăm ba mươi tư giây.

VietDub đọc `-5%` là “âm năm phần trăm”, `5–10%` là “năm đến mười phần trăm”, `1/2` là “một phần hai” và `60s` là “sáu mươi giây”. Với thập niên, hãy ghi rõ “thập niên 60”. Nghe lại các số dễ nhầm với ngày tháng, mã hoặc phiên bản. Lời trên phụ đề giữ nguyên cách viết.

| Cụm từ trong lời Việt | Cách đọc dự kiến |
| --- | --- |
| tỷ lệ khung hình 16:10 | tỷ lệ khung hình mười sáu trên mười |
| tỷ lệ 16:9 hoặc 16:10 | tỷ lệ mười sáu trên chín hoặc mười sáu trên mười |
| lúc 16:10 | lúc mười sáu giờ mười |
| lúc 10:05 | lúc mười giờ lẻ năm phút |
| màn hình hiển thị 10:05 sáng | màn hình hiển thị mười giờ lẻ năm phút sáng |
| thời lượng 01:30 | thời lượng một phút ba mươi giây |
| hoạt động 24/7 | hoạt động hai mươi tư trên bảy |
| ngày 24/7 | ngày hai mươi tư tháng bảy |
| vào 24/7/2026 | vào ngày hai mươi tư tháng bảy năm hai nghìn không trăm hai mươi sáu |
| 127.0.0.1:22 | một trăm hai mươi bảy chấm không chấm không chấm một cổng hai mươi hai |
| 100 Mbps hoặc 100 Mb/s | một trăm mê ga bít trên giây |
| 10 MB/s hoặc 10 MBps | mười mê ga bai trên giây |

Nếu một câu chỉ có `16:10`, VietDub ưu tiên giờ. Khi nói về màn hình, nên giữ từ “tỷ lệ” ngay trước số. Sau “thời lượng” hoặc “kéo dài”, `01:30` mặc định là một phút ba mươi giây. Nếu câu chỉ có một mốc như vậy và nguồn ghi `hh:mm`, `1 hour 30 minutes` hoặc “one hour and thirty minutes”, VietDub đọc “một giờ ba mươi phút”. Với nguồn “one hour and thirty minutes”, nếu bạn gõ `01:35`, VietDub đọc “một giờ ba mươi lăm phút” và gợi ý kiểm tra số liệu. Khi có nhiều mốc dễ nhầm, hãy ghi rõ đơn vị trong lời Việt và nghe thử.

**Đối chiếu dịch** nhận ra “July 24, 2026”, `2026-07-24` và `24/7/2026` là cùng một ngày. Nếu cả hai số đầu đều có thể là tháng, VietDub hiểu dấu gạch chéo theo thứ tự ngày/tháng/năm. Hãy kiểm tra lại khi nguồn dùng cách ghi tháng trước ngày.

Hãy phân biệt chữ `b` chỉ bit với `B` chỉ byte. Trong **Biên tập → Đối chiếu dịch**, VietDub gợi ý kiểm tra đơn vị, thứ tự hai vế tỷ lệ và số gắn với từng đối tượng. Nếu A mất 5 ms và B mất 10 ms, bạn có thể nói về B trước miễn là vẫn giữ đúng số của từng bên. Khi chủ động quy đổi đơn vị, hãy đối chiếu với lời gốc trước khi sửa.

Với câu có nhiều vế, hãy xem hành động nào được phép và điều kiện nào phải thỏa. Chẳng hạn “You can log in without a password” có nghĩa là “Không cần mật khẩu vẫn đăng nhập được”. Cách dịch “Bạn không đăng nhập được nếu không có mật khẩu” đảo nghĩa. Các gợi ý có thể bỏ sót hoặc báo nhầm. VietDub giữ nguyên lời đã nhập và không tự dừng xuất vì những gợi ý này.

VietDub có sẵn cách đọc cho `SQLite`, `Redis`, `Postgres`, `GraphQL`, `LangGraph` và `IoT`. Mở **Nghe thử** để xem chữ và IPA dùng cho câu. Chỉnh IPA theo video nếu cần. Muốn áp dụng cách đọc mới cho bản xuất cũ, chọn **Dựng lại video** sau khi nghe thử. Việc mở dự án không tự thay MP4.

## Phụ đề

Vào **Biên tập → Xem phụ đề** rồi chọn **Tiếng Việt**, **Song ngữ** hoặc **Tiếng Anh**. Mỗi khung có số thứ tự trong bản phụ đề, mã câu, mốc đầu cuối và tốc độ đọc. Một câu có thể chiếm nhiều khung. Bấm mã như **#58** để quay lại đúng ô sửa lời Việt. Số thứ tự khung vẫn giữ nguyên sau khi lọc.

| Bộ lọc | Khi nào dùng |
| --- | --- |
| **Chỉ khung cần kiểm tra** | Xem cả khung đọc nhanh và vấn đề về độ dài, thời gian. Mỗi khung chỉ tính một lần. |
| **Đọc nhanh** | Xem khung có ít nhất một tiếng vượt 20 ký tự/giây. |
| **Đọc nhanh · Tiếng Việt** hoặc **Đọc nhanh · Tiếng Anh** | Trong bản song ngữ, chỉ xem khung vượt mốc ở tiếng đã chọn. |
| **Độ dài và thời gian** | Xem dòng quá dài, khung ngắn, mốc chồng hoặc vượt cuối video. |

VietDub tính từng tiếng riêng, gộp khoảng trắng và xuống dòng thành một dấu cách rồi chia số ký tự cho thời gian hiện khung. Ví dụ, 40 ký tự trong 2 giây vừa đúng 20 nên không bị đánh dấu. Cũng 40 ký tự trong 1,6 giây là 25 ký tự/giây, có nhãn **Nhanh**. Hãy đối chiếu cả nghĩa và nhịp hình trước khi rút gọn. Nếu chỉ dòng Anh vượt mốc, kiểm tra lời gốc và thời gian hiển thị trước khi sửa lời Việt.

Tiếng Anh dùng mốc gốc. Tiếng Việt và song ngữ dùng mốc đã căn, kể cả lời đọc rút gọn còn hiệu lực. Nếu chưa tạo giọng, đang sửa lời hoặc mốc đã cũ, nhãn **Dự kiến theo mốc gốc** cho biết kết quả có thể thay đổi khi dựng lại. Trên màn hình hẹp, cuộn ngang trong khung để đọc hết dòng dài. Xem trước không ghi đè SRT và không thay điều kiện dừng QC.

Khâu trộn tạo ba tệp trong `work/<id>/out/`. Phụ đề Việt đi theo lời đọc thực tế. Phụ đề song ngữ dùng chung mốc cho hai ngôn ngữ. Phụ đề Anh riêng dùng mốc gốc.

| Tệp | Mặc định |
|---|---|
| `vi.srt` và `en.srt` | Tối đa hai dòng mỗi khung. |
| `song_ngu.srt` | Một dòng Việt và một dòng Anh nếu có lời gốc. |

VietDub ưu tiên ngắt ở dấu câu và trước từ nối. Khi có đủ chỗ, các cụm như “cửa hàng”, “khách hàng”, “môi trường”, “hill climbing”, “Hà Nội” và “1,5 GB” được giữ liền cả khi xuống dòng lẫn khi chuyển khung. Nếu còn đủ thời gian nói, VietDub có thể thêm một khung để tránh tách cụm. Quy tắc này có thể bỏ sót cụm từ lạ. Luôn kiểm tra tên riêng và những đoạn nói nhanh.

Trong bản **Song ngữ**, mỗi khung cần đủ thời gian để đọc phần dài hơn. Chẳng hạn, nếu phần Việt có 31 ký tự và phần Anh có 38 ký tự, VietDub cố gắng dành ít nhất 1,9 giây cho khung đó. Phần mềm điều chỉnh mốc chuyển bên trong cùng một câu trước. Nếu vẫn thiếu thời gian, phần mềm thử đổi chỗ ngắt của từng tiếng, rồi thử đổi cả hai tiếng cùng lúc nếu cách này giúp cả câu đọc kịp. Mốc đầu và cuối câu vẫn giữ nguyên.

Một số câu vẫn có nhãn **Nhanh** khi lời dày hoặc khi giữ liền cụm từ. Dùng bộ lọc riêng cho từng tiếng để kiểm tra. VietDub giữ đủ chữ, không kéo phụ đề sang câu kế và không dừng xuất vì tốc độ đọc phụ đề.

Trong [cấu hình nâng cao](config.advanced.yaml), mục `mix` có `subtitle_max_chars` (42 ký tự), `subtitle_max_lines` (2 dòng cho từng ngôn ngữ khi xuất riêng) và `subtitle_min_duration` (1,2 giây cho mỗi phần khi chia câu). Nếu thời lượng không đủ hoặc có từ quá dài, dòng có thể vượt 42 ký tự để giữ đủ chữ. Câu vốn ngắn hơn 1,2 giây giữ mốc gốc. Chỉ khung cuối giữ thêm khoảng lặng sau lời đọc.

Với màn hình hẹp, đặt `subtitle_wrap_bilingual_overflow: true` trong mục `mix`. Khi thiếu thời gian để chuyển khung, phần tiếng Việt hoặc tiếng Anh quá dài sẽ xuống thêm dòng. Hai tiếng vẫn hiện cùng lúc. Một từ dài hơn giới hạn vẫn được giữ nguyên. Để luôn có một dòng mỗi tiếng, giữ giá trị mặc định `false`.

Muốn cập nhật phụ đề của video cũ, kiểm tra thiết lập âm thanh rồi chọn **Phòng thu → Lưu & xuất lại MP4** hoặc chạy `& $py -m dub $src --redo mix`. Cách ngắt mới chỉ ảnh hưởng lần xuất tiếp theo. Có thể dùng lại WAV và timeline còn hợp lệ.

VietDub so nội dung từng SRT với lần xuất thành công trước. Nếu bạn đã sửa tệp ngoài Studio và bản mới khác bản đang có, bản sửa được giữ trong `backups/subtitles-<mốc thời gian>/`. Với dự án cũ chưa có thông tin đối chiếu, mọi SRT có nội dung khác bản sắp ghi đều được sao lưu. Bản phụ đề nhúng vào MP4 vẫn lấy từ lời trong dự án.

## Nhận biết bản đang xem

Tên thường dùng là `out/dubbed.mp4` và `out/nhac_nen.m4a`. Nếu một tệp đang bị khóa, VietDub thử tên có đuôi `_new`. Xem mục `files` trong `export.json` để biết chính xác bộ tệp vừa xuất. Tệp có đuôi `_new` còn từ lần trước có thể đã cũ. Sau khi đóng trình phát, dùng **Lưu & xuất lại MP4** nếu cần trở về tên thường dùng.

Khi hiện **Tải bản cũ**, video vẫn xem được để đối chiếu. Phòng thu ghi lý do và khâu cần chạy lại. Với dự án cũ thiếu thông tin, kiểm tra cấu hình trước khi dựng. Chỉ mở dự án sẽ giữ nguyên các tệp đã lưu.

| Thao tác | Kết quả cần kiểm tra |
|---|---|
| Đổi âm lượng, nhúng phụ đề hoặc cách chia SRT | Xuất lại MP4. Có thể nghe thử với giọng và QC còn hợp lệ. |
| Sửa lời, ngữ điệu hoặc IPA | Kiểm tra lại các câu chịu ảnh hưởng. Những WAV còn khớp khóa và thời lượng được dùng lại. |
| Đổi giọng, mượn thời gian, giữ ngữ điệu hoặc chế độ trộn | Xem khâu cần chạy lại trong Phòng thu. Có thể cần tách nền, tạo giọng hoặc căn lại. |
| Đổi phong cách tạo prompt | Giữ bản dịch và âm thanh hiện tại đến khi nhập lời mới. |

## Sửa nhanh

| Tình huống | Cách xử lý |
|---|---|
| Thiếu câu | Dùng `missing.txt` rồi dán riêng JSON bổ sung vào `reply.txt`. Vẫn có thể dán nối các khối có cùng mã nguồn. Nếu vừa sửa nguồn đã dịch, chỉ nhập các ID được yêu cầu. |
| Sai mã hoặc xung đột | Giữ bản sửa tay, tạo lại prompt và đối chiếu ID. |
| Xung đột IPA ở lượt ② | Bỏ từ đang xung đột khỏi JSON để giữ cách đọc hiện tại. Nếu muốn đổi, sửa và lưu trong bảng IPA rồi nhập lại. Việc sửa lời gốc không xóa mốc đối chiếu IPA. |
| Câu vượt cuối video | QC vẫn dùng được. Mở **Biên tập → Cần nghe lại**, nghe câu bị đánh dấu, rút gọn lời hoặc dùng lượt ③ rồi dựng lại. Chưa thể xuất khi lời đọc còn vượt thời lượng video. |
| QC đã cũ | Dùng **Dựng lại video** hoặc `& $py -m dub $src --until align` rồi tạo lại prompt ③. `qc-report --recompute` chỉ đo lại trên timeline còn khớp lời và WAV. Lệnh này có thể tạo lại báo cáo bị thiếu. |
| Phát âm sai | Giữ tên gốc trong `vi`. Chỉnh IPA ở `phonemes.json` hoặc [từ điển chung](dub/assets/phonemes_en.csv). Nghe thử bằng `& $py -m dub audit-terms $src --preview`. |
| Quá nhanh hoặc dư lặng | Số câu ngắn và dài lúc nhập dịch chỉ là dự báo. Xem nhãn QC sau khi đọc và căn giờ, mở **Chi tiết kỹ thuật** nếu cần xem tỷ lệ R trước khi căn. Nghe cả câu bên cạnh trước khi sửa. QC mặc định cho phép tốc độ 0,90–1,15× và dư lặng 500–900 ms tùy độ dài câu. |
| Nhập bị gián đoạn | Đóng trình phát. Nếu thư viện Studio hiện **Cần phục hồi**, bấm vào dự án và xác nhận để phục hồi bản trước; hoặc chạy lại lệnh nhập bằng nguồn ban đầu / mã dự án với `--until download`. Khi còn nhật ký thay tệp, lần ghi kế tiếp cũng tự phục hồi bản trước. |
| Thư viện báo **Cần kiểm tra** hoặc **Cần phục hồi** | Với **Cần phục hồi**, bấm vào dòng dự án và xác nhận để khôi phục trạng thái trước lần ghi bị gián đoạn. Với **Cần kiểm tra**, bấm để xem lỗi; nếu tệp JSON hỏng, giữ bản sao của tệp lỗi rồi phục hồi từ bản sao lưu cùng phiên bản. Không thay bằng tệp trống. |
| Xuất bị gián đoạn | Xem `run.log`, đóng trình phát rồi chạy lại. Giữ nguyên `pending_export.json` và thư mục `.export-*` nếu có. Lần ghi tiếp theo sẽ phục hồi bản trước hoặc hoàn tất việc dọn tệp dự phòng của bản đã ghi thành công. |

**QC đạt vẫn cần nghe thử.** CER đo sai khác ký tự khi Whisper nghe lại. Dùng **Đối chiếu dịch** để rà số liệu, phủ định và thuật ngữ.

## Chạy lại an toàn

- **Lưu** và **Lưu & xuất lại MP4** ghi vào `project.json` của video hiện tại, kể cả **Mượn thời gian** và **Giữ ngữ điệu gốc**. **Đặt làm mặc định** chỉ cập nhật thiết lập chung trong `config.yaml`. Tệp này có thể ghi đè từng giá trị trong `config.advanced.yaml`. Cấu hình cũ gói trong một tệp vẫn dùng được.
- Studio chặn tạo dự án mới trùng mã. CLI kiểm tra đường dẫn, kích thước và thời điểm sửa tệp khi bạn đưa lại đường dẫn. Nếu tệp đã thay đổi hoặc dự án cũ thiếu thông tin xác minh, dùng mã thư mục để tiếp tục với bản sao đã nhập. Ví dụ với `work/bai-hoc/`, chạy `& $py -m dub bai-hoc`. Cách này vẫn dùng được khi đã di chuyển tệp gốc. Để nhập nội dung mới, đặt tên khác trước khi nhập. Không dùng lại tên cũ cho video khác.
- Khi nhập, VietDub cần chỗ trống cho cả bộ tệp tạm và bộ đang dùng. VietDub kiểm tra một khung hình, tách âm thanh và kiểm tra thời lượng trước khi thay video, WAV, phụ đề nguồn và thông tin video. Không xóa thư mục `.import-backup` khi đang phục hồi.
- Chạy bình thường sẽ giữ lời gốc đã sửa tay hoặc duyệt ở lượt ① nếu thay cấu hình chia câu. Muốn chia lại có chủ đích, chạy `& $py -m dub $src --redo segment --until segment`, kiểm tra lời gốc rồi dùng `export-translate` để đồng bộ và dịch bổ sung. `--redo-from` từ khâu nhận diện trở về trước cũng yêu cầu chia lại câu.
- Trước khi chia lại hoặc áp dụng gộp, tách, bỏ câu, VietDub lưu các tệp biên tập đang có vào `backups/source-<mốc thời gian>/` trong dự án. Để phục hồi, dừng tác vụ, sao lưu trạng thái hiện tại rồi khôi phục cùng một bộ `sentences.json`, `translated.json`, `phonemes.json`, `shortened.json`, `asr_review.json` và `manual/` nếu có. Chỉ dùng bộ khớp video gốc. Kiểm tra lại lời trước khi dựng. Thư mục kết thúc bằng `.tmp` là bản sao chưa hoàn tất.
- Khi có tác vụ ghi trên cùng dự án, đợi tác vụ kết thúc trước khi chạy `audit-terms` hoặc `qc-report --recompute`. Tính lại QC giữ nguyên tệp yêu cầu ③ đã có. Nếu kết quả thay đổi, hãy tạo lại prompt trước khi áp dụng phản hồi.
- **Gợi ý giọng** dựa trên cao độ ước tính. Mở **Chi tiết kỹ thuật** để xem cao độ và số câu mượn nhịp. Để nghe các câu này, vào **Biên tập → Lọc thêm → Mượn nhịp**.
- `long_tieng` giữ nhạc nền đã tách. `thuyet_minh` bỏ qua Demucs, giữ tiếng gốc ở 12% theo mặc định. Các cờ `--voice`, `--mode` và `--style` lưu vào `project.json`, ưu tiên hơn `config.yaml`.
- Nếu dự án lồng tiếng cũ nhận nhầm cả khoảng nghỉ là lời nói, có thể thử tách lại bằng `& $py -m dub $src --redo separate --until segment` sau khi sao lưu dữ liệu biên tập. Thao tác này có thể chạy lại nhận dạng và chia câu chưa duyệt. Kiểm tra lời gốc, mốc câu và bản dịch trước khi tiếp tục. Chỉ trộn lại bằng `--redo mix` vẫn dùng nền cũ.
- Chạy `& $py -m dub $src` để xuất với lời hiện tại. Thêm `--review-qc` để dừng khi cần biên tập hoặc `--redo mix` để trộn lại. VietDub dùng lại WAV còn hợp lệ.
- Khi so sánh các lần dựng, dùng cùng tệp nguồn ở chế độ chỉ đọc và chọn `work_dir` riêng cho từng bản thử. Báo cáo HTML có thể dùng đường dẫn đến MP4 đã xuất để tránh nhân đôi video. Giữ nguyên các tệp mà báo cáo cũ đang tham chiếu. Nếu các bản thử dùng liên kết cứng, hãy tạo bản sao riêng rồi thay thế tệp cần sửa trước khi chỉnh bằng phần mềm khác. Ghi trực tiếp sẽ thay đổi cả hai bản.
- Sao lưu `sentences.json`, `translated.json` và `phonemes.json` trước khi chia lại câu hoặc xóa dự án.

**Khi sửa mã**, xem [thứ tự chạy](dub/cli.py) và [xử lý Web](dub/web.py), kiểm thử rồi nghe lại một video ngắn.
