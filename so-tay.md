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

Khi tác vụ vừa xong thuộc video khác, **Mở kết quả** trong thanh nhật ký đưa bạn đến đúng dự án. Studio giữ nguyên trang đang biên tập và hỏi trước khi bỏ bản nháp để chuyển dự án. Nếu gặp **Đã dừng** hoặc **Có lỗi**, xem khâu cuối trong nhật ký và bấm **Mở dự án**. **Chờ biên tập** nghĩa là quy trình đã dừng trước khi trộn. Chỉ trạng thái **Đã xuất MP4** xác nhận tác vụ dựng đã có tệp video.

- Bấm **5 Biên tập** để bỏ tìm kiếm cũ và mở các câu **Cần nghe lại**. Nếu không còn cảnh báo âm thanh, bạn sẽ thấy **Tất cả**. Lối tắt này vẫn dùng được sau khi xuất MP4.
- Mở tab **Biên tập** để tiếp tục với bộ lọc và nội dung đang sửa. Tìm bằng từ khóa hoặc nhập `#91` để lấy đúng câu 91. Chọn **Tất cả** nếu câu đó nằm ngoài bộ lọc đang dùng.
- Số cạnh **Biên tập** đếm câu cần nghe lại theo QC âm thanh. **Đối chiếu dịch** liệt kê riêng những câu nên rà nghĩa. **Lọc thêm → Mượn nhịp** giúp tìm câu được điều chỉnh thời gian.
- **Lọc thêm → Rà lời gốc** liệt kê các câu cần nghe lại nguồn hoặc kiểm tra mốc. **Trong prompt ③** cho biết câu nào được đề nghị viết lại, kể cả những ID bạn thêm khi tạo prompt. Một câu có thể thuộc nhiều nhóm. Chỉ xem bộ lọc sẽ giữ nguyên mã yêu cầu. Báo cáo cũ thiếu số đo có thể chưa phân nhóm được.
- Với câu dư lặng, xem số mili giây đo được sau khi trừ nhịp nghỉ dự kiến, phần được trừ thêm theo VAD, phần còn lại và giới hạn của câu. Dấu gạch ngang chỉ số đo còn thiếu. Cảnh báo nghĩa gồm chiều tăng giảm, mức tối thiểu hoặc tối đa và thứ tự hai đầu khoảng. Hãy đối chiếu từng câu với nguồn. Những cảnh báo này không làm quy trình dừng trước khi trộn.
- Sau khi nhập bản dịch, có thể sửa ngay lời Việt và ngữ điệu. Bấm **Nghe** khi đã có âm thanh. Chọn **Lưu sửa đổi** hoặc nhấn Ctrl+S trong tab này để lưu. **Dựng lại video** lưu rồi đọc lại, căn giờ và xuất MP4.
- Đổi tab giữ bản nháp, tìm kiếm và bộ lọc. Khi hai cửa sổ cùng sửa, Studio đối chiếu riêng lời Việt, ngữ điệu và từng khóa IPA. Nếu hai giá trị khác nhau cho cùng một mục, chọn **Giữ bản nháp** hoặc **Dùng bản đã lưu**, sau đó bấm lưu lần nữa. Nếu câu bị đổi nguồn hoặc đổi mốc, hãy sao chép bản nháp trước khi tải lại. Bản nháp chưa lưu không tồn tại sau khi đóng trang.
- Khi đã có QC, dùng **Sửa bằng AI** nếu muốn nhờ ChatGPT hoặc Claude. Nhập thêm ID vào **Sai nội dung**, **Thiếu tự nhiên** hoặc **Sai phát âm** nếu cần. Bấm **Tạo và sao chép prompt**, gửi prompt rồi dán JSON và chọn **Áp dụng và kiểm tra lại**. Số câu cần viết lại có thể ít hơn số cảnh báo. Mở bảng không tạo yêu cầu mới. Khi đang chờ phản hồi, tránh tạo lại prompt vì mã yêu cầu có thể thay đổi.

### Mượn thời gian và giữ ngữ điệu

Khi bật **Mượn thời gian**, VietDub ưu tiên tăng tốc câu quá dài. Nếu câu đó đã chạm trần QC, VietDub thử tăng nhẹ tốc độ câu liền kề trong cùng cụm để giữ khoảng nghỉ và mốc bắt đầu. Nếu vẫn không thể xếp vừa, hãy xem cảnh báo QC và nghe lại cả cụm.

Khi bật **Giữ ngữ điệu gốc**, hai câu nối ý có thể được làm mượt cao độ và âm lượng. VietDub dừng nối giọng khi đổi người nói, chuyển ý hoặc gặp mốc chuyển cảnh đã ghim. Nếu chỉ sửa lời hay nhãn ngữ điệu, VietDub dùng lại số đo từ âm thanh gốc khi tệp âm thanh và mốc câu vẫn giữ nguyên.

## Ba lượt với ChatGPT hoặc Claude

**Chỉ lượt ② bắt buộc.** Chạy PowerShell tại thư mục dự án. Thay ví dụ bằng đường dẫn video hoặc liên kết YouTube. Với tệp trên máy, dùng tên riêng để tránh trùng dự án.

Nếu mã YouTube bắt đầu bằng `_` hoặc `-`, hãy nhập liên kết đầy đủ. Khi chạy tiếp, dùng liên kết đó hoặc tên thư mục có thêm `yt_`, chẳng hạn `yt_-abcdefghij`. Thư mục nội bộ có tên bắt đầu bằng `_` vẫn được giữ riêng.

Khi chia câu, VietDub đánh dấu từ có ít nhất ba ký tự mà Whisper nhận diện với độ tin cậy dưới 45%, kể cả từ viết thường. Trong ngữ cảnh phù hợp, VietDub có thể sửa “sunlight star” thành “Sun-like star” khi nói về thiên văn, hoặc “long fronts” thành “long trunks” khi nói về voi và Whisper không chắc về từ “fronts”. Xem **Dịch & IPA → Rà lời gốc → Nghe và sửa trực tiếp** để nghe lại. Bản nhận diện thô nằm trong `asr.json`, cặp lời trước và sau khi sửa nằm trong `asr_review.json`. Quét lại ASR chỉ hiện gợi ý, không thay lời đã lưu.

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

## Dịch từng phần

1. Trong **Dịch & IPA**, để **Gửi cả bài** nếu muốn gửi một lần. Với video dài, chọn giới hạn 20, 40 hoặc 80 câu mỗi phần. VietDub ưu tiên ngắt trước mốc chuyển ý, giữ ID gốc và kèm ngữ cảnh câu liền kề. Mỗi phần có thể ngắn hơn giới hạn.
2. Chọn phần rồi **Sao chép prompt**. Dán JSON đúng `source_id` vào ô trả lời. Chọn **••• → Chỉ nhập JSON**. Có thể nhập phần cuối trước. Danh sách phần sẽ được tính lại từ các câu còn thiếu, vì vậy hãy căn cứ vào ID gốc khi đối chiếu.
3. Kiểm tra số câu đã nhận và còn thiếu. Chỉ các phần đã nhập thành công được lưu trong `manual/translation_pending.json`. Bạn có thể mở lại dự án và dán riêng phần kế tiếp. Nếu gửi lại cùng nội dung, mỗi ID vẫn chỉ được tính một lần. Nếu hai phần cho lời, ngữ điệu hoặc IPA khác nhau, phần cũ được giữ. Bỏ mục trùng trong JSON mới hoặc sửa cho khớp rồi nhập lại.
4. Với phần cuối, chọn **Nhập bản dịch và dựng video** nếu muốn chạy tiếp. Khi đủ câu, VietDub gộp lời, ngữ điệu và IPA, lưu phản hồi đầy đủ vào `manual/reply.txt` và kết thúc phiên nhập. Nếu sửa nguồn giữa chừng, hãy lấy prompt mới. Phần đang chờ của phiên bản khác sẽ không được gộp vào lời mới.

Trong **Dịch & IPA**, Ctrl+S ưu tiên lưu bảng IPA đang sửa, tiếp đến là lời gốc, rồi mới nhập JSON dịch. Lệnh tắt không khởi chạy dựng video.

Qua CLI, cờ `--part-size` nhận giới hạn từ 1 đến 500 câu. Mỗi lần xuất tạo một thư mục riêng trong `manual/parts/`. Cờ `--clip` chỉ sao chép phần đầu. Thay nội dung `manual/reply.txt` bằng từng phản hồi rồi chạy lệnh nhập tương ứng.

```powershell
& $py -m dub export-translate $src --part-size 40 --clip
# Chạy sau mỗi phần. Khi còn thiếu, CLI báo các ID cần bổ sung và trả mã 1.
& $py -m dub import-translate $src
# Dùng lệnh này thay lệnh trên cho phần cuối nếu muốn dựng ngay.
& $py -m dub import-translate $src --run
```

## Phụ đề

Khâu trộn tạo ba tệp trong `work/<id>/out/`. Phụ đề Việt đi theo lời đọc thực tế. Phụ đề song ngữ dùng chung mốc cho hai ngôn ngữ. Phụ đề Anh riêng dùng mốc gốc.

| Tệp | Mặc định |
|---|---|
| `vi.srt` và `en.srt` | Tối đa hai dòng mỗi khung. |
| `song_ngu.srt` | Một dòng Việt và một dòng Anh nếu có lời gốc. |

VietDub ưu tiên ngắt ở dấu câu và trước từ nối. Khi có đủ chỗ, các cụm như “phần mềm”, “nhà thiên văn”, “hố đen”, “ngôi sao”, “Hà Nội” và “1,5 GB” được giữ liền cả khi xuống dòng lẫn khi chuyển khung. Nếu còn đủ thời gian nói, VietDub có thể thêm một khung để tránh tách cụm. Quy tắc này có thể bỏ sót cụm từ lạ. Luôn kiểm tra tên riêng và những đoạn nói nhanh.

Trong [cấu hình nâng cao](config.advanced.yaml), mục `mix` có `subtitle_max_chars` (42 ký tự), `subtitle_max_lines` (2 dòng cho từng ngôn ngữ khi xuất riêng) và `subtitle_min_duration` (1,2 giây cho mỗi phần khi chia câu). Nếu thời lượng không đủ hoặc có từ quá dài, dòng có thể vượt 42 ký tự để giữ đủ chữ. Câu vốn ngắn hơn 1,2 giây giữ mốc gốc. Chỉ khung cuối giữ thêm khoảng lặng sau lời đọc.

Với màn hình hẹp, đặt `subtitle_wrap_bilingual_overflow: true` trong mục `mix`. Khi thiếu thời gian để chuyển khung, phần tiếng Việt hoặc tiếng Anh quá dài sẽ xuống thêm dòng. Hai tiếng vẫn hiện cùng lúc. Một từ dài hơn giới hạn vẫn được giữ nguyên. Để luôn có một dòng mỗi tiếng, giữ giá trị mặc định `false`.

Muốn cập nhật phụ đề của video cũ, kiểm tra thiết lập âm thanh rồi chọn **Phòng thu → Lưu & xuất lại MP4** hoặc chạy `& $py -m dub $src --redo mix`. Cách ngắt mới chỉ ảnh hưởng lần xuất tiếp theo. Có thể dùng lại WAV và timeline còn hợp lệ.

VietDub so nội dung từng SRT với lần xuất thành công trước. Nếu bạn đã sửa tệp ngoài Studio và bản mới khác bản đang có, bản sửa được giữ trong `backups/subtitles-<mốc thời gian>/`. Với dự án cũ chưa có thông tin đối chiếu, mọi SRT có nội dung khác bản sắp ghi đều được sao lưu. Bản phụ đề nhúng vào MP4 vẫn lấy từ lời trong dự án.

## Nhận biết bản đang xem

Tên thường dùng là `out/dubbed.mp4` và `out/nhac_nen.m4a`. Nếu một tệp đang bị khóa, VietDub thử tên có đuôi `_new`. Xem mục `files` trong `export.json` để biết chính xác bộ tệp vừa xuất. Tệp có đuôi `_new` còn từ lần trước có thể đã cũ. Sau khi đóng trình phát, dùng **Lưu & xuất lại MP4** nếu cần trở về tên thường dùng.

Khi hiện **Tải bản cũ**, video vẫn xem được để đối chiếu. Phòng thu ghi lý do và khâu cần chạy lại. Với dự án cũ thiếu thông tin, kiểm tra cấu hình trước khi dựng. Chỉ mở dự án sẽ giữ nguyên các tệp đã lưu.

| Thao tác | Kết quả cần kiểm tra |
|---|---|
| Đổi âm lượng, nhúng phụ đề hoặc cách chia SRT | Xuất lại MP4. Có thể nghe thử với giọng và QC còn hợp lệ. |
| Sửa lời, ngữ điệu hoặc IPA | Kiểm tra lại các câu chịu ảnh hưởng. Những WAV còn khớp khóa và thời lượng được dùng lại. |
| Đổi giọng, mượn thời gian, giữ ngữ điệu hoặc chế độ trộn | Xem khâu cần chạy lại trong Phòng thu. Có thể cần tách nền, tạo giọng hoặc căn lại. |
| Đổi phong cách tạo prompt | Giữ bản dịch và âm thanh hiện tại đến khi nhập lời mới. |

## Sửa nhanh

| Tình huống | Cách xử lý |
|---|---|
| Thiếu câu | Dùng `missing.txt` rồi dán riêng JSON bổ sung vào `reply.txt`. Vẫn có thể dán nối các khối có cùng mã nguồn. Nếu vừa sửa nguồn đã dịch, chỉ nhập các ID được yêu cầu. |
| Sai mã hoặc xung đột | Giữ bản sửa tay, tạo lại prompt và đối chiếu ID. |
| Phát âm sai | Giữ tên gốc trong `vi`. Chỉnh IPA ở `phonemes.json` hoặc [từ điển chung](dub/assets/phonemes_en.csv). Nghe thử bằng `& $py -m dub audit-terms $src --preview`. |
| Quá nhanh hoặc dư lặng | Số câu ngắn và dài lúc nhập dịch chỉ là dự báo. Xem nhãn QC sau khi đọc và căn giờ, mở **Chi tiết kỹ thuật** nếu cần xem tỷ lệ R trước khi căn. Nghe cả câu bên cạnh trước khi sửa. QC mặc định cho phép tốc độ 0,90–1,15× và dư lặng 500–900 ms tùy độ dài câu. |
| Nhập bị gián đoạn | Đóng trình phát, chạy lại lệnh nhập bằng nguồn ban đầu. Nếu đã có dự án, có thể dùng mã dự án với `--until download`. Khi còn nhật ký thay tệp, lần ghi kế tiếp sẽ phục hồi bản trước. |
| Thư viện báo **Cần kiểm tra** | Bấm vào dòng dự án để xem lỗi. Nếu tệp JSON hỏng, giữ bản sao của tệp lỗi rồi phục hồi từ bản sao lưu cùng phiên bản. Không thay bằng tệp trống. |
| Xuất bị gián đoạn | Xem `run.log`, đóng trình phát rồi chạy lại. Giữ nguyên `pending_export.json` và thư mục `.export-*` nếu có. Lần ghi tiếp theo sẽ phục hồi bản trước hoặc hoàn tất việc dọn tệp dự phòng của bản đã ghi thành công. |

**QC đạt vẫn cần nghe thử.** CER đo sai khác ký tự khi Whisper nghe lại. Dùng **Đối chiếu dịch** để rà số liệu, phủ định và thuật ngữ.

## Chạy lại an toàn

- **Lưu** và **Lưu & xuất lại MP4** ghi vào `project.json` của video hiện tại, kể cả **Mượn thời gian** và **Giữ ngữ điệu gốc**. **Đặt làm mặc định** chỉ cập nhật thiết lập chung trong `config.yaml`. Tệp này có thể ghi đè từng giá trị trong `config.advanced.yaml`. Cấu hình cũ gói trong một tệp vẫn dùng được.
- Studio chặn tạo dự án mới trùng mã. CLI kiểm tra đường dẫn, kích thước và thời điểm sửa tệp khi bạn đưa lại đường dẫn. Nếu tệp đã thay đổi hoặc dự án cũ thiếu thông tin xác minh, dùng mã thư mục để tiếp tục với bản sao đã nhập. Ví dụ với `work/bai-hoc/`, chạy `& $py -m dub bai-hoc`. Cách này vẫn dùng được khi đã di chuyển tệp gốc. Để nhập nội dung mới, đặt tên khác trước khi nhập. Không dùng lại tên cũ cho video khác.
- Khi nhập, VietDub cần chỗ trống cho cả bộ tệp tạm và bộ đang dùng. VietDub kiểm tra một khung hình, tách âm thanh và kiểm tra thời lượng trước khi thay video, WAV, phụ đề nguồn và thông tin video. Không xóa thư mục `.import-backup` khi đang phục hồi.
- Chạy bình thường sẽ giữ lời gốc đã sửa tay hoặc duyệt ở lượt ① nếu thay cấu hình chia câu. Muốn chia lại có chủ đích, chạy `& $py -m dub $src --redo segment --until segment`, kiểm tra lời gốc rồi dùng `export-translate` để đồng bộ và dịch bổ sung. `--redo-from` từ khâu nhận diện trở về trước cũng yêu cầu chia lại câu.
- Trước khi chia lại hoặc áp dụng gộp, tách, bỏ câu, VietDub lưu các tệp biên tập đang có vào `backups/source-<mốc thời gian>/` trong dự án. Để phục hồi, dừng tác vụ, sao lưu trạng thái hiện tại rồi khôi phục cùng một bộ `sentences.json`, `translated.json`, `phonemes.json`, `shortened.json`, `asr_review.json` và `manual/` nếu có. Chỉ dùng bộ khớp video gốc. Kiểm tra lại lời trước khi dựng. Thư mục kết thúc bằng `.tmp` là bản sao chưa hoàn tất.
- Khi có tác vụ ghi trên cùng dự án, đợi tác vụ kết thúc trước khi chạy `audit-terms` hoặc `qc-report --recompute`. Tính lại QC giữ nguyên tệp yêu cầu ③ đã có. Nếu kết quả thay đổi, hãy tạo lại prompt trước khi áp dụng phản hồi.
- **Gợi ý giọng** dựa trên cao độ ước tính. Mở **Chi tiết kỹ thuật** để xem cao độ và số câu mượn nhịp. Để nghe các câu này, vào **Biên tập → Lọc thêm → Mượn nhịp**.
- `long_tieng` giữ nhạc nền đã tách. `thuyet_minh` bỏ qua Demucs, giữ tiếng gốc ở 12% theo mặc định. Các cờ `--voice`, `--mode` và `--style` lưu vào `project.json`, ưu tiên hơn `config.yaml`.
- Chạy `& $py -m dub $src` để xuất với lời hiện tại. Thêm `--review-qc` để dừng khi cần biên tập hoặc `--redo mix` để trộn lại. VietDub dùng lại WAV còn hợp lệ.
- Khi so sánh các lần dựng, dùng cùng tệp nguồn ở chế độ chỉ đọc và chọn `work_dir` riêng cho từng bản thử. Báo cáo HTML có thể dùng đường dẫn đến MP4 đã xuất để tránh nhân đôi video. Giữ nguyên các tệp mà báo cáo cũ đang tham chiếu. Nếu các bản thử dùng liên kết cứng, hãy tạo bản sao riêng rồi thay thế tệp cần sửa trước khi chỉnh bằng phần mềm khác. Ghi trực tiếp sẽ thay đổi cả hai bản.
- Sao lưu `sentences.json`, `translated.json` và `phonemes.json` trước khi chia lại câu hoặc xóa dự án.

**Khi sửa mã**, xem [thứ tự chạy](dub/cli.py) và [xử lý Web](dub/web.py), kiểm thử rồi nghe lại một video ngắn. Các đề xuất còn lại gồm chia prompt dài, nghe ngay câu vừa sửa và gán giọng theo người nói.
