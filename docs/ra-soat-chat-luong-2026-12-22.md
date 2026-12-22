# Rà soát chất lượng VietDub · 22/12/2026

**Mốc kiểm tra** là `f307391` trên `main`. Ưu tiên bảo vệ lời người dùng đã duyệt trước khi thay đổi mô hình giọng, mức âm lượng hay ngưỡng QC.

Đã đọc mã và kiểm thử, gọi API Studio qua `TestClient` trên thư mục tạm, mô phỏng lỗi ghi, đo âm thanh bằng FFmpeg, đối chiếu ba SRT và nghe trích đoạn MP4 đã lưu. Chỉ đọc dự án thật. Chưa dựng lại với VieNeu hiện tại, chưa thử trực tiếp giao diện trình duyệt hoặc tải lại YouTube. Các thử nghiệm bổ sung chạy độc lập, chưa thêm vào bộ pytest.

## 1. Lỗi cần sửa trước

### 1.1. Lời sửa tay bị ghi đè sau khi dịch bổ sung

**Đã tái hiện qua API Studio.** Dùng dữ liệu mẫu năm câu trong [test_translation_parts.py](../tests/test_translation_parts.py).

1. Nhập đủ năm câu. Câu 8 có lời “Câu 8.”. Sửa và lưu câu 8 thành “Bản biên tập của tôi.”.
2. Sửa riêng lời gốc của câu 12. Nhập đúng câu 12 theo `source_id` mới. Kiểm tra câu 8 vẫn giữ bản sửa.
3. Nhập lại cả bài với `source_id` mới, trong đó câu 8 có lời ban đầu. API trả 200 và câu 8 trở lại “Câu 8.” mà không báo xung đột. Phiên bản trước vẫn có trong lịch sử chỉnh sửa.

**Nguyên nhân.** [translate.py](../dub/translate.py) dòng 1365 thêm lời của các câu giữ lại vào `got`. Dòng 1256–1288 dùng `got` làm mốc nhập trong `manual/imported.json`. Bản sửa tay trở thành mốc để so sánh, dù phản hồi bổ sung không hề chứa câu 8.

**Cách sửa và tiêu chí đạt.** Chỉ thay mốc nhập cho trường thực sự nhận được. Với câu giữ lại đã khớp chắc chắn, chuyển cả mốc cũ sang ID mới. Nếu không biết mốc thì yêu cầu đối chiếu. Thử cả ngữ điệu, câu lặp, đổi ID và một bản dịch mới thực sự xung đột. Gửi lại bản cũ phải giữ lời sửa tay.

### 1.2. Nhập dịch báo lỗi sau khi đã thay lời

**Đã tái hiện bằng lỗi ghi giả lập.** Tạo dự án tạm có năm câu đã dịch. Nhập năm lời mới kèm IPA, cho `write_json` phát sinh `OSError` riêng tại `phonemes.json`. API trả 400, cả năm câu trong `translated.json` đã đổi, IPA mới chưa có và `manual/imported.json` vẫn chứa mốc cũ.

[translate.py](../dub/translate.py) dòng 1378–1402 ghi lần lượt lời, IPA, phản hồi, mốc nhập và phiên đang chờ. Ghi nguyên tử từng tệp vẫn cho phép cả bộ lệch phiên bản. Lượt ③ tại dòng 761–770 có thứ tự ghi tương tự, cần kiểm thử riêng.

**Cách sửa và tiêu chí đạt.** Chuẩn bị và kiểm tra dữ liệu trước khi thay. Sao lưu cả nhóm tệp dưới khóa dự án, phục hồi nếu lỗi và có cách tiếp tục nếu bị ngắt giữa chừng. Tham khảo [edit_history.py](../dub/edit_history.py) và [exports.py](../dub/exports.py). Mô phỏng lỗi tại từng lần ghi, đối chiếu lời, IPA, bản đọc rút gọn, SRT nháp, mốc nhập, phiên chờ và trạng thái cần dựng. Khi API báo thất bại phải còn nguyên bộ cũ hoặc chỉ rõ bước phục hồi.

### 1.3. Phản hồi thiếu mã nguồn vẫn được chấp nhận

**Đã tái hiện.** Tạo prompt mới cho dự án trống. Gửi đến `import-reply` một JSON thiếu hẳn `source_id`, có đủ ID nhưng dùng lời giả lập của video khác. Truyền `source_revision` hiện tại như giao diện. API trả 200 và lưu toàn bộ. Phản hồi ghi rõ một `source_id` sai thì bị từ chối.

[translate.py](../dub/translate.py) dòng 1324–1334 dùng mã nguồn hiện tại khi trường này vắng mặt. [web.py](../dub/web.py) dòng 979–990 kiểm tra phiên bản của trang đang mở, chưa chứng minh phản hồi thuộc prompt đó. [translation_parts.py](../dub/translation_parts.py) có hỗ trợ định dạng cũ.

**Cách sửa và tiêu chí đạt.** Đánh dấu định dạng khi xuất prompt mới. Yêu cầu đúng mã trên mọi khối thuộc phiên có phiên bản. Với JSON cũ, tách luồng nhập tương thích có bước xem trước và xác nhận. Không âm thầm gán mã hiện tại. Thử hai video có cùng tập ID.

## 2. Những điểm ảnh hưởng trực tiếp đến chất lượng

| Vấn đề đã kiểm tra | Bằng chứng | Hướng cải thiện |
| --- | --- | --- |
| Đọc sai tỷ lệ và cách nói thông dụng | [textnorm.py](../dub/textnorm.py) dòng 181–197 chuẩn hóa “tỷ lệ khung hình 16:10” thành “tỷ lệ khung hình mười sáu giờ mười”, “chạy 24/7” thành “chạy hai mươi tư phần bảy”. Đây là chữ đầu vào TTS. | Nhận biết ngữ cảnh tỷ lệ, giờ, dịch vụ liên tục và phân số trước khi thay số. Giữ nguyên chữ trên phụ đề. Kiểm tra đối chứng với “lúc 16:10” và “1/2 kg”. |
| Bỏ sót sai nghĩa | [fidelity.py](../dub/fidelity.py) trả danh sách rỗng với `5 km` → `5 kg`, `100 Mbps` → `100 MB/s`, “The service is enabled” → “Dịch vụ không được bật” và “A 50% drop” → “Tăng 50%”. | Dùng chung danh mục đơn vị với phần đọc số, giữ phân biệt bit và byte, rà phủ định cả hai chiều và danh từ chỉ tăng giảm. Đo cả báo nhầm trên bản dịch đúng. Giữ các gợi ý này riêng với điều kiện dừng QC. |
| Nghe thử mức nền có thể khác bản xuất | [web.py](../dub/web.py) dòng 182 gọi bộ trộn cho một đoạn. [mix.py](../dub/mix.py) đo loudnorm trên toàn giọng khi xuất hai lượt. Trên tín hiệu thử ba đoạn 6 giây có biên độ khác nhau và nền im, chênh RMS nghe thử trừ xuất lần lượt +4,43, −3,57 và +1,43 dB. | Lưu số đo toàn bài theo phiên bản `vi_voice.wav` và cấu hình, dùng chung khi thử. Khi thiếu số đo, ghi rõ mức gần đúng. Kiểm tra lại bằng cùng đoạn đã giải mã, trước khi chỉnh mặc định âm lượng. |
| Không tái lập được giọng theo `seed` khi cấu hình riêng | Với hai câu và bộ tạo WAV giả, đặt `seed=42`. [tts.py](../dub/tts.py) dòng 576 gọi `synth_many` với giá trị mặc định `None` nhưng ghi 42 trong chỉ mục. Đổi sang 43 vẫn dùng khóa cũ và không gọi tạo lại hai WAV. | Đưa seed vào khóa từng câu khi được cấu hình, truyền seed thực tới bộ tạo và lưu giá trị đã dùng. Thử tạo một câu, tạo cả lô và dựng lại một phần. Không suy ra đã nghe sai trên video dùng mặc định. |

### Lưu ý về độ ổn định trên Windows

Lần chạy đầu đạt 505/506. `test_preserve_manual_source_then_backup_before_explicit_redo` gặp `WinError 5` tại [source_review.py](../dub/source_review.py) dòng 30 khi đổi tên thư mục sao lưu từ `.tmp`. Kiểm tra thư mục thử thấy lời gốc đã sửa vẫn còn và thư mục tạm chưa được đổi tên. Chạy riêng [test_project_safety.py](../tests/test_project_safety.py) đạt 30/30. Lần chạy lại toàn bộ bằng `.venv\Scripts\python.exe -m pytest -q` đạt 506/506. Chưa xác định nguyên nhân khóa thư mục. Nên thử giả lập lỗi đổi tên tạm thời và kéo dài, dừng an toàn trước khi chia câu nếu sao lưu chưa hoàn tất.

## 3. Đối chiếu một bản xuất thực tế

**Phạm vi.** Video hướng dẫn Docker có 71 câu. Bộ MP4 và SRT vẫn khớp chữ ký trong `export.json`. Báo cáo đã lưu ghi 69/71 câu đạt QC kỹ thuật (97,2%), không có chồng tiếng, hai câu bị báo dư lặng. `sync.render_state` hiện yêu cầu chạy lại từ TTS. Đây là số liệu của bản xuất trước.

- Câu **7, 9, 10, 13, 19, 51, 56, 66, 67, 68** có khóa TTS khác hiện tại. Cả 10 WAV vượt kiểm tra tệp và đủ thông tin QC. Chín câu vẫn cùng văn bản chuẩn hóa. Câu 66 đổi cách đọc tên miền sang dạng có “dot”. Đây là danh sách cần đối chiếu khi nâng cấp, chưa phải kết luận có mười lỗi phát âm.
- Đã nghe các đoạn quanh câu 7, 28, 58 và 66–68. Ở câu 58 đã so với tiếng Anh. Khoảng nghỉ sau câu 58 nghe rõ trước khi người nói chỉ nơi lấy mã nguồn. Timeline ghi **1,113 giây** so với khoảng cách mốc gốc **0,160 giây**. Sau câu 28 là **1,020 giây** so với **0,382 giây**. QC tính phần dư tương ứng 813 và 638 ms sau điều chỉnh. Nên nghe lại trong ngữ cảnh hình ảnh rồi mới quyết định sửa, tránh thêm chữ chỉ để lấp lặng.
- Bốn cảnh báo rà nghĩa nằm ở câu 4, 9, 35 và 38. Câu 35 chuyển câu hỏi phủ định tiếng Anh thành câu hỏi tu từ “... mà?” trong tiếng Việt, nên cần người biên tập xét ngữ cảnh. Câu 9 dùng “Hãy hình dung” để chuyển ý giả định. Đây là hai ví dụ hữu ích để kiểm tra báo nhầm.
- Trên bốn đoạn 15 giây bắt đầu ở giây 25, 198, 361 và 409, chênh RMS khi dùng bộ lọc nghe thử so với cùng đoạn dùng số đo toàn bài chỉ khoảng −0,55 đến −0,47 dB. Mức lệch lớn hơn ở bảng trên thuộc mẫu nhân tạo. Không có cơ sở để đổi âm lượng chung từ một video.

### Phụ đề

Đã đối chiếu toàn văn sau khi chuẩn hóa khoảng trắng. Cả ba bản đủ chữ, đúng thứ tự, không chồng mốc. Dùng 20 ký tự/giây làm mốc thử để tìm khung cần xem, tính cả khoảng trắng và tách riêng từng ngôn ngữ. Đây là đề xuất để rà, chưa phải ngưỡng đạt của sản phẩm.

| Bản | Số khung | Khung có dòng trên 42 ký tự | Khung dưới 1,2 giây | Khung trên 20 ký tự/giây |
| --- | ---: | ---: | ---: | ---: |
| Việt | 129 | 0 | 1 | 28 |
| Song ngữ | 236 | 3 | 1 | 36 nếu chỉ tính dòng Việt |
| Anh | 129 | 0 | 1 | 23 |

Bản Việt có khung 75 khoảng 21,7 ký tự/giây dù dòng không vượt chiều rộng. Nên hiển thị tốc độ đọc theo từng ngôn ngữ trong [preview.py](../dub/preview.py) trước khi cân nhắc đổi thuật toán chia. Giữ nguyên chữ, mốc nguồn và quy tắc không tạo khung chớp.

## 4. Thứ tự triển khai đề xuất

1. **Bảo vệ bản dịch.** Viết kiểm thử hồi quy cho ba tình huống ở mục 1 trước khi sửa. Ưu tiên giữ bản sửa tay, phục hồi khi lỗi ghi và tương thích với dữ liệu cũ.
2. **Giữ đúng nghĩa khi đọc.** Tạo bộ đối chứng nhỏ gồm câu đúng và sai về tỷ lệ, giờ, đơn vị, phủ định và tên kỹ thuật. Kiểm tra cả chữ hiển thị, đầu vào TTS, phản hồi của bộ rà nghĩa và audio nghe được.
3. **Đo lại chất lượng đầu ra.** Trên bản sao riêng, so sánh cùng giọng và cùng nguồn ở các đoạn nêu trên. Nghe cả câu kề, đối chiếu hình, kiểm tra số WAV phải tạo lại, độ trễ, khoảng nghỉ, mức nền và tốc độ đọc phụ đề. Mở rộng sang hội thoại, bài giảng có số liệu và video có nhạc trước khi đổi mặc định.
