# Bài 12. Tra cứu lệnh

Bài trước: [11. Trộn, phụ đề, xuất bản](11-tron-va-xuat-ban.md) · [Mục lục](README.md) · Bài sau: [13. Tra cứu cấu hình](13-tra-cuu-cau-hinh.md)

Mọi lệnh có dạng:

```powershell
.venv\Scripts\python -m dub <lệnh phụ> <nguồn> [tùy chọn]
```

Không có lệnh phụ thì chạy cả pipeline. `<nguồn>` là link YouTube, mã video 11 ký tự, hoặc đường dẫn file video. Thêm `--help` sau bất kỳ lệnh nào để xem trợ giúp.

## Bảng tóm tắt

| Lệnh | Việc | Cần card đồ họa |
|---|---|:---:|
| *(không có)* | Chạy pipeline | Có |
| `check` | Kiểm tra môi trường | Không |
| `voices` | Liệt kê giọng đọc | Không |
| `web` | Mở giao diện web | Không |
| `export-translate` | Tải, nhận dạng, tạo prompt dịch | Có |
| `import-translate` | Nhập bản dịch từ ChatGPT, Claude | Chỉ khi có `--run` |
| `audit-terms` | Kiểm tra phát âm từ tiếng Anh | Chỉ khi có `--preview` |
| `qc-report` | Xem báo cáo QC | Không |
| `fix-qc` | Sửa hàng loạt câu trượt QC | Chỉ khi có `--run` |
| `publish-pack` | Tạo thông tin đăng YouTube | Không |
| `save-terms` | Lưu thuật ngữ vào glossary chung | Không |
| `delete` | Xóa một dự án | Không |
| `prepare-voice` | Chuẩn bị giọng mẫu của bạn | Có |
| `measure-rate` | Đo tốc độ đọc | Có |

"Có" nghĩa là chạy nhanh hơn nhiều với card đồ họa. Không có card thì vẫn chạy bằng CPU.

## Tùy chọn dùng chung

Mọi lệnh đều nhận các tùy chọn này:

| Tùy chọn | Ý nghĩa | Tự lưu cho video? |
|---|---|:---:|
| `--voice "Trúc Ly"` | Chọn giọng có sẵn, đồng thời tắt giọng mẫu riêng | Có |
| `--mode long_tieng` hoặc `--mode thuyet_minh` | Chế độ trộn | Có |
| `--keep-music` / `--no-keep-music` | Cách viết khác của `long_tieng` / `thuyet_minh` | Có |
| `--style tutorial` | Phong cách dịch | Có |
| `--topic tech,science` | Glossary theo chủ đề | Có |
| `--provider manual` / `gemini` / `ollama` | Cách dịch | Không |
| `--config <file>` | Dùng file cấu hình khác | Không |
| `-v` | In nhật ký chi tiết | Không |

Cột cuối có giá trị khi lệnh xử lý một video cụ thể: chạy pipeline, `export-translate`, `import-translate`.

## Chạy pipeline

```powershell
.venv\Scripts\python -m dub "https://www.youtube.com/watch?v=..."
.venv\Scripts\python -m dub "D:\video\bai-giang.mp4" --mode thuyet_minh
.venv\Scripts\python -m dub "<id>" --redo align mix
```

| Tùy chọn | Ý nghĩa |
|---|---|
| `--redo <khâu...>` | Ép chạy lại các khâu được nêu |
| `--redo-from <khâu>` | Ép chạy lại từ khâu này tới hết |
| `--until <khâu>` | Dừng sau khâu này |

Tên khâu: `download`, `separate`, `asr`, `segment`, `profile`, `translate`, `tts`, `align`, `mix`.

Mã kết thúc: `0` là thành công, `1` là lỗi, `130` là bạn bấm `Ctrl+C`.

**Khi nguồn là file trên máy:** luôn dùng lại **đường dẫn file** cho mọi lệnh sau đó, không dùng tên thư mục trong `work/`. Hệ thống chỉ nhận dạng mã 11 ký tự của YouTube, tên khác sẽ bị coi là link và báo lỗi. Cũng vì vậy, các nút chạy trên web không dùng được cho loại dự án này. Nếu bạn dời file sang chỗ khác, video sẽ được nhập lại từ đầu.

## `export-translate`

```powershell
.venv\Scripts\python -m dub export-translate "<link>" --clip --style tutorial --topic tech
```

Chạy khâu 1 đến 4, rồi ghi `manual/prompt.txt`. `--clip` sao chép prompt vào bộ nhớ tạm.

Nếu đã có bản dịch mà lời gốc thay đổi, lệnh này chỉ xuất câu cần dịch bổ sung, vào `manual/missing.txt`.

## `import-translate`

```powershell
.venv\Scripts\python -m dub import-translate "<id>"
.venv\Scripts\python -m dub import-translate "<id>" --run
.venv\Scripts\python -m dub import-translate "<id>" "D:\tai-ve\tra-loi.txt"
```

| Tham số | Ý nghĩa |
|---|---|
| File thứ hai | Đọc câu trả lời từ file khác thay cho `manual/reply.txt` |
| `--run` | Nhập xong chạy tiếp tới MP4 |

## `audit-terms`

```powershell
.venv\Scripts\python -m dub audit-terms "<id>" --preview
```

Liệt kê từ tiếng Anh trong bản dịch và cách đọc. Kết quả lưu ở `terms_audit.json`. `--preview` tạo thêm `out/terms_preview.wav`.

## `qc-report`

```powershell
.venv\Scripts\python -m dub qc-report "<id>" --all --recompute
```

| Tùy chọn | Ý nghĩa |
|---|---|
| `--all` | In mọi câu bị gắn cờ, thay vì 20 câu đầu |
| `--recompute` | Tính lại báo cáo từ dữ liệu hiện có |

## `fix-qc`

```powershell
.venv\Scripts\python -m dub fix-qc "<id>" --clip
.venv\Scripts\python -m dub fix-qc "<id>" --apply --run
```

| Tùy chọn | Ý nghĩa |
|---|---|
| *(không có)* | Xuất prompt vào `manual/qc_fix_prompt.txt` |
| `--clip` | Sao chép prompt |
| `--apply` | Gộp câu trả lời từ `manual/qc_fix_reply.txt` |
| `--run` | Dùng kèm `--apply`: đọc lại câu đã sửa và xuất MP4 |

## `publish-pack`

```powershell
.venv\Scripts\python -m dub publish-pack "<id>" --chapters 8
.venv\Scripts\python -m dub publish-pack "<id>" --export-prompt --clip
.venv\Scripts\python -m dub publish-pack "<id>" --apply
```

| Tùy chọn | Ý nghĩa |
|---|---|
| `--chapters 6` | Số mốc chapters tối đa |
| `--llm` | Gọi Gemini hoặc Ollama. Không có tác dụng khi provider là `manual` |
| `--export-prompt` | Xuất prompt để dán vào ChatGPT, Claude |
| `--apply` | Nhập câu trả lời từ `manual/publish_reply.txt` |

## `save-terms`

```powershell
.venv\Scripts\python -m dub save-terms "<id>" --topic tech
```

Chép `terms.json` của video vào glossary. Có `--topic` thì ghi vào `glossaries/<chủ đề>.csv`, không thì ghi vào `glossary.csv`. `--to <file>` chọn file khác. `--overwrite` cho phép thay bản dịch đã có.

## `delete`

```powershell
.venv\Scripts\python -m dub delete "<id>"
```

Xóa vĩnh viễn `work/<id>/`, gồm cả video gốc. Lệnh hiện tên video, dung lượng và hỏi lại trước khi xóa. `-y` bỏ qua câu hỏi. Đóng trình phát video trước khi xóa.

Lệnh này nhận cả tên thư mục, nên dùng được cho dự án tạo từ file trên máy.

## `web`

```powershell
.venv\Scripts\python -m dub web --port 8765 --no-open
```

| Tùy chọn | Mặc định | Ý nghĩa |
|---|---|---|
| `--port` | 8765 | Cổng |
| `--host` | 127.0.0.1 | Địa chỉ lắng nghe. Đừng đổi, vì giao diện không có mật khẩu |
| `--no-open` | | Không tự mở trình duyệt |

## `prepare-voice` và `measure-rate`

```powershell
.venv\Scripts\python -m dub prepare-voice "D:\ghi-am.m4a" --start 1.2 --end 9.5
.venv\Scripts\python -m dub measure-rate
```

`measure-rate` đọc 20 câu mẫu bằng giọng hiện tại và in ra số âm tiết mỗi giây. Bạn có thể điền số đó vào `align.syllables_per_second`. Thường không cần, vì hệ thống tự học từ các video trước.

## Công thức hay dùng

| Muốn | Lệnh |
|---|---|
| Đổi giọng cho một video | `dub "<id>" --voice "Trúc Ly"` |
| Chỉ trộn lại sau khi chỉnh nhạc | `dub "<id>"` (tự nhận ra cấu hình `mix` đã đổi) |
| Chia lại câu với bộ lọc mới | `dub "<id>" --redo segment --until segment` |
| Nhận dạng lại từ đầu | `dub "<id>" --redo asr segment --until segment` |
| Sửa hồ sơ trước khi dịch tự động | `dub "<link>" --provider gemini --until profile` |

Viết `.venv\Scripts\python -m` trước mỗi lệnh trong bảng này.

Bài trước: [11. Trộn, phụ đề, xuất bản](11-tron-va-xuat-ban.md) · [Mục lục](README.md) · Bài sau: [13. Tra cứu cấu hình](13-tra-cuu-cau-hinh.md)
