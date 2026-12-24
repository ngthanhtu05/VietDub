# VietDub

VietDub lồng tiếng Việt cho video YouTube hoặc tệp trên máy. Mặc định, ứng dụng nhận dạng tiếng Anh và dùng một giọng VieNeu cho cả video. Máy của bạn xử lý âm thanh và xuất MP4. Bạn tự gửi prompt cho ChatGPT hoặc Claude rồi dán JSON vào VietDub. Không cần khóa API.

**[Sổ tay VietDub](so-tay.md)** · [Cấu hình](config.yaml) · [Mẫu dịch](prompts/manual_translate.txt)

## Cài đặt trên Windows

Chạy PowerShell tại thư mục chứa `config.yaml`. Các lệnh sau dùng Python 3.11 và PyTorch CUDA 12.1 cho GPU NVIDIA.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
.venv\Scripts\python.exe -m pip install -c constraints.txt -r requirements.txt
.venv\Scripts\python.exe -m pip install demucs==4.0.1 vieneu --no-deps
.venv\Scripts\python.exe -m dub check
```

Lần đầu sử dụng cần mạng để tải mô hình. Nếu máy chưa có FFmpeg, VietDub dùng bản đi kèm `imageio-ffmpeg`.

Để bổ sung hỗ trợ tải YouTube cho môi trường cũ đang báo thiếu `impersonation`, chạy `.venv\Scripts\python.exe -m pip install -c constraints.txt "yt-dlp[default,curl-cffi]"`. Cài mới từ `requirements.txt` đã bao gồm gói này.

VietDub dùng trực tiếp bộ đọc VieNeu. Lệnh `pip check` có thể báo VieNeu thiếu Gradio vì quy trình cài đặt bỏ qua giao diện riêng của thư viện này. Dùng `python -m dub check` trong môi trường ảo để kiểm tra các thành phần Studio sử dụng.

## Làm video đầu tiên

Trong **Phòng thu**, thanh tiến độ hiển thị sáu bước từ **Nhập video** đến **Xuất MP4**. Bấm **5 Biên tập** để mở các câu cần nghe lại, kể cả khi đã có MP4. Tab **Biên tập** trên thanh chính cho phép quay lại bảng lời thoại và bộ lọc đang dùng.

1. Mở [start.bat](start.bat) và vào [VietDub Studio](http://127.0.0.1:8765). Trong **Dự án mới**, dán liên kết YouTube hoặc bấm **Chọn tệp** để dùng video trên máy. Nếu cần rà tên riêng hoặc thuật ngữ, tích ô kiểm tra lời gốc. Bấm **Tạo prompt**.
2. Có ba lượt trao đổi với ChatGPT hoặc Claude. **Chỉ lượt ② bắt buộc.**

   | Lượt | Thao tác |
   |---|---|
   | ① Duyệt lời gốc | Mở **Dịch & IPA → Rà lời gốc**, dán phản hồi, chọn **Xem đề xuất**, nghe lại chỗ chưa chắc rồi **Duyệt và tạo prompt ②**. |
   | ② Dịch tiếng Việt | Trong **Dịch & IPA**, sao chép prompt sang ChatGPT hoặc Claude, dán JSON trả về và chọn **Nhập bản dịch và dựng video**. Để lưu bản dịch trước, chọn **••• → Chỉ nhập JSON**. |
   | ③ Sửa sau khi nghe | Mở **Biên tập → Sửa bằng AI**. Bấm **Tạo và sao chép prompt**, gửi sang ChatGPT hoặc Claude, dán JSON rồi chọn **Áp dụng và kiểm tra lại**. |

3. Khi không còn câu cần biên tập, VietDub tự xuất video. Bạn cũng có thể chọn **Giữ lời và xuất MP4** để bỏ qua lượt ③ nếu lời đọc nằm trong thời lượng video. Nếu câu cuối vượt mốc, mở **Biên tập → Cần nghe lại**, rút gọn lời hoặc dùng **Sửa bằng AI**, rồi dựng lại.

Với video dài, trong **Dịch & IPA** đổi **Gửi cả bài** thành tối đa 20, 40 hoặc 80 câu mỗi phần. Chọn từng phần, sao chép prompt và nhập JSON riêng. Các phần có thể đến khác thứ tự. Sau khi nhập, bạn có thể đóng Studio rồi mở lại để dịch tiếp. Bản dịch đang dùng được giữ nguyên đến khi đủ câu. Xem [cách dịch từng phần](so-tay.md#dịch-từng-phần).

Mở **Dịch & IPA → Phần đã nhận và bản sao** để xem và sửa JSON đang chờ, hủy phiên hoặc khôi phục bản sao. Nếu bạn đã sửa IPA bằng tay, một phản hồi lặp lại cách đọc cũ sẽ giữ nguyên bản sửa. Nếu có xung đột, bỏ mục đó khỏi JSON hoặc sửa bảng IPA trước khi nhập.

Mỗi khối JSON ở lượt ② cần đúng `source_id` của prompt hiện tại, kể cả khi dịch bổ sung. Nếu thiếu mã, hãy yêu cầu ChatGPT hoặc Claude trả lại đúng định dạng. Với dự án cũ chưa từng dùng mã, xem [cách kiểm tra và nhập JSON cũ](so-tay.md#nhập-json-cũ). Khi ghi lời hoặc IPA gặp lỗi, VietDub khôi phục bộ dữ liệu trước lần nhập.

Để tự sửa, mở **Biên tập**, chỉnh lời Việt hoặc ngữ điệu rồi bấm **Nghe thử** ngay dưới câu. Bạn có thể xem chữ thực tế gửi cho VieNeu, nghe **Một câu** hoặc **Cùng câu kề**, rồi so sánh **Giọng gốc**, **Bản đã căn** và **Nghe bản thử**. Không cần lưu hay dựng lại MP4 để thử. Bản thử chưa căn giờ, chưa qua QC và chưa trộn nền.

Để **nhấn một cụm từ**, bôi đen 1–8 từ liền nhau trong ô lời Việt, bấm **Nhấn cụm → Nghe thử**. Bật hoặc tắt **Nhấn cụm đang chọn** rồi bấm **Nghe bản thử** để đối chiếu. Chọn **Lưu sửa đổi** để giữ lựa chọn hoặc **Dựng lại video** để áp dụng. Whisper tìm mốc từ trên giọng Việt. Khi không xác định được mốc đáng tin cậy, VietDub giữ giọng cũ và báo **Chưa khớp mốc từ**.

Trong **Nghe thử**, bật hoặc tắt **Nhịp đọc tự nhiên** rồi bấm **Nghe bản thử** để so sánh. Chế độ này gợi ngắt giữa các vế câu và tự chọn tối đa một cụm nhấn, ưu tiên phủ định, số kèm đơn vị và ý chính. Cụm chọn tay được ưu tiên ngay cả khi chế độ tự động tắt. Khi bật cả **Giữ ngữ điệu gốc**, VietDub điều chỉnh nhẹ độ biểu cảm giữa các câu nối ý. Để dùng cho video đang mở, bật **Phòng thu → Nhịp đọc tự nhiên** và chọn **Lưu & xuất lại MP4**. Mặc định tính năng này tắt để giữ cách đọc hiện có.

Với câu Việt–Anh, **Nghe thử** hiển thị IPA áp dụng cho các tên và chữ viết tắt đã nhận diện. Ví dụ, `RabbitMQ`, `MongoDB` và `Node.js` được xử lý theo cụm. Chỉnh cách đọc trong **Dịch & IPA**. Phụ đề vẫn giữ tên ban đầu. Xem [cách nhấn cụm và kiểm tra phát âm](so-tay.md#nhấn-cụm-và-phát-âm-việtanh).

Khi có dữ liệu phát hiện giọng nói (VAD), VietDub tính thời gian thực sự có lời để tránh ngắt thêm vào câu chật. Các cụm như “ý nghĩa”, “một điều quan trọng” và “thì hiện tại đơn” được giữ liền khi gợi ngắt.

Sau khi căn giờ, chọn **Biên tập → Rà giọng** để tìm câu có khoảng nghỉ, tiếng lấy hơi, cao độ, âm cuối hoặc tốc độ đáng nghe lại. Mở **Chi tiết kỹ thuật** để xem mốc nghỉ trên video và phần trùng với khoảng nghỉ gốc hoặc khoảng chèn khi căn. Các gợi ý này tách riêng khỏi tỷ lệ QC và không làm dừng xuất video. Xem [cách thử nhịp đọc và rà giọng](so-tay.md#nhịp-đọc-tự-nhiên-và-rà-giọng).

Để biết giọng Việt có khớp với số liệu hoặc thao tác trên màn hình, chọn **Biên tập → Lọc thêm → Xem lại hình**. Bấm **Xem hình** dưới câu để phát hình gốc cùng giọng đã căn và câu kề, kể cả trước khi xuất MP4. **Đặt mốc hình** và **Đặt mốc lời** để đo chênh lệch ngay trong lần xem. Xem [cách đối chiếu hình và lời](so-tay.md#đối-chiếu-hình-và-lời).

Trong **Biên tập → Xem phụ đề**, chọn **Tiếng Việt**, **Song ngữ** hoặc **Tiếng Anh** rồi lọc **Đọc nhanh**. Studio đánh dấu riêng từng tiếng vượt 20 ký tự/giây. Chọn mã câu để sửa lời Việt. Chỉ số này là gợi ý biên tập, không chặn xuất video. Khi chưa có mốc đã căn phù hợp, Studio ghi rõ mốc dự kiến.

**Hoàn tác** dưới câu bỏ thay đổi chưa lưu của câu đó. **Lưu sửa đổi** giữ bản sửa để dựng sau. Vào **Lịch sử chỉnh sửa** để so sánh và khôi phục lời, ngữ điệu và IPA đã lưu. **Dựng lại video** lưu rồi chạy lại phần đọc, căn giờ và xuất video. Xem [hướng dẫn biên tập](so-tay.md#biên-tập-trong-studio).

Studio tự giữ **lời Việt, ngữ điệu, cụm nhấn, bảng IPA và thiết lập Bộ trộn âm** đang sửa trong trình duyệt. Nếu tải lại hoặc đóng nhầm trang, mở lại Studio trong cùng hồ sơ trình duyệt và cùng địa chỉ. Chọn video có dấu **Nháp**, bấm **Xem nháp → Khôi phục**. Kiểm tra rồi chọn **Lưu sửa đổi** cho lời, **Lưu & Kiểm tra IPA** cho phát âm và **Lưu** trong Phòng thu cho thiết lập. Khôi phục chỉ điền các ô sửa. Xem [cách quản lý nháp trên máy](so-tay.md#bản-nháp-trên-máy).

Khi chuyển video, chọn **Hủy** nếu muốn ở lại và lưu tiếp. Hãy sao chép trước lời gốc đang sửa và các phản hồi JSON chưa gửi vì chúng nằm ngoài phần tự lưu. Lưu hoặc bỏ nháp IPA trước khi thay lời gốc. Nếu muốn xóa toàn bộ IPA riêng của video, nhập `{}` rồi bấm **Lưu & Kiểm tra IPA**. Ô trống được coi là JSON đang gõ dở.

Nếu trình duyệt báo không thể cập nhật nháp, hãy lưu hoặc sao chép trước khi đóng trang. Khi ghi lời gốc, phần dịch đang chờ, lời Việt hoặc IPA gặp lỗi, Studio phục hồi bộ tệp trước lần lưu để bạn có thể thử lại.

Nếu hai cửa sổ cùng sửa một câu, mục IPA hoặc thiết lập Phòng thu, Studio sẽ hiển thị hai giá trị khi có xung đột. Chọn **Giữ bản nháp** hoặc **Dùng bản đã lưu** rồi lưu lại. Mỗi thuật ngữ IPA cần một phiên âm bằng chữ, kể cả khi tên có nhiều cách viết hoa. Trong **Biên tập → Lọc thêm**, có thể xem riêng các câu cần **Rà lời gốc** và các câu **Trong prompt ③**.

Trong **Bộ trộn âm**, **Lưu** và **Lưu & xuất lại MP4** chỉ áp dụng cho video đang mở. Dùng **Đặt làm mặc định** để đổi thiết lập chung cho video mới và các mục chưa lưu riêng. [Cấu hình thường dùng](config.yaml) được ưu tiên hơn [cấu hình nâng cao](config.advanced.yaml).

**Nghe thử 15s** bắt đầu ở vị trí đang xem hoặc mốc bạn nhập. Studio cho biết thời lượng phát được và cách đo âm lượng. Gần cuối video, đoạn thử có thể ngắn hơn 15 giây. Xem [cách đặt seed và kiểm tra khoảng nghỉ](so-tay.md#đặt-seed-và-kiểm-tra-khoảng-nghỉ).

Trước khi dựng, xem số câu dự kiến cần đọc hoặc kiểm tra lại và số câu cần căn giờ. Khi chỉ đổi mức âm và các đầu vào khác còn hợp lệ, **Lưu & xuất lại MP4** chỉ trộn lại. Nếu IPA còn nháp, chọn **Lưu IPA và xem lại** để cập nhật dự báo hoặc **Dùng IPA đã lưu** để giữ nháp cho lần sau. Xem [cách kiểm tra trước khi dựng](so-tay.md#trước-khi-dựng-video).

**Khi nâng cấp**, lần dựng đầu có thể cần tạo lại toàn bộ giọng vì các WAV cũ thiếu thông tin về bộ tạo. Mở video để xem không tự chạy lại quy trình.

## Kết quả

Dùng **Tải MP4** trong Studio hoặc mở `work/<id>/out/dubbed.mp4`. Mặc định, bạn có thể chuyển giữa tiếng Việt và tiếng gốc, bật phụ đề Việt hoặc song ngữ. Cùng thư mục có `vi.srt`, `song_ngu.srt`, `en.srt` và, ở chế độ lồng tiếng, `nhac_nen.m4a`.

Với liên kết YouTube có mã bắt đầu bằng `_` hoặc `-`, VietDub thêm `yt_` trước mã để đặt tên thư mục dự án mới. Mã video gốc vẫn nằm trong `meta.json`.

Nếu trình phát đang khóa tệp, bản mới có thể mang tên `dubbed_new.mp4` hoặc `nhac_nen_new.m4a`. Studio đọc `work/<id>/export.json` để phát và tải đúng bản. Khi hiện **Tải bản cũ**, hãy xem lý do và khâu cần chạy lại trong Phòng thu. Đổi riêng âm lượng cho phép giữ giọng và QC còn hợp lệ.

Nhật ký cho biết khâu đang chạy. **Chờ biên tập** là lúc cần xem lại lời trước khi trộn. Khi tác vụ kết thúc trong lúc bạn đang sửa video khác, bấm **Mở kết quả** để chuyển đến dự án vừa xử lý.

Sau khi đổi giọng, sửa lời hoặc thay WAV, hãy tạo giọng và căn giờ lại trước khi dùng lượt ③. Chỉ đổi âm lượng vẫn dùng lại được QC. Khi đọc số, VietDub đối chiếu dấu thập phân với lời gốc và giữ cách viết trên phụ đề. Xem [quy ước số và đơn vị](so-tay.md#số-và-đơn-vị).

Trong **Biên tập → Đối chiếu dịch**, kiểm tra các gợi ý về đơn vị, tỷ lệ, chiều tăng giảm, phủ định và điều kiện. Chẳng hạn, `100 Mbps` và `100 MB/s` có cách đọc và ý nghĩa khác nhau. Để giọng đọc phân biệt giờ với tỷ lệ, giữ ngữ cảnh như “lúc 16:10” hoặc “tỷ lệ 16:10”. Dùng **Nghe thử** để kiểm tra câu trước khi dựng lại.

Phụ đề ưu tiên giữ liền cụm từ, tên riêng và số kèm đơn vị. Bản song ngữ điều chỉnh mốc chuyển khung theo thời gian cần đọc cả hai tiếng, giữ nguyên mốc đầu và cuối từng câu. Nếu câu quá ngắn, có thể bật `mix.subtitle_wrap_bilingual_overflow` trong [cấu hình nâng cao](config.advanced.yaml) để cho phép xuống thêm dòng. Để áp dụng cách ngắt mới cho video cũ, vào **Phòng thu → Lưu & xuất lại MP4**. Chỉ mở dự án sẽ giữ nguyên bản xuất cũ. Xem [quy tắc ngắt phụ đề](so-tay.md#phụ-đề).

Để nhập tệp trên máy, đổi giọng, sửa phát âm hoặc chạy lại một khâu, xem [sổ tay thao tác và xử lý lỗi](so-tay.md).

## Giữ an toàn cho dự án đang làm

- Với video nhiều nhạc và tiếng động, mở **Dịch & IPA → Rà lời gốc** để nghe những [khoảng Whisper đã thử nhận dạng lại](so-tay.md#ba-lượt-với-chatgpt-hoặc-claude). Tiếng nhạc có thể bị nhận nhầm thành lời, còn tiếng gọi ngắn có thể bị bỏ sót.
- Khi hai tệp trùng tên hoặc tệp gốc đã thay đổi, dùng mã dự án để tiếp tục với bản đã nhập. Đặt tên khác cho video mới để giữ cả hai. VietDub kiểm tra hình và tiếng trước khi thay bộ tệp nguồn.
- Lời gốc đã sửa tay hoặc duyệt ở lượt ① được giữ khi chạy bình thường. Đổi một dự án đã dịch từ `thuyet_minh` sang `long_tieng` chỉ tách nhạc nền và trộn lại mà không chia lại câu (chỉ nhận dạng lại trên giọng đã tách khi chủ động `--redo asr`). Khi chia lại câu trên dự án đã có bản dịch hoặc dùng `--redo segment`, VietDub sao lưu dữ liệu biên tập vào `work/<id>/backups/`.
- Nếu một dự án hiện **Cần phục hồi** sau lần ghi hoặc nhập bị gián đoạn, bấm vào dự án trong thư viện và xác nhận để phục hồi ngay trên Studio. Nếu hiện **Cần kiểm tra**, bấm vào dự án để xem chi tiết lỗi. Các dự án còn lại vẫn mở được. Xem [cách chạy lại và phục hồi](so-tay.md#chạy-lại-an-toàn).
- VietDub chuẩn bị MP4, phụ đề và nhạc nền trong thư mục tạm trước khi thay bản xuất. Các SRT đã sửa ngoài hoặc chưa xác định được phiên bản được sao lưu vào `work/<id>/backups/subtitles-*/` nếu nội dung sắp bị thay đổi.

## Kiểm thử

Sau khi cài ứng dụng, cài thêm các gói kiểm thử rồi chạy bộ kiểm thử.

```powershell
.venv\Scripts\python.exe -m pip install -c constraints.txt -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```
