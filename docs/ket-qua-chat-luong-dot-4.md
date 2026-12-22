# VietDub · Phụ đề và đối chứng chất lượng đợt 4

**22/12/2026 · `main` · nền đối chứng `4a7db61` kèm đợt 2.1 và 3 tại thời điểm đo · mã đợt 4 trong `0bddcff`**

Trên năm dự án, 307 trong 1.032 khung song ngữ có ít nhất một tiếng vượt 20 ký tự/giây. Riêng Docker có 93/236 khung như vậy dù cả 71 câu đều đạt QC kỹ thuật. Studio đã cho lọc theo từng tiếng và quay lại câu cần sửa.

## Bộ mẫu dùng lại

Trên máy thử, mở `build/doi-chieu-dot-4/bo-mau/` hoặc giải nén `build/doi-chieu-dot-4/bo-mau-dot-4.zip`. Tám MP4 có hai luồng âm thanh (Việt, gốc) và ba phụ đề (Việt, song ngữ, Anh). Kèm SRT rời tính từ đầu từng đoạn. Mốc trong bảng và số khung ở báo cáo tính từ đầu video đầy đủ. Dữ liệu video, lời dịch và âm thanh nằm ngoài Git.

| Mã tệp | Mẫu và ID | Đoạn nguồn (giây) | Điều cần kiểm tra khi dùng lại |
| --- | --- | --- | --- |
| KT-28 | Docker 27–29 | 192,100–204,980 | Giữ nhịp chuyển ý, phát âm Docker và container. |
| KT-58 | Docker 57–59 | 357,700–372,530 | Nhận ra kho mã hiện ở giây 362, phân biệt hơi thở với lời bị cắt. |
| KT-67 | Docker 66–68 | 409,200–426,240 | Tên miền, giá 2 đô la, nhịp nối khi sang trang giá. |
| HT | Hội thoại tổng hợp 1–4 | 0–12 | Đổi vai đúng mốc, phân biệt câu hỏi 10 phút và câu trả lời 5 phút. |
| NH | Nhạc mở đầu bài giảng BG, câu 1–2 | 0–23,350 | Giữ nhạc rồi vào lời, phân biệt tháng 5 với sắc thái phỏng đoán. |
| BG | Bài giảng về mô hình AI 14–16 | 76–94 | Giữ 1.000 câu hỏi, 150–250 mili giây và 10 xu cho một triệu token. |
| SO | Biểu đồ điểm đánh giá 1–6 | 0–15,300 | Đối chiếu dãy số đọc nhanh với hình và những khung dưới 1,2 giây. |
| QC | Bản tin thiết kế hệ thống 43–45 | 256,750–265,320 | Tách cảnh báo tốc độ giọng của cả cụm khỏi tập câu cần sửa ở lượt ③. |

**Cách đo.** Hai lượt dùng cùng lời, IPA, WAV và timeline. KT dùng bản sao sau [đợt 3](ket-qua-chat-luong-dot-3.md). HT dùng hai vai Anh tổng hợp bằng Microsoft Zira và David, thuyết minh một giọng Hải Đăng, âm gốc 12%, hình đổi bên theo vai. BG, SO và QC dùng bản dựng lưu tại máy, đã kiểm tra `validate_timeline` trước khi dùng. Các mẫu còn lại ở chế độ lồng tiếng. Không dựng lại dự án thật. Đây là so sánh tính năng rà phụ đề trên bản dựng cố định.

Với cùng cấu hình 42 ký tự, hai dòng, tối thiểu 1,2 giây khi chia và một dòng mỗi tiếng trong bản song ngữ, tạo ba SRT vào `truoc/<mã>/` và `sau/<mã>/` dưới `build/doi-chieu-dot-4/`. So từng khung với kết quả `preview-subtitles`, so toàn văn, thứ tự, thời gian, dòng và byte tệp. Đo độc lập từ chữ và hai mốc mili giây. Gộp khoảng trắng thành một dấu cách, tính cả dấu cách, chia số ký tự cho thời gian hiện. Với bản song ngữ có xuống thêm dòng, kiểm thử riêng trên dữ liệu tổng hợp trước khi ghép hai tiếng.

## Tốc độ đọc và bố cục

**Trước → sau.** Cả 15 tệp SRT giống từng byte. Đã đối chiếu 2.204 khung. Trước sửa phải đo ngoài Studio, sau sửa số đo và danh sách vượt mốc trong API khớp cách tính độc lập. Bảng ghi số khung vượt mốc trên tổng số khung. Một khung song ngữ có thể thuộc cả hai nhóm.

| Dự án | Việt | Song ngữ, dòng Việt | Song ngữ, dòng Anh | Song ngữ, ít nhất một tiếng | Anh |
| --- | ---: | ---: | ---: | ---: | ---: |
| KT | 26/129 | 31/236 | 76/236 | 93/236 | 23/129 |
| HT | 0/4 | 0/4 | 0/4 | 0/4 | 0/4 |
| BG, gồm NH | 20/275 | 31/456 | 77/456 | 99/456 | 42/259 |
| SO | 15/113 | 27/187 | 17/187 | 38/187 | 0/97 |
| QC | 43/87 | 70/149 | 21/149 | 77/149 | 2/75 |

Các số 28/129 và 36/236 trong kế hoạch là của bản Docker cũ. Bản sau đợt 3 đã cập nhật 10 WAV và căn lại. Đợt 4 giữ nguyên cách chia, phiên bản bố cục và các ngưỡng QC.

| Dự án | Mốc đầu–cuối Việt và song ngữ (s) | Mốc đầu–cuối Anh (s) | Khung dưới 1,2 s Việt / song ngữ / Anh | Ngắn nhất Việt / Anh (ms) | Song ngữ vượt 42 ký tự, dài nhất |
| --- | --- | --- | ---: | ---: | ---: |
| KT | 0–445,270 | 0–445,256 | 1 / 1 / 1 | 1.002 / 1.100 | 3 khung, 62 |
| HT | 0,150–11,620 | 0,150–11,620 | 0 / 0 / 0 | 1.800 / 1.800 | 0 khung, 35 |
| BG | 13,870–938,550 | 13,870–938,550 | 5 / 5 / 7 | 793 / 560 | 8 khung, 51 |
| SO | 0,344–355,250 | 0,344–355,250 | 3 / 3 / 3 | 720 / 622 | 2 khung, 50 |
| QC | 0,056–269,720 | 0,056–269,720 | 0 / 0 / 0 | 1.300 / 1.296 | 0 khung, 42 |

Không mất hoặc đảo chữ, không chồng mốc, không quá hai dòng. Các bản đơn ngữ đều trong giới hạn chiều rộng. Bản song ngữ có 13 khung vượt chiều rộng. Ở SO, ranh giới khung 1–2 tách “cửa hàng”, khung 4–5 tách “hill climbing”. Đây là chỗ cần nghe và đọc lại dù chưa vượt mốc tốc độ. Chưa đổi thuật toán vì cần đối chứng riêng tác động lên độ dài dòng, thời gian và tiếng còn lại.

## Đánh giá theo từng mặt

Các mốc, số đo giọng và cờ rà soát dưới đây giữ nguyên ở hai lượt. Nhãn tốc độ và bộ lọc là phần mới. Đã nghe đối chiếu hai luồng, kiểm tra mẫu hình và phụ đề ở các đoạn trong bảng.

- **Phát âm.** KT 66–68 nghe phân biệt được tên NetNinja và phần tên miền, từ điển nhận diện `Net Ninja` với IPA `nˈɛt nˈɪndʒə`. Ở SO 1, `eval` có IPA `ˌiːvˈæl` nhưng âm cuối nghe chưa rõ. Rà giọng không báo câu này. Cần người nghe đánh giá tên kỹ thuật, không thể kết luận chỉ qua IPA.
- **Nhịp.** KT 28 và 58 giữ khoảng nghỉ 854 và 764 ms. Nghe thấy nhịp lấy hơi ở KT 59 gần 369,680 giây, lời sau vẫn liền nghĩa. HT 2–4 đọc ở 0,90×, dư lặng 1.150, 619 và 911 ms. Đáp lời có khoảng chờ dù mọi khung dưới mốc đọc nhanh. QC 43–45 đọc gấp ở 1,1721×. Câu 44 có dòng Việt song ngữ đạt 26,50 ký tự/giây.
- **Nghĩa và số liệu.** HT giữ đúng câu hỏi, phủ định và hai số 10, 5. BG 14–16 giữ số và đơn vị, dòng Anh song ngữ có lúc đạt 24,23 ký tự/giây. NH 1 có hai gợi ý dễ báo nhầm. “May” chỉ tháng, “If we look at” là cách dẫn nhập. KT 35 dùng câu hỏi tu từ kết bằng “mà?”, cần xét sắc thái trước khi thêm phủ định. Các phép kiểm tra tự động không nhận ra vấn đề ranh giới cụm ở SO.
- **Đồng bộ hình.** KT 58 bắt đầu ở 361,730 s, trang kho mã xuất hiện gần 362 s. KT 67 bắt đầu trễ 480 ms so với mốc gốc, hình qua bảng giá ở 417 s. HT đổi vai theo màu và vị trí, bốn mốc đầu không lệch. Ở SO 3–5, độ trễ tăng từ 136 lên 454 và 713 ms. Hai khung số đầu chỉ hiện 760 và 720 ms. Mức trễ vẫn nằm trong biên mượn, nhưng nên đối chiếu đồ thị bằng mắt.

## Phân biệt các nhóm cần rà

Kết quả tính lại với `qc.evaluate_timeline`, `voice_review.review`, `fidelity.review` và `translate.qc_groups` ở chế độ xem. Cột rà nghĩa đếm gợi ý, các cột khác đếm câu. Không cộng các cột thành điểm tổng.

| Dự án | QC kỹ thuật cần rà | Rà giọng | Rà nghĩa | ID trong prompt ③ |
| --- | ---: | ---: | ---: | --- |
| KT | 0 | 8 | 2 | Không có |
| HT | 3 | 0 | 0 | 2, 3, 4 |
| BG | 0 | 22 | 8 | Không có |
| SO | 0 | 3 | 3 | Không có |
| QC | 3 | 4 | 0 | 43 |

Ở mẫu QC, cả cụm 43–45 vượt tốc độ, bộ chọn chỉ đề nghị sửa câu 43. Ở KT, có 14 khung vượt cả hai tiếng, nên tổng theo khung là 31 + 76 − 14 = 93. Khi gộp cả cảnh báo bố cục và mốc, bộ lọc trả 94 khung. Không dùng tốc độ đọc phụ đề để dừng xuất hay tự thêm câu vào prompt.

## Kiểm tra và giới hạn

- `.venv\Scripts\python.exe -m dub --help` và `-m dub check` thành công. `-m pytest -q --tb=short` đạt **660/660** trong 164,56 giây.
- Studio trên Chrome ở 1440 × 920 và 390 × 844. Đã thử chưa dịch, đã dịch chưa QC, chờ biên tập, đã xuất có và không cảnh báo, bản cũ, lọc theo tiếng và trở về câu 57. Nháp còn khi đổi tab hoặc hủy đổi video. Hai cửa sổ sửa cùng câu hiển thị xung đột và giữ hai phiên bản. Nhật ký khi đóng kết nối có `WinError 10054`, không thấy lỗi lưu dữ liệu.
- HT là hội thoại tổng hợp và NH có nhạc mở đầu trước lời. Cần mẫu hội thoại tự nhiên và nhạc phủ lời liên tục nếu muốn kiểm chứng rộng hơn. Đánh giá nghe và hình giới hạn ở các đoạn chọn. Mốc 20 là gợi ý biên tập thử nghiệm.

[Kế hoạch](ke-hoach-chat-luong-dot-3-4.md) · [Quyết định kỹ thuật](../DECISIONS.md) · [Sổ tay](../so-tay.md)
