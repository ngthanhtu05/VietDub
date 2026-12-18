# Bài 15. Xử lý sự cố

Bài trước: [14. Tra cứu file dữ liệu](14-tra-cuu-file-du-lieu.md) · [Mục lục](README.md) · Bài sau: [16. Sửa code](16-sua-code.md)

Tìm triệu chứng của bạn trong các bảng dưới đây. Nếu không thấy, làm theo [cách tự tìm nguyên nhân](#cách-tự-tìm-nguyên-nhân) ở cuối bài.

## Ba việc nên thử trước

1. Chạy lại **đúng lệnh cũ**. Lỗi mạng thường tự hết, và các khâu đã xong không phải làm lại.
2. Chạy `.venv\Scripts\python -m dub check`.
3. Mở `work/<id>/run.log`, kéo xuống cuối.

## Cài đặt và môi trường

| Triệu chứng | Nguyên nhân | Cách sửa |
|---|---|---|
| `check` báo không thấy GPU | PyTorch bản CPU đã bị cài | Chạy lệnh cài lại ở dưới bảng |
| `Không tìm thấy ffmpeg` | Thiếu ffmpeg | `.venv\Scripts\python -m pip install imageio-ffmpeg` |
| `start.bat` báo không tìm thấy môi trường ảo | Chưa có `.venv` | Làm [bài 02](02-cai-dat.md) từ bước 1 |
| `UnicodeEncodeError: 'charmap' codec` | Windows dùng bảng mã cũ khi bạn chuyển kết quả sang file hoặc lệnh khác, hay gặp nhất với `--help` | Chạy `$env:PYTHONUTF8 = "1"` rồi chạy lại trong cùng cửa sổ |
| Báo lỗi PyTorch sau khi nâng cấp thư viện | `transformers` đã lên bản 5 | Cài lại bằng `-c constraints.txt` |
| `check` báo Gemini key chưa đặt | `setx` chưa có hiệu lực | Mở cửa sổ PowerShell mới |

Cài lại PyTorch bản CUDA:

```powershell
.venv\Scripts\python -m pip install --force-reinstall --no-deps torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
```

## Tải video

| Triệu chứng | Nguyên nhân | Cách sửa |
|---|---|---|
| yt-dlp báo lỗi với mọi video | YouTube thay đổi, yt-dlp cũ | `.venv\Scripts\python -m pip install -U "yt-dlp[default]"` |
| Yêu cầu đăng nhập, video giới hạn tuổi | Cần tài khoản | Đặt `download.cookies_from_browser: chrome` |
| `'...' is not a valid URL` | Bạn gõ tên thư mục của dự án tạo từ file trên máy | Dùng đường dẫn file gốc |
| Mã video bắt đầu bằng dấu `-` bị báo lỗi tham số | Dòng lệnh hiểu nhầm là tùy chọn | Dùng link đầy đủ. Trên web, các nút chạy từ chối loại mã này, nên hãy dùng dòng lệnh |

## Nhận dạng và gom câu

| Triệu chứng | Cách sửa |
|---|---|
| Có câu mà diễn giả không nói, nhất là ở cuối | `--redo segment --until segment`, rồi chạy tiếp |
| Whisper lặp một câu nhiều lần | `asr.condition_on_previous_text: false` |
| Sai tên riêng | Sửa ở **Kiểm tra lời gốc**, hoặc thêm vào `glossary.csv` rồi `--redo asr segment` |
| Thiếu lời ở đoạn nói nhỏ | Đặt `asr.vad_filter: false` để Whisper nghe cả những đoạn nó tưởng là im lặng. Đổi lại, nguy cơ bịa lời tăng |
| `Không còn lời thoại hợp lệ` | Video không có tiếng Anh, hoặc bộ lọc quá tay. Xem `asr_review.json` |

## Dịch

| Thông báo | Nghĩa | Cách sửa |
|---|---|---|
| `Chưa có bản dịch thủ công` | Đúng trình tự, tới lúc bạn dịch | Làm theo [bài 03](03-video-dau-tien.md) |
| `Thiếu n/m câu trong reply` | LLM bỏ sót | Dán `missing.txt`, nối câu trả lời vào cuối `reply.txt` |
| `Không đọc được câu dịch JSON nào` | `reply.txt` trống hoặc không có JSON | Chép lại toàn bộ khối JSON |
| `Lời gốc đã thay đổi` | `reply.txt` đang chứa câu trả lời cũ | Tạo lại prompt, **thay** nội dung `reply.txt` |
| `Bản dịch đã lệch câu gốc` | `translated.json` không khớp `sentences.json` | Chạy `export-translate` để hệ thống đồng bộ và hỏi phần thiếu |
| `Model '...' không tồn tại` | Google đổi tên model | Sửa `translate.gemini.model` |
| `Gemini lỗi 429` | Vượt hạn mức | Hệ thống tự chờ. Nếu lặp lại, giảm `requests_per_minute` |
| `Không gọi được Ollama` | Ollama chưa chạy hoặc chưa tải model | Chạy `ollama serve` và `ollama pull qwen2.5:7b` |

## Đọc tiếng Việt

| Triệu chứng | Cách sửa |
|---|---|
| Từ tiếng Anh đọc sai | Thêm IPA. [Bài 08, mục 4](08-doc-tieng-viet.md#4-từ-điển-ipa-sửa-từ-đọc-sai) |
| Sửa `pronunciation.csv` hay `doc_la` mà không thấy khác | Mặc định chúng không được dùng. Dùng IPA |
| Một câu đọc vấp hoặc lặp từ | Xóa WAV của câu đó rồi chạy lại. [Bài 08, mục 8](08-doc-tieng-viet.md#8-bắt-đọc-lại-một-câu) |
| Nhiều câu vấp | Giảm `tts.vieneu.temperature` xuống 0,65 |
| `hết VRAM` | Hệ thống tự chia nhỏ. Đóng game, trình duyệt nhiều tab. Giảm `batch_size` xuống 4 |
| `không thấy giọng mẫu` | Bật `use_ref_audio` mà chưa chạy `prepare-voice` |
| Đổi giọng trong `config.yaml` mà video vẫn giọng cũ | Video có `project.json` riêng. Đổi trên web hoặc dùng `--voice` |

## Căn giờ và trộn

| Triệu chứng | Cách sửa |
|---|---|
| Nhiều khoảng im lặng | Bản dịch ngắn. Dùng `fix-qc`. [Bài 10, mục 5](10-kiem-soat-chat-luong.md#5-vòng-sửa-câu-trượt-qc) |
| Giọng tua nhanh | Bản dịch dài. Dịch gọn lại |
| Giọng lê thê | Tăng `align.min_atempo` lên 0,95 |
| Nhạc nền lấn giọng | Giảm `mix.background_volume`, hoặc tăng `duck_ratio` |
| Nghe lạo xạo lúc ngắt câu | Giảm `mix.weak_background_volume` |
| Vẫn nghe giọng gốc ở chế độ lồng tiếng | Demucs tách chưa sạch. Thử `separate.shifts: 1`, hoặc giảm nhạc nền |
| Có `dubbed_new.mp4` | Bản cũ đang mở trong trình phát. Đóng lại rồi đổi tên hoặc xuất lại |
| `Lời đọc đã thay đổi sau khi căn thời gian` | Dữ liệu không đồng bộ. Chạy lại không kèm `--redo`, hoặc `--redo tts align mix` |
| `Chế độ lồng tiếng cần stems/no_vocals.wav` | `--redo separate` |

## Giao diện web

| Triệu chứng | Cách sửa |
|---|---|
| Trang không mở được | Xem cửa sổ dòng lệnh còn chạy không. Cổng bận thì thêm `--port 8766` |
| `Đang có tác vụ chạy nền` | Đợi xong, hoặc bấm **Dừng tác vụ** |
| `đang được một tiến trình khác xử lý` | Có cửa sổ dòng lệnh khác đang chạy video này |
| Sửa code mà web không đổi | Khởi động lại máy chủ |
| Không xóa được dự án | Đóng trình phát đang mở file trong thư mục đó |
| Báo cáo QC biến mất, hiện "Cần đọc lại" | Bạn đã sửa câu. Xuất lại để có báo cáo mới |

## Cách tự tìm nguyên nhân

1. **Khâu nào lỗi?** Nhật ký ghi `Khâu <tên> lỗi: <lý do>`.
2. **Đầu vào của khâu đó có ổn không?** Tra bảng ở [bài 05, mục 3](05-co-che-pipeline.md#3-đầu-vào-và-đầu-ra-của-từng-khâu) rồi mở các file đó ra xem. Phần lớn lỗi ở khâu sau là do dữ liệu sai từ khâu trước.
3. **Chạy riêng khâu đó** với nhật ký chi tiết:
   ```powershell
   .venv\Scripts\python -m dub "<id>" --redo align --until align -v
   ```
4. **Thử với video khác.** Video khác chạy được nghĩa là lỗi ở dữ liệu. Video nào cũng lỗi nghĩa là lỗi ở môi trường hoặc code.
5. **Đọc dấu vết lỗi** trong `run.log`. Dòng cuối cùng là loại lỗi. Dòng `File "...\dub\..."` gần cuối nhất là chỗ xảy ra lỗi trong code dự án.

Khi nhờ người khác giúp, hãy gửi: lệnh đã chạy, khoảng 50 dòng cuối của `run.log`, và kết quả của `check`. Xem lại trước khi gửi, vì `run.log` có chứa đường dẫn trên máy và một số câu thoại.

Bài trước: [14. Tra cứu file dữ liệu](14-tra-cuu-file-du-lieu.md) · [Mục lục](README.md) · Bài sau: [16. Sửa code](16-sua-code.md)
