# VietDub · Bàn giao phiên làm việc

**24/12/2026 · `main` · Mốc Git đã đối chiếu trước lần bàn giao này là `8c9c3e9` trên `origin/main`.**

## Kết quả

**Đã thử từ tải YouTube tới xuất phim 9 phút 23 giây có dàn nhạc, hợp xướng và lời chồng nhau. Không còn việc được giao.** Dùng [A Coach for Cinderella](https://www.youtube.com/watch?v=LIBZEJe6sv0), [bản lưu Prelinger](https://archive.org/details/Coachfor1936). Mọi mẫu ở `build/youtube-long-2412/` ngoài Git. Bản cuối dùng `final.yaml`, nằm ở `final/LIBZEJe6sv0/out/dubbed.mp4` và `Lo-Lem-VietDub.zip`. Không sửa dự án thật trong `work/`.

- Whisper bỏ sót phần thoại dài ở khoảng 2:58–4:05. [asr.py](dub/asr.py) dùng lượt thử còn lại để kiểm tra khoảng trống giữa các từ trên giọng Demucs. Đã rà 8 đoạn, nhận thêm 132 từ trong 5 đoạn. [segment.py](dub/segment.py) và [source_review.py](dub/source_review.py) dùng chung mốc từ bổ sung. [vad.py](dub/vad.py) sửa lỗi tính khoảng nghỉ 72,5 giây thành 210,576 giây. Xem [D033](DECISIONS.md), [kiến trúc](PROJECT.md), [README](README.md) và [sổ tay](so-tay.md#ba-lượt-với-chatgpt-hoặc-claude).
- Đã nghe, chỉnh tay lời và mốc, dịch 64 câu, nhập hai phần ngược thứ tự, dùng VieNeu Hải Đăng và Whisper trên CUDA. QC từ 56/64 lên 64/64 qua biên tập. Riêng trên mẫu này, đã phục hồi nhạc và hiệu ứng ở 11 đoạn không có lời, giảm nền ở 6 đoạn còn tiếng gốc, làm dịu tiếng bật đầu phim. Bản trước và các mốc ở `initial-mix/`. Chạy lại `--redo separate` sẽ thay nền chỉnh tay.
- Bản bàn giao gồm các thay đổi từ đợt 8, tinh gọn, sửa cảnh báo Ruff, mẫu ngắn D032 và lần thử dài D033. Ba báo cáo đi kèm gồm [đợt 5–7](docs/ra-soat-chat-luong-dot-5-7.md), [sau 7.2](docs/ra-soat-sau-dot-7-2.md) và [đợt 8](docs/ket-qua-chat-luong-dot-8.md). Các video, mô hình và dữ liệu thử vẫn ở ngoài Git.

## Kiểm tra

- Windows, `.venv`, `PYTHONUTF8=1`, `PYTHONPATH` trỏ tới `build/test-browser-deps`. `python -m pytest -q --tb=short` đạt **926/926 trong 267,06 giây**. Chín ca mới trong [test_pipeline_integrity.py](tests/test_pipeline_integrity.py) và [test_segment.py](tests/test_segment.py). `python -m dub --help`, `python -m dub check`, `python -m ruff check --no-cache .` và hai lệnh kiểm tra chênh lệch Git đều đạt.
- Đã thử `review-source`, `export-translate --part-size 40`, `import-translate --run`, `fix-qc --apply --run`. Sau khi chỉnh nền, chỉ trộn lại. Ở lần sửa bốn câu cuối cùng, giữ 60 WAV. Chạy lại bằng mã video bỏ qua cả 8 khâu, giữ 220 tệp dữ liệu. Đã kiểm tra timeline, đủ 16.860 khung hình, tiếng gốc, hai đường phụ đề nhúng, 221 khung của ba SRT, 5 tệp trong ZIP. Chrome phát và tua ở 390 và 1366 px.
- Không chồng lời, 37 mốc ghim lệch đầu 0 ms. Đã nghe các đoạn khó và câu 12 được gợi ý vì đổi cao độ. Câu Anh 46 còn nhanh (20,83 ký tự/giây), một số tiếng gọi dưới 1,2 giây. Lời và nền vẫn cần duyệt khi giọng chồng nhạc. Chưa đánh giá tỷ lệ bỏ sót trên các video khác.
