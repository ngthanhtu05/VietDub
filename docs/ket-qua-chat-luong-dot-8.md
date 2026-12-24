# VietDub · Bảo toàn dữ liệu và hoàn thiện Studio

**23/12/2026 · Đợt 8 · Nhánh `main`, mốc trước thay đổi `8c9c3e9`**

Đợt này tập trung vào tám lỗi đã tái hiện sau đợt 7.2, nháp thiết lập theo video và thông tin người biên tập cần trước khi dựng. Các kiểm thử có ghi dữ liệu đều chạy trên dự án riêng.

## Tám lỗi đã xử lý

| Tình huống | Kết quả kiểm tra |
| --- | --- |
| Lỗi ở lần lưu lời gốc thứ hai | Lời, dấu sửa, bản trước và trạng thái duyệt trở về cùng phiên. `protected_source` vẫn đúng. Mô phỏng ngắt khi đồng bộ lời giữ lại cũng phục hồi được bản dịch. |
| Ghi prompt lỗi sau sửa, hủy hoặc khôi phục phần dịch | Phiên, mã phiên bản, danh sách còn thiếu và prompt cũ còn khớp. Gửi lại cùng yêu cầu sau khi mở khóa thành công. |
| IPA chứa `null`, boolean, số, danh sách, tên trống hoặc âm rỗng sau làm sạch | Từ chối trước khi lưu, xem tác động hoặc nghe thử. Bảng cũ còn nguyên. Vẫn xóa được bằng `{}`. |
| Hai cửa sổ nhập `Sample` và `SAMPLE` khác cách đọc | Studio yêu cầu chọn một cách đọc, kể cả sau tải lại. Chọn bản đã lưu không tạo nháp giả vì thứ tự các mục đổi. |
| Chỉ bấm Lưu cũng làm đổi âm lượng | Đọc và giữ nguyên ba mức thử 120%, 173%, 47%. Không ghi đè các trường chưa chỉnh. |
| Hai cửa sổ thay đổi thiết lập | Lưu nhịp tự nhiên ở cửa sổ A và mức nền ở B giữ cả hai. Nếu cùng đổi mức nền, Studio hiển thị hai giá trị để chọn. |
| Lưu câu làm mất mức nền đang chỉnh | Nháp sống qua lưu lời, tải lại, đổi video và thay đổi thêm trong lúc lưu. Khôi phục nháp chưa tự ghi thiết lập vào dự án. |
| Đoạn nghe thử không phát được dù API báo thành công | Nguồn 4 giây, bắt đầu tại giây 0 và 3 phát được 4 giây và 1 giây. Mốc 4 hoặc 15 bị từ chối. Giữ MP3 cũ nếu giải mã thất bại. Trình duyệt báo lỗi khi không phát được. |

Xem [lời gốc](../tests/test_manual_reviews.py), [phiên dịch](../tests/test_translation_parts.py), [kiểm tra IPA](../tests/test_editor_tools.py), [cấu hình và nghe thử](../tests/test_web.py) và [Chrome](../tests/test_studio_browser.py).

## Dự báo trước khi dựng

Trên dự án tạm hai câu, [kiểm thử trạng thái xuất](../tests/test_export_state.py) dùng giọng giả lập và FFmpeg. Đổi riêng âm lượng chỉ trộn lại. Đổi cách mượn thời gian cần căn hai câu, không tạo lại WAV. Sửa câu đầu dự báo xử lý một câu và chỉ tạo lại `0001.wav`. Đổi giọng dự báo xử lý cả hai câu.

Trên bản mẫu Docker, số dự kiến là 71/71 câu cần đọc hoặc kiểm tra lại và 71 câu cần căn giờ. Số này bao gồm những câu có thể dùng lại WAV sau kiểm tra. Đã so danh sách, kích thước và thời điểm sửa tệp trước và sau dự báo. Không dựng dự án Docker gốc.

Trong Chrome, đã thử cả **Quay lại**, **Dùng IPA đã lưu** và **Lưu IPA và xem lại**. Kiểm thử giữ yêu cầu chạy tác vụ trong trình duyệt để xác nhận chỉ gửi sau khi chọn, không gửi lại giọng và chế độ từ cửa sổ cũ. Lần lưu IPA thành công cập nhật dự báo trước khi tiếp tục.

## Đối chứng hình và tiếng

- Đã kiểm tra Chrome ở 390 và 1366 px. Ảnh chụp Bộ trộn âm, Biên tập và hộp trước khi dựng nằm trong `build/kiem-tra-dot-8/` ngoài Git.
- Đã tạo hai MP3 từ cùng bộ WAV mẫu KT, điểm đầu 409,200 giây, độ dài 15 giây. Một bản dùng mã trước đợt 8, bản còn lại dùng mã mới. Cả hai dùng số đo âm lượng toàn bài. Hai MP3 trùng từng byte. Đã nghe bảy giây đầu mỗi bản gồm lời giới thiệu trang khóa học và giá tiền. Khi chọn mốc hết giọng, đoạn vừa tạo được giữ nguyên.
- Sau khi kiểm tra timeline của năm mẫu, tạo lại 15 SRT từ 375 câu trong thư mục tạm. Cả 2.205 khung trùng từng byte với bộ [đợt 7.1](ket-qua-chat-luong-dot-7-1.md). Không đổi bộ chia, cách căn WAV, mức âm hoặc điều kiện dừng QC.

Lần này không tạo lại giọng VieNeu trên toàn bộ năm video hoặc đánh giá phát âm mới. Các đề xuất rà nghĩa, tốc độ đọc và nhận diện thao tác trên hình thuộc phạm vi sau đợt 8.

## Kiểm thử

Windows, Python 3.11.9 trong `.venv`, `PYTHONUTF8=1`, `PYTHONPATH` trỏ đến `build/test-browser-deps`. Các lệnh `-m dub --help`, `-m dub check` thành công. Sau khi sửa lỗi đối chiếu thứ tự IPA và kiểm thử giả lập lỗi trình phát, lần chạy cuối `-m pytest -q --tb=short` đạt **902/902** trong 245,32 giây, tăng 30 ca so với đợt 7.2.

[Sổ tay](../so-tay.md#trước-khi-dựng-video) · [Kiến trúc](../PROJECT.md) · [Quyết định D027–D029](../DECISIONS.md)
