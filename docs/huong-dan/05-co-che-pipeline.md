# Bài 05. Cơ chế pipeline

Bài trước: [04. Giao diện Web](04-giao-dien-web.md) · [Mục lục](README.md) · Bài sau: [06. Tải, tách, nhận dạng, gom câu](06-tai-tach-nhan-dang.md)

Học xong bài này, bạn đoán được khâu nào sẽ chạy lại sau mỗi thay đổi, và biết dùng `--redo` đúng lúc. Code của bài nằm trong [`dub/cli.py`](../../dub/cli.py).

## 1. Ý tưởng chính

Chạy hết pipeline tốn nhiều phút, trong khi bạn thường chỉ sửa một chỗ nhỏ. Vì vậy trước mỗi khâu, hệ thống hỏi: **kết quả cũ còn dùng được không?** Còn thì bỏ qua.

Để trả lời, mỗi khi một khâu chạy xong, hệ thống ghi lại **dấu vân tay** của nó vào `work/<id>/stages.json`. Dấu vân tay gồm hai phần:

```json
"asr": {
  "config": "b537493288620b41",
  "inputs": {
    "<id>\\audio.wav": [25120846, 1797460623515743500],
    "<id>\\stems\\vocals.wav": [25120812, 1797460648909709700]
  }
}
```

- `config`: mã băm của phần cấu hình liên quan tới khâu đó.
- `inputs`: với mỗi file đầu vào, ghi **kích thước** và **thời điểm sửa gần nhất**.

Lần sau, hệ thống tính lại dấu vân tay và so với bản đã ghi. Giống nhau và file đầu ra còn đủ thì bỏ qua.

Hệ quả cần nhớ: hệ thống nhìn vào **thời điểm sửa file**, không đọc nội dung. Mở `translated.json` rồi bấm lưu mà không đổi chữ nào cũng làm khâu `tts` chạy lại. Điều này không đáng lo, vì bên trong mỗi khâu còn có bộ nhớ đệm riêng ([mục 6](#6-bộ-nhớ-đệm-bên-trong-từng-khâu)).

## 2. Quyết định chạy hay bỏ qua

```
Khâu này có được bật không? ──không──► đi tiếp khâu sau
        │ có
        ▼
Có đủ file đầu ra VÀ dấu vân tay khớp?
        │                     │
       có                   không
        │                     │
        ▼                     ▼
Có nằm trong --redo? ──có──► CHẠY
        │ không
        ▼
Khâu translate: câu gốc và bản dịch còn khớp nhau?
Khâu tts: mọi câu đã đọc và đã qua kiểm tra, file WAV còn đủ?
Khâu align: timeline còn khớp bản dịch, file âm thanh còn đủ?
        │                     │
       có                   không
        ▼                     ▼
     BỎ QUA                 CHẠY
```

Ba câu hỏi cuối là lớp kiểm tra phụ. Nhờ nó, bạn xóa `tts/0012.wav` thì hệ thống tự nhận ra và đọc lại câu 12, dù dấu vân tay không đổi.

Hai khâu bị tắt theo điều kiện:

- `separate` chỉ bật ở chế độ `long_tieng`.
- `profile` chỉ bật khi dịch bằng `gemini` hoặc `ollama`.

## 3. Đầu vào và đầu ra của từng khâu

| Khâu | Đọc | Ghi | Phần cấu hình theo dõi |
|---|---|---|---|
| `download` | (link) | `video.mp4`, `audio.wav`, `meta.json` | nguồn, `download.format`, `download.subtitles` |
| `separate` | `audio.wav` | `stems/vocals.wav`, `stems/no_vocals.wav` | `separate` |
| `asr` | `audio.wav`, `stems/vocals.wav` (chỉ ở `long_tieng`), `subs_en.vtt` (nếu có) | `asr.json`, `vad.json` | `asr`, trừ `device` |
| `segment` | `asr.json`, `vad.json` | `sentences.json`, `asr_review.json` | `segment` |
| `profile` | `sentences.json`, glossary, `prompts/profile.md` | `profile.json` | provider, model, temperature, `topic` |
| `translate` (tự động) | `sentences.json`, glossary, `profile.json`, `prompts/translate.md`, `prompts/edit.md` | `translated.json` | provider, model, temperature, kích thước khối, `topic` |
| `translate` (thủ công) | `sentences.json` | `translated.json` | provider |
| `tts` | `translated.json`, các từ điển, `vad.json` | `tts/*.wav`, `tts/index.json` | `tts`, phần nhiệt độ của `prosody` |
| `align` | `translated.json`, `tts/index.json`, `vad.json`, `prompts/shorten.md`, `prompts/expand.md` | `timeline.json`, `qc_report.json`, `tts_fit/` | `align`, `tts`, `prosody` |
| `mix` | `timeline.json`, `video.mp4`, `audio.wav`, `translated.json`, `no_vocals.wav` | `out/dubbed.mp4`, các file `.srt`, `nhac_nen.m4a` | `mix`, `mode`, phần năng lượng của `prosody` |

## 4. Đổi cái gì thì chạy lại cái gì

Đây là bảng bạn sẽ mở ra xem nhiều nhất.

| Bạn đổi | Chạy lại | Ghi chú |
|---|---|---|
| Trường `vi` trong `translated.json` | `tts`, `align`, `mix` | Chỉ đọc lại câu đã sửa |
| `phonemes.json` hoặc `phonemes_en.csv` | `tts`, và `align`, `mix` nếu có câu được đọc lại | Chỉ đọc lại câu chứa từ đó |
| Giọng đọc, `temperature` | `tts`, `align`, `mix` | Đọc lại mọi câu |
| Khóa trong `align` | `align`, `mix` | Không đọc lại. Khi dịch tự động, khâu này có thể gọi LLM và đọc lại vài câu |
| Khóa trong `mix` | `mix` | Nhanh nhất |
| Chế độ trộn (`mode`) | `asr` trở đi | Xem giải thích bên dưới |
| Khóa trong `segment` | `segment` trở đi | Câu nào đổi ranh giới thì phải dịch lại |
| Khóa trong `asr` | `asr` trở đi | Như trên |
| `glossary.csv`, khi dịch tự động | `translate` trở đi | **Dịch lại cả video.** Bản cũ lưu ở `translated.prev.json` |
| `glossary.csv`, khi dịch thủ công | `tts` kiểm tra lại, thường không đọc lại câu nào | Bản dịch không đổi |

**Vì sao đổi chế độ trộn lại chạy lại `asr`?** Ở `long_tieng`, `vocals.wav` được tính là đầu vào của `asr`. Ở `thuyet_minh` thì không. Danh sách đầu vào khác nhau nên dấu vân tay khác nhau. Kết quả nhận dạng thường vẫn y hệt, nên bản dịch không mất, bạn chỉ tốn thêm thời gian.

## 5. Ép chạy lại: `--redo`, `--redo-from`, `--until`

```powershell
.venv\Scripts\python -m dub "<id>" --redo tts align mix
.venv\Scripts\python -m dub "<id>" --redo-from align
.venv\Scripts\python -m dub "<id>" --until segment
```

| Cờ | Ý nghĩa |
|---|---|
| `--redo A B` | Ép chạy lại đúng các khâu được nêu. Các khâu phía sau tự chạy lại nếu đầu vào của chúng thay đổi |
| `--redo-from A` | Ép chạy lại từ khâu A tới hết |
| `--until A` | Dừng sau khâu A |

Bốn điều hay gây hiểu lầm:

1. **`--redo tts` không đọc lại mọi câu.** Nó chỉ bắt khâu `tts` chạy lại, còn bên trong, câu nào không đổi vẫn dùng WAV cũ. Muốn đọc lại một câu cụ thể, xem [bài 08, mục 8](08-doc-tieng-viet.md#8-bắt-đọc-lại-một-câu).
2. **`--redo translate` không có tác dụng ở chế độ thủ công** khi đã có bản dịch. Hệ thống không thể tự dịch thay bạn, nên nó giữ nguyên `translated.json`.
3. **`--redo translate` ở chế độ tự động sẽ dịch lại từ đầu**, bỏ cả bộ nhớ đệm. Những câu bạn sửa tay bị thay. Bản cũ ở `translated.prev.json`.
4. **`--until` trỏ tới khâu đang tắt thì không dừng.** Ví dụ `--until profile` ở chế độ thủ công, hoặc `--until separate` ở chế độ `thuyet_minh`.

## 6. Bộ nhớ đệm bên trong từng khâu

Ngoài dấu vân tay cấp khâu, các khâu tốn thời gian còn nhớ kết quả ở mức nhỏ hơn:

| Nơi lưu | Nhớ gì | Làm mới khi |
|---|---|---|
| `tts/index.json` | Từng câu đã đọc | Đổi chữ, giọng, nhiệt độ, hoặc IPA của từ có trong câu |
| `tts_fit/index.json` | Từng câu đã chỉnh tốc độ, cao độ | Đổi WAV gốc, tốc độ, cao độ, khoảng nghỉ |
| `translate_cache.json` | Từng câu đã dịch tự động | Đổi câu gốc, hồ sơ, glossary, prompt, model |
| `anchors.json` | Các mốc chuyển cảnh trong video | Đổi `video.mp4` hoặc cấu hình dò cảnh |
| `prosody.json` | Phân tích ngữ điệu gốc | Đổi giọng gốc, bản dịch, cấu hình ngữ điệu |

Nhờ vậy, khi chạy bị gián đoạn giữa chừng, bạn chỉ cần chạy lại đúng lệnh cũ. Những câu đã đọc xong không phải đọc lại.

## 7. Khâu "dính" (sticky)

`profile` và `translate` thủ công được đánh dấu *sticky*: đã có đầu ra thì hệ thống **không bao giờ tự ghi đè**, kể cả khi đầu vào thay đổi. Lý do là bạn có thể đã sửa tay những file này.

Với `translate` thủ công, hệ thống vẫn kiểm tra xem câu gốc có đổi không. Nếu đổi, nó giữ các câu dịch còn khớp và yêu cầu bạn dịch phần thiếu.

Với `profile`, bạn phải tự gõ `--redo profile` nếu muốn lập lại hồ sơ.

## 8. Cấu hình lấy từ đâu

Một giá trị có thể được đặt ở ba nơi. Nơi đứng trước thắng:

```
cờ dòng lệnh  >  work/<id>/project.json  >  config.yaml
--voice …        riêng một video             chung
```

Các khóa được phép đặt riêng trong `project.json`: `mode`, `voice`, `original_volume`, `background_volume`, `weak_background_volume`, `style`, `topic`.

**Các cờ `--mode`, `--keep-music`, `--voice`, `--style`, `--topic` được tự lưu** vào `project.json`. Nghĩa là chạy một lần với `--voice "Trúc Ly"` thì những lần sau video đó vẫn dùng Trúc Ly, dù bạn không gõ lại. Riêng `--provider` không được lưu.

Muốn video quay về cấu hình chung, xóa khóa tương ứng trong `project.json`, hoặc xóa cả file.

## 9. Khóa thư mục làm việc

Khi đang xử lý một video, hệ thống khóa `work/<id>/.lock`. Một tiến trình khác chạm vào cùng video sẽ nhận thông báo:

```
Thư mục ...\work\<id> đang được một tiến trình khác xử lý (pid=12345). Hãy đợi chạy xong...
```

Khóa do hệ điều hành giữ. Nếu chương trình bị tắt đột ngột, khóa tự nhả, bạn không cần xóa file `.lock`.

Khóa chỉ bảo vệ **từng video**. Nó không ngăn bạn chạy hai video khác nhau cùng lúc. Với card 4 GB, hãy tự giữ nguyên tắc: mỗi lúc chỉ chạy một pipeline.

## 10. Trạng thái "Cần xuất lại"

Trên web, bạn thấy nhãn này khi MP4 trên đĩa không còn phản ánh nội dung hiện tại. Hệ thống kết luận như vậy khi có một trong các dấu hiệu:

- Có câu bạn đã sửa mà chưa đọc lại. Danh sách nằm trong `pending_render.json`.
- `translated.json`, `readings.json`, `shortened.json`, `phonemes.json` hoặc `tts/index.json` mới hơn `timeline.json`.
- Câu gốc và bản dịch không còn khớp.

Khâu `mix` cũng kiểm tra điều này trước khi trộn. Nếu dữ liệu lệch, nó dừng và báo lỗi thay vì xuất ra một video sai.

## 11. Khi một khâu bị lỗi

```
Khâu tts lỗi: <lý do>
Sửa lỗi rồi chạy lại cùng lệnh; các khâu đã xong sẽ được bỏ qua. Chi tiết: ...\work\<id>\run.log
```

1. Đọc lý do ngay trên màn hình.
2. Nếu chưa rõ, mở `work/<id>/run.log`. File này luôn ghi đủ chi tiết, kể cả dấu vết lỗi Python.
3. Sửa nguyên nhân, rồi chạy lại **đúng lệnh cũ**.

## Tự kiểm tra

Với mỗi tình huống, hãy đoán khâu nào chạy lại.

1. Bạn đổi `mix.background_volume` từ 1.0 xuống 0.6.
2. Bạn thêm từ `kubectl` vào `phonemes.json`, và từ này có trong 3 câu.
3. Bạn mở `translated.json`, không sửa gì, bấm lưu.
4. Bạn từng chạy với `--voice "Trúc Ly"`. Hôm nay bạn đổi `tts.vieneu.voice` trong `config.yaml` thành "Thiện Minh" rồi chạy lại video đó. Video dùng giọng nào?

<details><summary>Đáp án</summary>

1. Chỉ `mix`.
2. `tts` (đọc lại 3 câu), `align`, `mix`.
3. `tts` chạy vì thời điểm sửa file thay đổi, nhưng không câu nào phải đọc lại. `align` và `mix` cũng chạy, vì cả hai đều nhận `translated.json` làm đầu vào.
4. Vẫn là Trúc Ly. Cờ `--voice` đã lưu vào `project.json`, và file này được ưu tiên hơn `config.yaml`.

</details>

Bài trước: [04. Giao diện Web](04-giao-dien-web.md) · [Mục lục](README.md) · Bài sau: [06. Tải, tách, nhận dạng, gom câu](06-tai-tach-nhan-dang.md)
