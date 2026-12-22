# VietDub · Ngắt cụm và thời gian đọc phụ đề song ngữ

**23/12/2026 · Đợt 7.1 · So bố cục 4 tại `e6b85e6` với bố cục 5 tại `6442ad8` trên cùng dữ liệu.**

Trong năm dự án đối chứng, số khung song ngữ có ít nhất một tiếng vượt 20 ký tự/giây giảm từ **307/1.032 (29,7%) xuống 163/1.033 (15,8%)**. Số câu có khung đọc nhanh giảm từ 188 xuống 81 trong 375 câu. Cả ba bản giữ nguyên toàn văn, thứ tự và mốc ngoài từng câu. Điều kiện dừng QC giữ nguyên.

## Cách đối chiếu

- Dùng năm dự án của [đợt 4](ket-qua-chat-luong-dot-4.md). Kiểm tra `sync.validate_timeline` trước khi lấy mốc đọc. Dùng cùng bản dịch, lời đọc riêng còn hiệu lực, thời lượng WAV đã căn và mốc nguồn. Tái tạo 15 SRT bằng bố cục 4, xác nhận khớp từng byte với các tệp đã lưu. Tạo 15 SRT mới trong thư mục riêng, không ghi vào dự án gốc.
- Dùng 42 ký tự, hai dòng cho bản đơn ngữ, một dòng mỗi tiếng cho bản song ngữ và tối thiểu 1,2 giây khi chia. Đếm ký tự sau khi gộp khoảng trắng, tính cả một dấu cách giữa các từ. Đo riêng mỗi tiếng từ mốc SRT tới mili giây. Đúng 20 ký tự/giây vẫn đọc kịp theo tiêu chí này.
- Đọc lại tệp để kiểm tra thứ tự khung, chữ từng tiếng, dòng, chồng lấn, thời gian hiện, mốc đầu và cuối từng ID. Đối chiếu với [cách chia dùng chung](../dub/mix.py) và [phép đo xem trước](../dub/preview.py). Lần rà này có ID và mốc hết lời thật. Có 105 khung nhanh trong các câu đủ thời gian nếu chỉ dời mốc, so với ước tính 110 khung khi chỉ có SRT.

## Khung song ngữ đọc nhanh

Cột Việt và Anh đếm khung của từng tiếng trong bản song ngữ. Cột cuối đếm mỗi khung một lần.

| Mẫu | Tổng khung trước → sau | Việt | Anh | Ít nhất một tiếng |
| --- | ---: | ---: | ---: | ---: |
| SO · Biểu đồ điểm số | 187 → 187 | 27 → 14 | 17 → 1 | 38 → 14 |
| KT · Hướng dẫn Docker | 236 → 237 | 31 → 14 | 76 → 33 | 93 → 39 |
| BG · Bài giảng | 456 → 456 | 31 → 21 | 77 → 32 | 99 → 46 |
| QC · Bản tin kỹ thuật | 149 → 149 | 70 → 62 | 21 → 13 | 77 → 64 |
| HT · Hội thoại tổng hợp | 4 → 4 | 0 → 0 | 0 → 0 | 0 → 0 |
| **Tổng** | **1.032 → 1.033** | **159 → 111** | **191 → 79** | **307 → 163** |

Trong 180 câu có thay đổi ở bản song ngữ, 123 câu chỉ dời mốc và 57 câu đổi chỗ ngắt. Có 112 câu giảm số khung nhanh và không câu nào tăng. KT 13 dùng thêm một khung để giữ “phiên bản” trong cùng khung, vẫn nằm trong 90,410–97,130 giây. Cả bốn khung mới đều không vượt 20 ký tự/giây.

## Cả ba bản SRT

| Tệp | Số khung | Đọc nhanh | Dưới 1,2 giây | Dòng dài nhất | Khung vượt 42 ký tự/dòng | Cắt giữa cụm được nhận diện |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vi.srt` | 608 → 608 | 104 → 104 | 9 → 9 | 42 → 42 | 0 → 0 | 30 → 11 |
| `song_ngu.srt` | 1.032 → 1.033 | 307 → 163 | 9 → 9 | 62 → 62 | 13 → 13 | 24 → 0 |
| `en.srt` | 564 → 564 | 67 → 67 | 11 → 11 | 42 → 42 | 0 → 0 | 3 → 1 |

Đã kiểm tra 2.204 khung trước và 2.205 khung sau. Không có chồng mốc, khoảng hở giữa các phần cùng câu hoặc khung mới dưới 1,2 giây. Không bản nào quá hai dòng với cấu hình này. Thời lượng ngắn nhất vẫn là 720 ms cho Việt và song ngữ, 560 ms cho Anh. Bản Anh giữ mốc nguồn. Hai bản còn lại giữ mốc đã căn. Từng câu có chia khung vẫn dành đủ thời gian cho phần cuối trước khi giọng dứt.

Cột cuối tính cả ngắt dòng và chuyển khung trong một câu, áp dụng cùng quy tắc nhận diện cụm của [bố cục 5](../dub/subtitles.py) cho cả hai lượt. Con số 0 chỉ áp dụng cho cụm được nhận diện trong bộ mẫu này. Bộ quy tắc vẫn có thể bỏ sót thuật ngữ và cách diễn đạt khác.

## Mẫu nghe và các điểm cần xem lại

- **SO 1–2.** Mốc chuyển đầu từ 2,546 về 2,244 giây giữ trọn “khách hàng” và “cửa hàng”. Dòng Anh đầu dài 38 ký tự, hiện 1,900 giây, đúng 20 ký tự/giây. Mốc 8,817 chuyển về 8,540 giây để “hill climbing” liền nhau. Đã nghe luồng Việt và xem các khung hình có phụ đề mới. Ở các mốc lấy mẫu 10,680, 11,900 và 12,900 giây, các số 74, 83 và 91 trên phụ đề khớp biểu đồ. Không thay âm thanh hoặc mốc các câu số.
- **SO 23.** Bản thử đầu giữ “mô phỏng” nhưng dòng Anh đầu thiếu 10 ms. Khi rà soát, đổi đồng thời chỗ ngắt Việt và Anh để hai phần dài hơn cùng nằm ở khung sau. Mốc mới 96,234 giây giữ liền cụm, tốc độ đỉnh 19,86 ký tự/giây. Cả hai tiếng đều đọc kịp theo tiêu chí trên.
- **KT 64 và QC 20.** Khi giữ “cài đặt” và “môi trường”, mỗi câu vẫn có hai khung nhanh. Tốc độ đỉnh tương ứng tăng từ 23,44 lên 25,47 và từ 22,18 lên 22,35 ký tự/giây. KT 64 có 78 ký tự Anh cần 3.900 ms trong 3.460 ms. QC 20 có 103 ký tự Việt cần 5.150 ms trong 4.910 ms. Thời gian nói chỉ cho phép tối đa hai và ba khung tương ứng. Nên xem lại nếu biên tập hai đoạn này.

Khi rà soát, đã nghe tiếng Việt và xem thêm ảnh trích từ các bản xuất đã lưu, ghép phụ đề mới tại mốc chọn. Ở SO 23, đồ thị vẫn hiện khi chuyển sang phần “bản mô phỏng”. Ở KT 64, tên Docker nằm ở đầu khung sau. Dòng Anh còn ngắt giữa “go” và “ahead”. Với hai khung và tối đa 42 ký tự mỗi dòng, đây là điểm ngắt duy nhất vừa cả hai dòng Anh. Ở QC 20, “môi trường” liền nhau trong khung có biểu tượng Windows và Linux. Chưa xem trọn năm video.

Mẫu thử nằm ngoài Git tại `build/doi-chieu-dot-7-1/`. Tệp `doi-chieu-15-srt.zip` có hai thư mục `truoc` và `sau`. Tệp `SO-7.1.mp4` là trích đoạn để xem với phụ đề song ngữ được gắn trực tiếp lên hình. Xuất video bình thường vẫn dùng các luồng phụ đề theo thiết lập của dự án.

## Kiểm thử

Thêm 17 ca hồi quy, gồm ba ca khi rà soát về đổi chỗ ngắt đồng thời, mốc nửa mili giây và khung 1 ms. Toàn bộ `-m pytest -q --tb=short` đạt **825/825** trong 240,92 giây. Trên dự án tạm với WAV giả lập, đổi phiên bản bố cục chỉ yêu cầu trộn lại. Sau khi chạy với `--review-qc`, không phát sinh lần tạo giọng, các WAV, timeline và báo cáo QC giữ nguyên, `exports.current` xác nhận bộ xuất. Thử riêng 3.000 câu với cả ba bản và 39.770 trường hợp sát giới hạn thời gian. Không thấy mất chữ hoặc vi phạm thời lượng tối thiểu khi chia.

[Quy tắc phụ đề](../so-tay.md#phụ-đề) · [Quyết định D025](../DECISIONS.md) · [Kiểm thử bố cục](../tests/test_subtitles_split.py)
