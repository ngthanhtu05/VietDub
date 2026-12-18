# Bài 12. Tra cứu lệnh

Bài trước: [11. Trộn âm, phụ đề và xuất MP4](11-tron-va-xuat-mp4.md) · [Mục lục](README.md) · Bài sau: [13. Tra cứu cấu hình](13-tra-cuu-cau-hinh.md)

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
| `review-source` | Chuẩn bị, xem và duyệt sửa lời gốc | Khi cần nhận dạng |
| `export-translate` | Tải, nhận dạng, tạo prompt dịch | Có |
| `import-translate` | Nhập bản dịch từ ChatGPT, Claude | Chỉ khi có `--run` |
| `audit-terms` | Kiểm tra phát âm từ tiếng Anh | Chỉ khi có `--preview` |
| `qc-report` | Xem báo cáo QC | Không |
| `fix-qc` | Sửa hàng loạt câu trượt QC | Chỉ khi có `--run` |
| `delete` | Xóa một dự án | Không |
| `measure-rate` | Đo tốc độ đọc | Có |

"Có" nghĩa là chạy nhanh hơn nhiều với card đồ họa. Không có card thì vẫn chạy bằng CPU.

## Tùy chọn dùng chung

Mọi lệnh đều nhận các tùy chọn này:

| Tùy chọn | Ý nghĩa | Tự lưu cho video? |
|---|---|:---:|
| `--voice "Trúc Ly"` | Chọn giọng có sẵn | Có |
| `--mode long_tieng` hoặc `--mode thuyet_minh` | Chế độ trộn | Có |
| `--keep-music` / `--no-keep-music` | Cách viết khác của `long_tieng` / `thuyet_minh` | Có |
| `--style tutorial` | Phong cách dịch | Có |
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

Tên khâu: `download`, `separate`, `asr`, `segment`, `translate`, `tts`, `align`, `mix`.

Mã kết thúc: `0` là thành công, `1` là lỗi, `130` là bạn bấm `Ctrl+C`.

**Khi nguồn là file trên máy**, dùng đường dẫn khi nhập lần đầu. Dùng lại mã thư mục trong `work/` để mở dự án đã có.

## `review-source`

```powershell
.venv\Scripts\python -m dub review-source "<link hoặc id>" --clip
.venv\Scripts\python -m dub review-source "<id>" --preview
.venv\Scripts\python -m dub review-source "<id>" --apply --ids 1 4 --clip
```

Lưu phản hồi vào `manual/source_reply.txt` trước khi xem. Chỉ duyệt các ID đã chọn. Khi bỏ `--ids`, mặc định chỉ duyệt sửa chữ có căn cứ và độ tin cậy cao. Sau khi duyệt, dùng prompt ② vừa tạo.

## `export-translate`

```powershell
.venv\Scripts\python -m dub export-translate "<link>" --clip --style tutorial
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
| `--run` | Tạo giọng và xuất, dừng trước bước trộn khi cần biên tập |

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
| `--content`, `--natural`, `--pronunciation` | ID sai nghĩa, thiếu tự nhiên hoặc sai phát âm do người dùng xác nhận |
| `--run` | Dùng kèm `--apply` để đọc lại và kiểm tra. Nếu còn lỗi cần sửa lời, dừng trước khi trộn |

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

## `measure-rate`

```powershell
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

Viết `.venv\Scripts\python -m` trước mỗi lệnh trong bảng này.

Bài trước: [11. Trộn âm, phụ đề và xuất MP4](11-tron-va-xuat-mp4.md) · [Mục lục](README.md) · Bài sau: [13. Tra cứu cấu hình](13-tra-cuu-cau-hinh.md)
