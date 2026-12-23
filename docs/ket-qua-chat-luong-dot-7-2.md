# VietDub · Đối chiếu hình và lời

**23/12/2026 · Đợt 7.2 · Nhánh `main`, mốc đầu phiên `df97c92`**

Trên mẫu biểu đồ SO, ba câu liên tiếp bắt đầu muộn dần so với lời gốc. Khi nghe và xem tại đầu mỗi câu Việt, cả ba số đều khớp hình. Vì vậy Studio dùng độ lệch để gợi ý người biên tập mở đoạn phim. Việc xác định đúng thời điểm hiển thị một con số hoặc một thao tác vẫn cần xem trực tiếp.

## Đối chứng

| Mẫu và câu | Đầu câu gốc (giây) | Đầu WAV (giây) | Gợi ý | Kết quả ở mốc lấy mẫu |
| --- | ---: | ---: | --- | --- |
| SO 3 | 10,520 | 10,656 | Muộn 136 ms, thuộc dãy 3–5 | Hình hiện 74% khi đọc 74. |
| SO 4 | 11,142 | 11,596 | Muộn 454 ms | Hình hiện 83% khi đọc 83. |
| SO 5 | 11,783 | 12,496 | Muộn 713 ms | Hình hiện 91% khi đọc 91 phần trăm. |
| KT 58 | 361,730 | 361,730 | Không đánh dấu | Từ trang giới thiệu ở giây 361,730 sang kho mã ở 362,200. Mốc chuyển cảnh 362,000 giúp tìm đoạn giới thiệu tệp thực hành. |
| KT 67 | 412,370 | 412,850 | Muộn 480 ms | Trang khóa học có nút giá 2 đô la ở giây 412,850 và 414,600. Lời nhắc đến mức giá này trước khi trang đăng ký hiện ở giây 417,200. |
| BG 46 | 214,430 | 215,049 | Muộn 619 ms | Khi nhắc đến lần thử đầu tiên, hình đang hiển thị bảng bốn lần thay đổi. |
| BG 156 | 793,970 | 793,433 | Sớm 537 ms | Năm 2027 đã hiện trên tiêu đề khi bắt đầu đọc câu này. |
| BG 176 | 919,050 | 919,541 | Muộn 491 ms | Mã QR đã hiện bên phải khi giọng Việt nhắc người xem quét mã. |
| QC 27 | 141,432 | 141,882 | Muộn 450 ms | Logo Kafka đang hiện dần khi giọng đề cập năm 2011 và tên Apache Kafka. |

Đã kiểm tra `sync.validate_timeline` trên dữ liệu lưu. Để thử API với SO và KT, sao chép bộ đầu vào hình, lời, WAV, chỉ mục, mốc cảnh và timeline sang thư mục tạm. Các bản sao này không mang trạng thái dựng hay MP4 đầu ra. Bản lưu KT có dấu vân tay TTS cũ nên khi mở trực tiếp, Studio vẫn yêu cầu tạo lại giọng trước khi đối chiếu. Với BG và QC, gọi trực tiếp `preview.visual_clip` trên bản sao cùng cách chuẩn bị. Không dựng lại hoặc ghi vào dự án gốc.

Bảy đoạn MP4 thử dùng hình nguồn, giọng Việt đã căn và câu kề. Đã nghe tiếng Việt và xem khung hình ở các mốc chọn. Khi giải mã tiếng về 16 kHz và so với WAV từng câu, cả chín câu SO 3–5, KT 57–59 và KT 66–68 đều cho tương quan cao nhất ở độ dịch 0 ms trong khoảng thử ±20 ms trên tối đa 1,5 giây đầu. Đây là phép kiểm tra vị trí WAV trong đoạn xem. Chưa đo độ trễ thiết bị phát, chưa nghe cả video hoặc đánh giá lại bản trộn nền.

Mẫu trên máy nằm trong `build/doi-chieu-dot-7-2/kiem-tra/` gồm `SO-4.mp4`, `KT-58.mp4`, `KT-67.mp4`, `BG-46.mp4`, `BG-156.mp4`, `BG-176.mp4`, `QC-27.mp4`, ảnh chụp Studio và các đoạn nghe. Các tệp này nằm ngoài Git.

## Kiểm tra bổ sung

- [Kiểm thử đối chiếu](../tests/test_visual_review.py) bao gồm đọc sớm và muộn, lặng đầu, mốc cắt đúng biên, ngắt dãy, thiếu video, thay WAV sau khi mở, khóa dự án và lỗi ghép hình. Câu vượt cuối video vẫn chặn xuất. Có thể xem phần còn hình và các câu khác.
- [Kiểm thử Chrome](../tests/test_studio_browser.py) ở 390 và 1366 px kiểm tra nháp, bộ lọc, mốc tuyệt đối, đóng rồi mở lại ngay, chuyển video và các trạng thái trước hoặc sau xuất. Hộp xem trên cả hai mẫu không tràn ngang. Khi thanh phát che giá ở màn hình hẹp có thể chọn **Ẩn thanh phát**.
- Đã thử thêm 20.000 đoạn ngẫu nhiên với câu ngắn, dài, sớm và muộn. Mỗi đoạn dài tối đa 30 giây và chứa cả hai mốc đầu. Nếu phần câu nằm trong video dài không quá 30 giây, đoạn xem giữ trọn phần đó.
- Trên năm bộ mẫu đã kiểm tra timeline của [đợt 7.1](ket-qua-chat-luong-dot-7-1.md), tạo lại cả ba phụ đề trong thư mục tạm. Cả 15 tệp khớp từng byte, tương ứng 375 câu và 2.205 khung. Đã xem cả tám câu được gợi ý và thêm KT 58 để đối chứng.

## Lỗi khác đã tái hiện và sửa

- Danh sách sai khóa trong JSON có mã phiên từng lọt qua kiểm tra. ID `1.9` bị ép thành `1`. Đã kiểm tra từ chối phản hồi sai cấu trúc và bảo toàn phiên đang nhập ở [lượt ②](../tests/test_translation_parts.py) và câu đã lưu ở [lượt ③](../tests/test_manual_reviews.py).
- Chuỗi `"false"` từng bật nhịp tự nhiên, `"NaN"` đặt âm gốc thành 150% và chuỗi không phải số có thể gây lỗi HTTP 500. [Kiểm thử API](../tests/test_web.py) xác nhận trả 400 và giữ nguyên cả cấu hình chung lẫn riêng.

Trong môi trường Windows của dự án, `-m dub --help` và `-m dub check` thành công. Bộ kiểm thử ban đầu đạt 825/825. Sau khi hoàn thiện, `-m pytest -q --tb=short` đạt **872/872** trong 240,53 giây, gồm cả các ca Chrome.

[Hướng dẫn sử dụng](../so-tay.md#đối-chiếu-hình-và-lời) · [Quyết định D026](../DECISIONS.md)
