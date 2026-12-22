# VietDub · Kết quả đợt 3

**22/12/2026 · `main` · nền đối chứng `4a7db61` kèm đợt 2.1 tại thời điểm đo · mã đợt 3 trong `0bddcff`**

Trên hai bản sao của video Docker, phần im lặng dư lớn nhất giảm từ **813 xuống 472 ms**. QC kỹ thuật đạt **71/71** sau sửa, trước đó đạt 69/71. Ngưỡng QC và mức âm mặc định giữ nguyên. Đây là kết quả trên một video hướng dẫn dài 445,823 giây.

## Cách so sánh

Windows, Python 3.11.9, PyTorch 2.5.1 CUDA 12.1, RTX 3050 Laptop 4 GB. Giọng VieNeu v3 Turbo Hải Đăng, nhiệt độ cơ sở 0,68, tối đa 8 câu/lô, không đặt seed. Bật lồng tiếng, ngữ điệu gốc, căn động, nghỉ thông minh và Whisper. Tắt **Nhịp đọc tự nhiên** trong phép so chính. Nền 100%, nền yếu 45%, âm gốc 12%, chuẩn hóa hai lượt −16 LUFS.

Hai bản sao ban đầu cùng báo cần TTS ở 10 ID 7, 9, 10, 13, 19, 51, 56, 66, 67, 68. Dựng lại bản đối chứng bằng mã trước đợt 3 rồi chuyển bộ WAV thô và chỉ mục TTS của bản đó sang bản thử. Kiểm tra 71 WAV thô, lời gốc, bản dịch và IPA giống hệt theo byte. Cách này loại ảnh hưởng của biến thiên khi sinh giọng. Không ghi vào dự án gốc.

| Lượt | TTS | WAV tạo lại | Căn và QC | Trộn và xuất |
| --- | ---: | ---: | ---: | ---: |
| Trước sửa, gồm cập nhật 10 câu cũ | 34,62 s | 10 | 4,42 s | 33,92 s |
| Sau sửa, dùng cùng WAV thô | 0,66 s | 0 | 4,59 s | 33,27 s |

Hai lượt có lượng công việc TTS khác nhau. Không dùng các thời gian này để suy ra mức tăng tốc. Cả hai qua `validate_timeline`, `exports.current` và giải mã MP4. Sau xuất, `sync.render_state` xác nhận bản hiện hành. Thử riêng trên bản sao thứ ba, hạ mức nền từ 100% xuống 80% chỉ yêu cầu `mix`, không thay WAV nào trong 71 câu.

## Mốc và khoảng nghỉ

Thời gian tính bằng giây. Cột mượn và nghỉ tính bằng mili giây. Mượn âm là bắt đầu sớm. Một giá trị duy nhất nghĩa là hai lượt giống nhau.

| ID | Mốc gốc | Đọc trước | Đọc sau | Tốc độ | Mượn | Nghỉ sau câu |
| --- | --- | --- | --- | ---: | ---: | ---: |
| 27 | 192,248–198,910 | 192,248–198,668 | 192,248–198,668 | 1,00 | 0 | 242 → 408 |
| 28 | 198,910–202,248 | 198,910–201,610 | 199,076–201,776 | 0,90 | 0 → +166 | 1.020 → 854 |
| 29 | 202,630–204,690 | 202,630–204,610 | 202,630–204,610 | 1,00 | 0 | 540 |
| 57 | 357,790–361,730 | 357,790–361,334 | 357,790–361,334 | 0,90 | 0 | 396 |
| 58 | 361,730–366,530 | 361,730–365,572 | 361,730–365,686 | 0,9266 → 0,90 | 0 | 1.113 → 764 |
| 59 | 366,690–372,230 | 366,685–372,355 | 366,450–372,120 | 1,00 | −5 → −240 | 300 → 535 |
| 66 | 409,210–412,210 | 409,220–412,670 | 409,220–412,670 | 1,00 | +10 | 180 |
| 67 | 412,370–421,210 | 412,850–421,220 | 412,850–421,220 | 1,00 | +480 | 150 |
| 68 | 421,350–426,030 | 421,370–426,030 | 421,370–426,030 | 1,00 | +20 | 380 |

- **27–29.** Hình vẫn ở sơ đồ container. Sau câu 28 là chỗ chuyển ý. Khoảng cách mốc gốc 382 ms cộng 306 ms lặng đầu câu 29 theo VAD. Dịch câu 28 trễ 166 ms giúp tách lời kết khỏi câu trước và vẫn giữ khoảng chuyển ý 854 ms. Lặng dư theo QC giảm 638 → 472 ms.
- **57–59.** Video chuyển sang kho mã ở giây 362. VAD ghi nghỉ 624 ms trong câu 58, từ 361,928 đến 362,552. WAV tiếng Việt thiếu điểm ngắt an toàn gần đó. Không chèn lặng giữa âm tiết. Giữ mốc ghim 361,730, đọc chậm nhẹ và đưa câu 59 sớm hơn. Khi nghe, câu chỉ nơi lấy mã nguồn đến gần câu giới thiệu hơn. Vẫn có nhịp thở trước câu tiếp theo. Lặng dư theo QC giảm 813 → 464 ms.
- **66–68.** Hình chuyển sang giá đăng ký ở giây 417. Câu 67 và 68 nối ý qua dấu phẩy. Giữ nguyên nhịp 150 ms và hai khoảng chèn trong câu 68 dài 130 và 90 ms. Không có khoảng chèn ở tám câu còn lại trong bảng. Mốc trong bảng thuộc bản đã cập nhật 10 WAV.
- **Toàn bài.** Không nghe thấy cắt âm cuối hay nhảy cao độ mới trong ba cụm. Tám mốc ghim lệch 0 ms, không chồng tiếng, không vượt trần tốc độ hoặc cuối video. Số câu mượn từ 80 ms tăng 13 → 15, độ dịch lớn nhất vẫn 480 ms. Rà giọng vẫn gợi ý tám câu 2, 7, 10, 14, 46, 59, 60, 61. Rà nghĩa vẫn gợi ý ID 4 và 35. Cả hai nhóm độc lập với QC.

Trên máy thử, `build/doi-chieu-dot-3/truoc.wav` và `sau.wav` mỗi tệp 46,85 giây, trích cùng ba đoạn từ MP4 đã giải mã, cách nhau một giây. Các cụm bắt đầu ở 0, 13,88 và 29,81 giây. Tệp âm thanh nằm ngoài Git.

## Seed và ngữ điệu

Với mã cũ, kiểm thử ghi nhận lô hai câu nhận `None` dù cấu hình 42. Trên GPU, sau khi tách từng câu, lần suy diễn đầu còn cho mẫu khác ở cùng độ dài. Làm nóng cùng câu, đặt lại seed rồi lấy lượt sau cho hai câu trùng từng mẫu float32 khi đổi lô 8 → 1, đảo thứ tự, đọc riêng và quay lại 42 sau khi thử 43. Độ dài lần lượt 1,76 và 1,28 giây với 42, 1,84 và 1,20 giây với 43. Kiểm thử giả lập xác nhận khi sửa riêng một câu chỉ đọc lại câu đó và khi QC chọn bản đọc lại thì lưu seed thực. ONNX mới kiểm thử bằng mô hình giả. Chưa xác minh tính lặp lại trên thiết bị khác.

Nghe thử riêng với seed 42, bật và tắt nhịp tự nhiên. Câu 28 nhấn tay ở 1,22–1,76 giây và câu hỏi 34 giữ nguyên dạng sóng. Cặp 67–68 chuyển nhiệt độ 0,78 / 0,67 thành 0,76 / 0,69. Thời lượng đổi từ 8,72 / 4,33 thành 8,52 / 4,34 giây. Khác biệt nghe nhẹ, không đủ để khuyến nghị đổi mặc định.

## Mức âm nghe thử

Đo RMS trên cùng đoạn sau giải mã mono 48 kHz, lấy MP3 nghe thử trừ âm Việt AAC của bản trộn toàn bài. Số âm nghĩa là bản thử nhỏ hơn. Cột giữa dùng cùng bộ WAV và cùng bản xuất đối chứng để tách ảnh hưởng của bộ lọc. Cột cuối đo khi đã căn lại và dùng số đo lưu trong `export.json`.

| Mẫu | Trước sửa (dB) | Đổi bộ lọc (dB) | Sau căn lại (dB) |
| --- | ---: | ---: | ---: |
| Sóng 330 Hz, 0–6 s | +4,464 | −0,265 | — |
| Sóng 330 Hz, 6–12 s | −3,520 | −0,263 | — |
| Sóng 330 Hz, 12–18 s | +1,446 | −0,274 | — |
| Docker, 25–40 s | −0,726 | −0,201 | −0,203 |
| Docker, 198–213 s | −0,670 | −0,123 | −0,076 |
| Docker, 361–376 s | −0,833 | −0,314 | −0,342 |
| Docker, 409–424 s | −0,897 | −0,346 | −0,349 |

Mẫu 330 Hz có ba biên độ 0,06 / 0,15 / 0,085 và nền im. Thử thêm 12 giây với nền yếu, hợp âm tổng hợp và tiếng Anh gốc trong hai chế độ trộn. Chênh lần lượt −0,352, −0,352 và −0,354 dB. Khi nghe thuyết minh vẫn còn tiếng Anh ở mức nhỏ. Bộ trộn có thể còn lệch nhẹ do mã hóa và xử lý động trên đoạn ngắn.

## Kiểm tra

- `.venv\Scripts\python.exe -m dub --help` và `-m dub check` thành công. `-m pytest -q --tb=short` đạt **646/646** trong 166,04 giây.
- Hai bộ SRT đều đủ chữ, đúng thứ tự, tối đa hai dòng, không chồng mốc. Việt và song ngữ có 129 và 236 khung từ 0 đến 445,270 giây, ngắn nhất 1,002 giây. Anh có 129 khung đến 445,256 giây, ngắn nhất 1,1 giây. Đã kiểm tra ranh giới câu thay đổi trong bảng. Chưa thay thuật toán chia phụ đề.
- Studio ở 1440 × 920 và 390 × 844 hiển thị số đo toàn bài hoặc thông báo ước lượng. Kiểm tra mẫu chưa dịch, đã dịch chưa QC, chờ sửa, xuất có và không cảnh báo, bản cũ. Nháp còn khi đổi tab và hủy chuyển dự án. Hai cửa sổ cùng sửa báo xung đột và giữ cả hai lời. Đóng trình duyệt thử có log Windows ngắt kết nối 10054, không thấy lỗi ghi dữ liệu.

[Kế hoạch chất lượng](ke-hoach-chat-luong-dot-3-4.md) · [Quyết định kỹ thuật](../DECISIONS.md)
