# Sổ tay VietDub

[Cài đặt và dùng Web](README.md) · [Cấu hình](config.yaml) · [Nâng cao](config.advanced.yaml) · [Mẫu dịch](prompts/manual_translate.txt)

## VietDub xử lý video thế nào?

| Khâu | Công việc | Tệp trong `work/<id>/` |
|---|---|---|
| Lấy lời gốc | Demucs tách giọng và nền. VietDub ưu tiên phụ đề tiếng Anh do người làm, nếu thiếu thì dùng Whisper. | `asr.json`, `sentences.json` |
| Lập kế hoạch | Silero tìm khoảng nghỉ, FFmpeg dò cảnh. Python tính thời gian nói cho từng câu và nhóm câu. | `timing_plan.json` |
| Dịch và đọc | Python kiểm tra nội dung, dự báo độ dài. VieNeu v3 Turbo đọc từng câu, Whisper nghe lại. | `translated.json`, `tts/` |
| Căn giờ và xuất | Cân thời gian giữa các câu, khôi phục nhịp nghỉ, kiểm tra chất lượng (QC) rồi trộn tiếng và phụ đề. | `timeline.json`, `qc_report.json`, `out/dubbed.mp4` |

## Biên tập trong Studio

Trong **Phòng thu**, thanh tiến độ đi từ **1 Nhập video → 2 Nhận diện → 3 Dịch lời → 4 Tạo giọng → 5 Biên tập → 6 Xuất MP4**. Bước được tô đậm dựa trên kết quả đã lưu. Xem nhật ký để theo dõi tác vụ đang chạy.

- Bấm **5 Biên tập** để bỏ tìm kiếm cũ và mở các câu **Cần nghe lại**. Nếu không còn cảnh báo âm thanh, bạn sẽ thấy **Tất cả**. Lối tắt này vẫn dùng được sau khi xuất MP4.
- Mở tab **Biên tập** để tiếp tục với bộ lọc và nội dung đang sửa. Tìm bằng từ khóa hoặc nhập `#91` để lấy đúng câu 91. Chọn **Tất cả** nếu câu đó nằm ngoài bộ lọc đang dùng.
- Số cạnh **Biên tập** đếm câu cần nghe lại theo QC âm thanh. **Đối chiếu dịch** liệt kê riêng những câu nên rà nghĩa. **Lọc thêm → Mượn nhịp** giúp tìm câu được điều chỉnh thời gian.
- Sau khi nhập bản dịch, có thể sửa ngay lời Việt và ngữ điệu. Bấm **Nghe** khi đã có âm thanh. Chọn **Lưu sửa đổi** hoặc nhấn Ctrl+S trong tab này để lưu. **Dựng lại video** lưu rồi đọc lại, căn giờ và xuất MP4.
- Khi đã có QC, dùng **Sửa bằng AI** nếu muốn nhờ ChatGPT hoặc Claude. Nhập thêm ID vào **Sai nội dung**, **Thiếu tự nhiên** hoặc **Sai phát âm** nếu cần. Bấm **Tạo và sao chép prompt**, gửi prompt rồi dán JSON và chọn **Áp dụng và kiểm tra lại**. Số câu cần viết lại có thể ít hơn số cảnh báo. Mở bảng không tạo yêu cầu mới. Khi đang chờ phản hồi, tránh tạo lại prompt vì mã yêu cầu có thể thay đổi.

### Mượn thời gian và giữ ngữ điệu

Khi bật **Mượn thời gian**, VietDub ưu tiên tăng tốc câu quá dài. Nếu câu đó đã chạm trần QC, VietDub thử tăng nhẹ tốc độ câu liền kề trong cùng cụm để giữ khoảng nghỉ và mốc bắt đầu. Nếu vẫn không thể xếp vừa, hãy xem cảnh báo QC và nghe lại cả cụm.

Khi bật **Giữ ngữ điệu gốc**, hai câu nối ý có thể được làm mượt cao độ và âm lượng. VietDub dừng nối giọng khi đổi người nói, chuyển ý hoặc gặp mốc chuyển cảnh đã ghim. Nếu chỉ sửa lời hay nhãn ngữ điệu, VietDub dùng lại số đo từ âm thanh gốc khi tệp âm thanh và mốc câu vẫn giữ nguyên.

## Ba lượt với ChatGPT hoặc Claude

**Chỉ lượt ② bắt buộc.** Chạy PowerShell tại thư mục dự án. Thay ví dụ bằng đường dẫn video hoặc liên kết YouTube. Với tệp trên máy, dùng tên riêng để tránh trùng dự án.

```powershell
$py = ".venv\Scripts\python.exe"
$src = "D:\Video\bai-hoc.mp4"
```

`--clip` sao chép prompt để bạn gửi đi. Lưu JSON trả về trong `work/<id>/manual/` theo tên dưới đây. Giữ nguyên ID câu và mã `request_id` hoặc `source_id`.

**① Rà lời gốc.** Đối chiếu thuật ngữ với cả bài, kể cả những từ đúng chính tả nhưng lệch nghĩa. Khi thấy `uncertain` hoặc `asr_warnings`, nghe lại câu và đoạn liền kề. `duration_ms` là thời lượng của cả câu. Với đoạn nghi chỉ có nhạc, dùng `flag` để kiểm tra trước, chỉ chọn bỏ sau khi đã nghe xác nhận. Mặc định `--apply` chỉ duyệt sửa chữ có căn cứ và độ tin cậy cao. Thêm `--ids 2 5` để duyệt riêng hai câu, kể cả đề xuất gộp, tách hoặc bỏ. Python giữ mốc giờ.

```powershell
& $py -m dub review-source $src --clip
# Lưu JSON vào source_reply.txt
& $py -m dub review-source $src --preview
& $py -m dub review-source $src --apply --clip
```

**② Dịch và tạo giọng.** Giữ ngôi kể, đúng nghĩa, số liệu và mức độ chắc chắn. Với mã chữ và số, giữ nguyên số 0 ở đầu trên phụ đề. Kiểm tra mọi chỗ dùng cùng chữ cái trước khi đặt IPA riêng. VietDub tự tính số âm tiết từ bản dịch và IPA. Dùng dấu câu để ngắt nhịp, `delivery` cho ngữ điệu và `phonemes` cho phát âm.

```powershell
# Bỏ qua dòng export nếu đã duyệt ①
& $py -m dub export-translate $src --clip
# Lưu JSON dịch vào reply.txt
& $py -m dub import-translate $src --run
```

**③ Sửa sau khi nghe.** Lượt này tương ứng với **Biên tập → Sửa bằng AI** ở bước 5. Khi có câu cần viết lại, chế độ kiểm tra trước khi xuất sẽ dừng trước lúc trộn. Prompt trong `manual/qc_fix_prompt.txt` ghi thời lượng WAV, mục tiêu và câu liền kề. Có thể thêm `--content 4 --natural 8 --pronunciation 12` vào lệnh tạo prompt để báo sai nghĩa, lời thiếu tự nhiên hoặc sai phát âm.

```powershell
& $py -m dub qc-report $src --all
& $py -m dub fix-qc $src --clip
# Lưu JSON vào qc_fix_reply.txt
& $py -m dub fix-qc $src --apply --run
```

## Phụ đề

Khâu trộn tạo ba tệp trong `work/<id>/out/`. Phụ đề Việt đi theo lời đọc thực tế. Phụ đề song ngữ dùng chung mốc cho hai ngôn ngữ. Phụ đề Anh riêng dùng mốc gốc.

| Tệp | Mặc định |
|---|---|
| `vi.srt` và `en.srt` | Tối đa hai dòng mỗi khung. |
| `song_ngu.srt` | Một dòng Việt và một dòng Anh nếu có lời gốc. |

VietDub ưu tiên ngắt ở dấu câu và trước từ nối. Khi có đủ chỗ, các cụm như “phần mềm”, “thị trường”, “Hà Nội” và “1,5 GB” được giữ liền cả khi xuống dòng lẫn khi chuyển khung. Quy tắc này có thể bỏ sót cụm từ lạ. Luôn kiểm tra tên riêng và những đoạn nói nhanh.

Trong [cấu hình nâng cao](config.advanced.yaml), mục `mix` có `subtitle_max_chars` (42 ký tự), `subtitle_max_lines` (2 dòng cho từng ngôn ngữ khi xuất riêng) và `subtitle_min_duration` (1,2 giây cho mỗi phần khi chia câu). Nếu thời lượng không đủ hoặc có từ quá dài, dòng có thể vượt 42 ký tự để giữ đủ chữ. Câu vốn ngắn hơn 1,2 giây giữ mốc gốc. Chỉ khung cuối giữ thêm khoảng lặng sau lời đọc.

Muốn cập nhật phụ đề của video cũ, kiểm tra thiết lập âm thanh rồi chọn **Phòng thu → Lưu & xuất lại MP4** hoặc chạy `& $py -m dub $src --redo mix`. Sao lưu trước nếu đã sửa trực tiếp tệp SRT trong `out/`. Cách ngắt mới chỉ ảnh hưởng lần xuất tiếp theo. Có thể dùng lại WAV và timeline còn hợp lệ.

## Sửa nhanh

| Tình huống | Cách xử lý |
|---|---|
| Thiếu câu | Dùng `missing.txt` rồi dán nối JSON vào `reply.txt`. Nếu vừa sửa nguồn đã dịch, thay phản hồi cũ bằng phản hồi cho các ID được yêu cầu. |
| Sai mã hoặc xung đột | Giữ bản sửa tay, tạo lại prompt và đối chiếu ID. |
| Phát âm sai | Giữ tên gốc trong `vi`. Chỉnh IPA ở `phonemes.json` hoặc [từ điển chung](dub/assets/phonemes_en.csv). Nghe thử bằng `& $py -m dub audit-terms $src --preview`. |
| Quá nhanh hoặc dư lặng | Số câu ngắn và dài lúc nhập dịch chỉ là dự báo. Xem nhãn QC sau khi đọc và căn giờ, mở **Chi tiết kỹ thuật** nếu cần xem tỷ lệ R trước khi căn. Nghe cả câu bên cạnh trước khi sửa. QC mặc định cho phép tốc độ 0,90–1,15× và dư lặng 500–900 ms tùy độ dài câu. |
| Xuất bị gián đoạn | Xem `run.log`, đóng trình phát rồi chạy lại. Nếu MP4 bị khóa, kiểm tra `out/dubbed_new.mp4`. |

**QC đạt vẫn cần nghe thử.** CER đo sai khác ký tự khi Whisper nghe lại. Dùng **Đối chiếu dịch** để rà số liệu, phủ định và thuật ngữ.

## Chạy lại an toàn

- **Lưu** và **Lưu & xuất lại MP4** ghi vào `project.json` của video hiện tại, kể cả **Mượn thời gian** và **Giữ ngữ điệu gốc**. **Đặt làm mặc định** chỉ cập nhật thiết lập chung trong `config.yaml`. Tệp này có thể ghi đè từng giá trị trong `config.advanced.yaml`. Cấu hình cũ gói trong một tệp vẫn dùng được.
- Nếu hai video trên máy có cùng tên sau khi chuẩn hóa, Studio sẽ báo trùng dự án. Mở lại dự án cũ hoặc đổi tên video mới rồi nhập lại. Khi không mở được hộp chọn tệp, có thể dán đường dẫn trực tiếp.
- **Gợi ý giọng** dựa trên cao độ ước tính. Mở **Chi tiết kỹ thuật** để xem cao độ và số câu mượn nhịp. Để nghe các câu này, vào **Biên tập → Lọc thêm → Mượn nhịp**.
- `long_tieng` giữ nhạc nền đã tách. `thuyet_minh` bỏ qua Demucs, giữ tiếng gốc ở 12% theo mặc định. Các cờ `--voice`, `--mode` và `--style` lưu vào `project.json`, ưu tiên hơn `config.yaml`.
- Chạy `& $py -m dub $src` để xuất với lời hiện tại. Thêm `--review-qc` để dừng khi cần biên tập hoặc `--redo mix` để trộn lại. VietDub dùng lại WAV còn hợp lệ.
- Khi so sánh các lần dựng, dùng cùng tệp nguồn ở chế độ chỉ đọc và chọn `work_dir` riêng cho từng bản thử. Báo cáo HTML có thể dùng đường dẫn đến MP4 đã xuất để tránh nhân đôi video. Giữ nguyên các tệp mà báo cáo cũ đang tham chiếu. Nếu các bản thử dùng liên kết cứng, hãy tạo bản sao riêng rồi thay thế tệp cần sửa trước khi chỉnh bằng phần mềm khác. Ghi trực tiếp sẽ thay đổi cả hai bản.
- Sao lưu `sentences.json`, `translated.json` và `phonemes.json` trước khi chia lại câu hoặc xóa dự án.

**Khi sửa mã**, xem [thứ tự chạy](dub/cli.py) và [xử lý Web](dub/web.py), kiểm thử rồi nghe lại một video ngắn. Các đề xuất còn lại gồm chia prompt dài, nghe ngay câu vừa sửa và gán giọng theo người nói.
