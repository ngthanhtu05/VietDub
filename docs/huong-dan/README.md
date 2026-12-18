# Học VietDub từ con số 0

Bộ tài liệu này dạy bạn dùng, hiểu và sửa VietDub. Bạn không cần biết trước về lồng tiếng, xử lý âm thanh hay AI. Riêng bài 16 (sửa code) cần Python ở mức cơ bản.

Tài liệu viết theo code ngày 18/12/2026. Các ví dụ số trong bài được tính bằng chính các hàm của dự án. Nếu sau này tài liệu và code khác nhau, hãy tin code và sửa lại tài liệu.

## Mục lục

### Phần A. Dùng được

| Bài | Nội dung | Học xong bạn làm được |
|---|---|---|
| [01. Tổng quan](01-tong-quan.md) | Bài toán lồng tiếng, 9 khâu, các công cụ | Giải thích được một câu nói đi qua hệ thống thế nào |
| [02. Cài đặt](02-cai-dat.md) | Cài từng bước, ý nghĩa từng lệnh | Chạy `check` và thấy "Mọi thứ sẵn sàng." |
| [03. Video đầu tiên](03-video-dau-tien.md) | Thực hành từ link YouTube tới file MP4 | Tự lồng tiếng một video |
| [04. Giao diện Web](04-giao-dien-web.md) | 4 tab, từng nút, từng trạng thái | Làm toàn bộ công việc trên trình duyệt |

### Phần B. Hiểu được

| Bài | Nội dung | Học xong bạn trả lời được |
|---|---|---|
| [05. Cơ chế pipeline](05-co-che-pipeline.md) | Dấu vân tay, bỏ qua, chạy lại, khóa | Vì sao khâu này chạy lại còn khâu kia thì không? |
| [06. Tải, tách, nhận dạng, gom câu](06-tai-tach-nhan-dang.md) | Khâu 1 đến 4 | Câu tiếng Anh và mốc giờ từ đâu ra? |
| [07. Dịch](07-dich-thuat.md) | Khâu 5a, 5b, dịch thủ công và tự động | Vì sao prompt lại đòi số âm tiết? |
| [08. Đọc tiếng Việt](08-doc-tieng-viet.md) | Khâu 6, VieNeu-TTS, IPA, Whisper nghe lại | Sửa một từ đọc sai ở đâu? |
| [09. Căn thời gian](09-can-thoi-gian.md) | Khâu align, mượn giờ, ngữ điệu | Câu dài hơn khung thì hệ thống xử lý thế nào? |
| [10. Kiểm soát chất lượng](10-kiem-soat-chat-luong.md) | Các chỉ số QC, vòng sửa câu lỗi | QC 100% có nghĩa là video hoàn hảo không? |
| [11. Trộn, phụ đề, xuất bản](11-tron-va-xuat-ban.md) | Khâu 7 và gói YouTube | File MP4 có những track nào? |

### Phần C. Tra cứu và phát triển

| Bài | Nội dung |
|---|---|
| [12. Tra cứu lệnh](12-tra-cuu-lenh.md) | Mọi lệnh và tùy chọn dòng lệnh |
| [13. Tra cứu cấu hình](13-tra-cuu-cau-hinh.md) | Mọi khóa trong `config.yaml`, kể cả khóa ẩn |
| [14. Tra cứu file dữ liệu](14-tra-cuu-file-du-lieu.md) | Từng file trong `work/<id>/`, sửa được hay không |
| [15. Xử lý sự cố](15-xu-ly-su-co.md) | Tra theo triệu chứng |
| [16. Sửa code](16-sua-code.md) | Bản đồ module, cách thêm tính năng, bài tập có lời giải |
| [17. Bảng thuật ngữ](17-thuat-ngu.md) | Định nghĩa ngắn cho mọi từ chuyên môn |
| [18. Luồng chạy trong log](18-luong-chay-trong-log.md) | Đi theo từng dòng nhật ký của một lần chạy thật, từ lúc bấm nút tới khi có MP4 |

## Chọn lộ trình

- **Chỉ muốn lồng tiếng video:** đọc 01, 02, 03, 04. Gặp lỗi thì mở bài 15.
- **Muốn video hay hơn:** đọc thêm 07, 08, 09, 10, rồi dùng bài 13 để chỉnh cấu hình.
- **Muốn sửa code:** đọc lần lượt từ 01 đến 11, sau đó đến bài 16. Đừng bỏ qua bài 05, vì hầu hết lỗi khó hiểu khi sửa code đều liên quan tới cơ chế chạy lại.

## Quy ước trong tài liệu

- Mọi lệnh đều là lệnh PowerShell, chạy tại **thư mục gốc của dự án** (thư mục chứa `config.yaml`).
- `<id>` là mã video. Với YouTube, đó là 11 ký tự sau `v=` trong link. Ví dụ link `https://www.youtube.com/watch?v=dQw4w9WgXcQ` có `<id>` là `dQw4w9WgXcQ`.
- `work/<id>/` là thư mục chứa toàn bộ dữ liệu của một video.
- Cuối mỗi bài học có phần **Tự kiểm tra**. Hãy tự trả lời trước rồi mới mở đáp án.

## Muốn làm việc gì thì đọc ở đâu

| Việc | Đọc |
|---|---|
| Sửa một câu dịch | [Bài 03, bước 7](03-video-dau-tien.md#bước-7-sửa-một-câu-và-xuất-lại) |
| Sửa một từ tiếng Anh bị đọc sai | [Bài 08, mục 4](08-doc-tieng-viet.md#4-từ-điển-ipa-sửa-từ-đọc-sai) |
| Bắt hệ thống đọc lại một câu | [Bài 08, mục 8](08-doc-tieng-viet.md#8-bắt-đọc-lại-một-câu) |
| Đổi giọng đọc | [Bài 04, mục 3](04-giao-dien-web.md#3-tab-phòng-thu) |
| Sửa lời tiếng Anh mà Whisper nghe nhầm | [Bài 04, mục 5](04-giao-dien-web.md#5-tab-dịch--ipa) |
| Nâng tỷ lệ QC | [Bài 10, mục 5](10-kiem-soat-chat-luong.md#5-vòng-sửa-câu-trượt-qc) |
| Biết xóa file nào thì an toàn | [Bài 14](14-tra-cuu-file-du-lieu.md) |
| Hiểu một dòng log, hoặc log đứng yên có phải bị treo | [Bài 18](18-luong-chay-trong-log.md#8-log-đứng-yên-khi-nào-là-bình-thường) |
