# Đề xuất sửa lỗi, cải thiện và hướng phát triển VietDub

Ngày rà soát: 18/12/2026, trên commit `656fcb2`. Số dòng trong các liên kết tính theo commit này, sửa code xong có thể lệch.

Phần lõi chắc: 223 test đều đạt, và 7 dự án gần đây có 448/453 câu đạt QC (98,9%). Rủi ro lớn nhất nằm ở 7 lỗi có thể làm mất công sửa tay, kẹt pipeline hoặc xuất nhầm video. Cả 7 lỗi đã được tái hiện trong thư mục nháp, chưa sửa dòng code nào.

## 1. Lỗi nên sửa trước

- [ ] **1.1. Nhập lại bản dịch xóa mất câu đã sửa**
  - Hiện tượng: sửa tay hoặc sửa theo QC, rồi dán nối phần chỉnh độ dài vào cuối `reply.txt` và nhập lại như hướng dẫn. Mọi câu đã sửa quay về bản ChatGPT.
  - Chỗ lỗi: [translate.py:1698](dub/translate.py#L1698), hàm `import_manual_reply()`
  - Cách sửa: lưu bản nhập lần trước, chỉ áp những câu thật sự đổi so với bản đó.

- [ ] **1.2. Dịch bằng Gemini/Ollama cũng ghi đè câu sửa tay**
  - Khi đổi prompt hoặc model, khâu dịch tự động có thể chạy lại và ghi đè các câu đã sửa tay.
  - Chỗ lỗi: [translate.py:799](dub/translate.py#L799), hàm `run_translate()`
  - Cách sửa: đánh dấu câu người dùng đã sửa và giữ lại khi dịch lại.

- [ ] **1.3. Câu cuối sát hết video làm khâu trộn dừng hẳn**
  - Hiện tượng: ví dụ "Thank you." dài 0,6 giây nhưng câu Việt cần 1,1 giây dù đã đọc nhanh 1,45 lần. Khâu trộn báo "Câu … trong timeline vượt thời lượng video", chạy lại vẫn lỗi.
  - Chỗ lỗi: [sync.py:92](dub/sync.py#L92), hàm `validate_timeline()`; câu cuối không có giới hạn độ dài ở [align.py:706](dub/align.py#L706)
  - Cách sửa: cho câu cuối bắt đầu sớm hơn hoặc cắt mượt phần dư, rồi gắn cờ QC.

- [ ] **1.4. Xuất MP4 khi video đang mở thì vẫn thấy bản cũ**
  - Hiện tượng: bản mới nằm ở `dubbed_new.mp4`, còn lần chạy sau lại bỏ qua khâu trộn. Log thật có 4 lần như vậy, và file này còn sót ở `O_zcc6Xl12g` và `TlHvYWVUZyc`.
  - Chỗ lỗi: [mix.py:193](dub/mix.py#L193), hàm `_commit_mp4()`
  - Cách sửa: giao diện web nhả video trước khi chạy, và không coi khâu trộn là xong khi phải ghi sang tên khác.

- [ ] **1.5. Hai file trên máy trùng tên bị coi là một**
  - Hiện tượng: chạy `b\video.mp4` sau `a\video.mp4` sẽ dùng lại video của `a` mà không báo gì.
  - Chỗ lỗi: [cli.py:329](dub/cli.py#L329), hàm `_legacy_download_ok()`; [download.py:26](dub/download.py#L26), hàm `video_id()`
  - Cách sửa: thêm mã băm đường dẫn vào tên dự án.

- [ ] **1.6. Đổi "lồng tiếng" sang "thuyết minh" làm Whisper chạy lại vô ích**
  - Hiện tượng: câu gốc bị chia lại, mất phần lời gốc đã sửa tay. Khi chia lại câu cho 10 dự án hiện có, 4 dự án phải dịch lại từ 1 đến 11 câu.
  - Chỗ lỗi: [cli.py:281](dub/cli.py#L281), hàm `build_stages()`
  - Cách sửa: chọn đầu vào của Whisper giống nhau ở cả hai chế độ.

- [ ] **1.7. Một số dự án không dùng tiếp được**
  - Mã YouTube bắt đầu bằng `_` không hiện trên web và không xóa được. Mã bắt đầu bằng `-` không chạy lại được từ web. Hai nhóm này ước khoảng 3% video.
  - Dự án tạo từ file trên máy không chạy tiếp được bằng mã dự án.
  - Chỗ lỗi: [utils.py:390](dub/utils.py#L390), [web.py:234](dub/web.py#L234), [web.py:890](dub/web.py#L890), [download.py:23](dub/download.py#L23)
  - Cách sửa: chỉ chặn đúng các thư mục nội bộ (`_voices`, `_rate`, `_deleting_*`), và tìm thư mục có sẵn trong `work/` trước khi coi nguồn là link.

## 2. Lỗi nhỏ hơn

| Xong | Lỗi | Vị trí | Cách sửa |
|---|---|---|---|
| [ ] | Ghi JSON báo "Access is denied" nếu file đang được đọc, có thể làm hỏng cả khâu | [utils.py:31](dub/utils.py#L31) | Thử lại vài lần |
| [ ] | Một file JSON hỏng làm cả giao diện web lỗi 500 | [web.py:236](dub/web.py#L236) | Bỏ qua và báo riêng dự án đó |
| [ ] | Web luôn gửi tên giọng nên giọng nhân bản bị tắt | [cli.py:157](dub/cli.py#L157) | Thêm lựa chọn "Giọng của tôi" |
| [ ] | Thanh tiến trình đẩy hết dòng quan trọng khỏi nhật ký web | [web.py:293](dub/web.py#L293) | Gộp các dòng tiến trình |
| [ ] | Nhật ký tự nhảy xuống cuối mỗi 1,8 giây | [web_ui.html:2494](dub/web_ui.html#L2494) | Chỉ cuộn khi đang ở cuối |
| [ ] | Đóng tab không cảnh báo câu chưa lưu | [web_ui.html:1051](dub/web_ui.html#L1051) | Thêm cảnh báo `beforeunload` |
| [ ] | Gemini rớt mạng là dừng ngay và không có giới hạn thời gian chờ | [llm.py:98](dub/llm.py#L98) | Thử lại, đặt thời gian chờ |
| [ ] | Lưu cấu hình cho một video cũng đổi mặc định của video khác | [web_ui.html:2059](dub/web_ui.html#L2059) | Tách nút "Đặt làm mặc định" |
| [ ] | Phụ đề có `<div>`, `List<String>` bị mất chữ | [subtitles.py:23](dub/subtitles.py#L23) | Bỏ thẻ trước, giải mã ký tự sau |
| [ ] | "1/3" đọc thành "một ba", "10K" thành "mười ca" (chưa gặp trong 10 dự án hiện có) | [textnorm.py:217](dub/textnorm.py#L217) | Thêm quy tắc đọc |

## 3. Cải thiện đáng làm

- [ ] **Video dài:** riêng khâu tách nhạc ước cần khoảng 18 GB RAM cho mỗi giờ video, trong khi máy có 15 GB. Nên xử lý theo đoạn và ghi dần ra đĩa. Chỗ cần sửa: [separate.py:58](dub/separate.py#L58).
- [ ] **Sửa vài câu rồi xuất lại:** sửa 11 câu ở video 16 phút mất 2 phút 6 giây.
  - Khoảng 24 giây là xuất lại `nhac_nen.m4a` dù nhạc không đổi, nên lưu lại dùng tiếp. Chỗ cần sửa: [mix.py:242](dub/mix.py#L242).
  - Giữ model sẵn trong bộ nhớ sẽ bớt thời gian nạp lại.
- [ ] **Chất lượng:** 60/68 câu trượt QC là do im lặng dư, và 63/68 câu nằm ở 3 dự án cũ. Chạy `fix-qc` cho `O_zcc6Xl12g`, `TlHvYWVUZyc`, `vlfCjWuv4es` có lợi hơn chỉnh thêm thuật toán. Riêng `vlfCjWuv4es` đang lệch câu gốc nên cần đồng bộ trước.
- [ ] **Bảo trì:** nên có CI, file khóa phiên bản thư viện và LICENSE. `translate.py` (1.799 dòng) và `web_ui.html` (2.529 dòng) nên tách nhỏ.

## 4. Hướng phát triển, theo thứ tự nên làm

1. **Chia prompt dịch thủ công thành nhiều phần** và kèm các câu liền trước để LLM giữ mạch dịch. Video 181 câu đã cần câu trả lời 31 KB, nên video một giờ dễ vượt giới hạn của ChatGPT web.
2. **Sửa một câu, nghe lại ngay** trên web, không phải chạy cả pipeline.
3. **Nhiều người nói, nhiều giọng.** Khâu căn giờ đã đọc sẵn trường `speaker`, còn thiếu bước nhận diện người nói và gán giọng.
4. **Hàng đợi nhiều video** và lấy chương có sẵn từ YouTube.
5. **Extension Chrome** để sau. Khớp khẩu hình thì nên bỏ vì card 4 GB khó kham.

README dặn không đăng lại video đã lồng tiếng, nhưng tab Xuất bản lại chuẩn bị nội dung để đăng YouTube. Nên chốt một hướng, ví dụ chỉ dùng tab này cho video mình có quyền.

## 5. Chưa kiểm chứng

- Chưa chạy lại Whisper, Demucs hay VieNeu trên GPU.
- Con số 18 GB RAM mỗi giờ được ngoại suy từ phép đo 4 phút âm thanh với đầu ra Demucs giả, chưa tính bộ nhớ của chính model.
- Chưa đo được giao diện web chậm thế nào khi có hàng nghìn câu.
