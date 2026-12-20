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

3. Khi không còn câu cần biên tập, VietDub tự xuất video. Bạn cũng có thể chọn **Giữ lời và xuất MP4** để bỏ qua lượt ③.

Với video dài, trong **Dịch & IPA** đổi **Gửi cả bài** thành tối đa 20, 40 hoặc 80 câu mỗi phần. Chọn từng phần, sao chép prompt và nhập JSON riêng. Các phần có thể đến khác thứ tự. Sau khi nhập, bạn có thể đóng Studio rồi mở lại để dịch tiếp. Bản dịch đang dùng được giữ nguyên đến khi đủ câu. Xem [cách dịch từng phần](so-tay.md#dịch-từng-phần).

Để tự sửa, mở **Biên tập**, nghe từng câu rồi chỉnh lời Việt hoặc ngữ điệu. **Lưu sửa đổi** giữ bản sửa để dựng sau. **Dựng lại video** lưu và chạy lại phần đọc, căn giờ và xuất video. Xem [cách lọc và nghe lại câu](so-tay.md#biên-tập-trong-studio).

Nếu hai cửa sổ cùng sửa một câu hoặc mục IPA, Studio sẽ hiển thị hai giá trị khi có xung đột. Chọn **Giữ bản nháp** hoặc **Dùng bản đã lưu** rồi lưu lại. Trong **Biên tập → Lọc thêm**, có thể xem riêng các câu cần **Rà lời gốc** và các câu **Trong prompt ③**.

Trong **Bộ trộn âm**, **Lưu** và **Lưu & xuất lại MP4** chỉ áp dụng cho video đang mở. Dùng **Đặt làm mặc định** để đổi thiết lập chung cho video mới và các mục chưa lưu riêng. [Cấu hình thường dùng](config.yaml) được ưu tiên hơn [cấu hình nâng cao](config.advanced.yaml).

## Kết quả

Dùng **Tải MP4** trong Studio hoặc mở `work/<id>/out/dubbed.mp4`. Mặc định, bạn có thể chuyển giữa tiếng Việt và tiếng gốc, bật phụ đề Việt hoặc song ngữ. Cùng thư mục có `vi.srt`, `song_ngu.srt`, `en.srt` và, ở chế độ lồng tiếng, `nhac_nen.m4a`.

Với liên kết YouTube có mã bắt đầu bằng `_` hoặc `-`, VietDub thêm `yt_` trước mã để đặt tên thư mục dự án mới. Mã video gốc vẫn nằm trong `meta.json`.

Nếu trình phát đang khóa tệp, bản mới có thể mang tên `dubbed_new.mp4` hoặc `nhac_nen_new.m4a`. Studio đọc `work/<id>/export.json` để phát và tải đúng bản. Khi hiện **Tải bản cũ**, hãy xem lý do và khâu cần chạy lại trong Phòng thu. Đổi riêng âm lượng cho phép giữ giọng và QC còn hợp lệ.

Nhật ký cho biết khâu đang chạy. **Chờ biên tập** là lúc cần xem lại lời trước khi trộn. Khi tác vụ kết thúc trong lúc bạn đang sửa video khác, bấm **Mở kết quả** để chuyển đến dự án vừa xử lý.

Phụ đề ưu tiên giữ liền cụm từ, tên riêng và số kèm đơn vị. Nếu cần giới hạn chiều rộng phụ đề song ngữ ngay cả khi câu quá ngắn để chia khung, bật `mix.subtitle_wrap_bilingual_overflow` trong [cấu hình nâng cao](config.advanced.yaml). Để áp dụng cách ngắt mới cho video cũ, vào **Phòng thu → Lưu & xuất lại MP4**. Chỉ mở dự án sẽ giữ nguyên bản xuất cũ. Xem [quy tắc ngắt phụ đề](so-tay.md#phụ-đề).

Để nhập tệp trên máy, đổi giọng, sửa phát âm hoặc chạy lại một khâu, xem [sổ tay thao tác và xử lý lỗi](so-tay.md).

## Giữ an toàn cho dự án đang làm

- Khi hai tệp trùng tên hoặc tệp gốc đã thay đổi, dùng mã dự án để tiếp tục với bản đã nhập. Đặt tên khác cho video mới để giữ cả hai. VietDub kiểm tra hình và tiếng trước khi thay bộ tệp nguồn.
- Lời gốc đã sửa tay hoặc duyệt ở lượt ① được giữ khi chạy bình thường. Khi chủ động chia lại câu, VietDub sao lưu dữ liệu biên tập vào `work/<id>/backups/`.
- Nếu một dự án hiện **Cần kiểm tra**, bấm vào dự án để xem chi tiết lỗi. Các dự án còn lại vẫn mở được. Xem [cách chạy lại và phục hồi](so-tay.md#chạy-lại-an-toàn).
- VietDub chuẩn bị MP4, phụ đề và nhạc nền trong thư mục tạm trước khi thay bản xuất. Các SRT đã sửa ngoài hoặc chưa xác định được phiên bản được sao lưu vào `work/<id>/backups/subtitles-*/` nếu nội dung sắp bị thay đổi.

## Kiểm thử

Sau khi cài ứng dụng, cài thêm các gói kiểm thử rồi chạy bộ kiểm thử.

```powershell
.venv\Scripts\python.exe -m pip install -c constraints.txt -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```
