# Bài 16. Sửa code

Bài trước: [15. Xử lý sự cố](15-xu-ly-su-co.md) · [Mục lục](README.md) · Bài sau: [17. Bảng thuật ngữ](17-thuat-ngu.md)

Học xong bài này, bạn biết sửa ở file nào, những nguyên tắc không được phá, và tự thêm được một tính năng có kiểm thử. Bạn cần biết Python cơ bản và đã đọc bài 05.

## 1. Bản đồ module

```
                cli.py ◄──────────── web.py (gọi cli.py trong tiến trình con)
                  │                    │
   ┌──────┬───────┼───────┬──────┬─────┴──┐
   ▼      ▼       ▼       ▼      ▼        ▼
download separate asr  segment translate  tts ──► align ──► mix
                  │       │      │        │        │          │
                  ▼       ▼      ▼        ▼        ▼          ▼
                 vad     vad    llm    textnorm  timeline  subtitles
                               fidelity          prosody
                               sync              qc
                                        utils.py (mọi file đều dùng)
```

| Muốn sửa | Mở file | Hàm bắt đầu đọc |
|---|---|---|
| Thứ tự khâu, điều kiện chạy lại | `cli.py` | `build_stages()`, `_run_pipeline_locked()` |
| Lọc lời Whisper bịa | `asr.py`, `segment.py` | `suspect_segments()`, `segment.run()` |
| Cách cắt, gộp câu | `segment.py` | `build_sentences()` |
| Nội dung prompt | `prompts/*.md` | Không cần sửa Python |
| Ngân sách âm tiết | `align.py` | `syllable_goal()`, `max_syllables()` |
| Đọc câu trả lời của LLM | `translate.py` | `parse_manual_full()` |
| Cảnh báo bản dịch | `translate.py`, `fidelity.py` | `validate_translation()`, `check()` |
| Đọc số, đơn vị, ký hiệu | `textnorm.py` | `expand_numbers()`, `normalize_bilingual()` |
| Giọng đọc và đọc lại | `tts.py` | `VieNeuEngine`, `Synth` |
| Xếp giờ | `timeline.py` | `dynamic_place()` |
| Ngữ điệu | `prosody.py` | `analyze_video_prosody()` |
| Chấm điểm | `qc.py` | `evaluate_timeline()` |
| Âm lượng, đóng gói MP4 | `mix.py` | `build_mix_filter()`, `run()` |
| Phụ đề | `subtitles.py` | `split_cue()` |
| API của web | `web.py` | `create_app()` |
| Nút bấm, màn hình | `web_ui.html` | Tìm tên hàm trong thuộc tính `onclick` |

Nhiều file có `from dub.xxx import yyy` nằm **bên trong hàm**. Đó là chủ ý: tránh hai file gọi vòng nhau, và chỉ nạp thư viện nặng khi thật sự cần. Hãy giữ cách này.

## 2. Những nguyên tắc không được phá

1. **`id` là bất khả xâm phạm.** Sau khâu `segment`, không khâu nào được gộp, tách hay đánh số lại câu.
2. **Đọc lời sẽ phát qua `effective_text()`**, không đọc thẳng `row["vi"]`. Câu đang phát có thể là bản rút gọn.
3. **Ghi bản dịch qua `save_rows()`.** Hàm này kiểm tra, sao lưu, và đánh dấu câu cần đọc lại.
4. **Ghi JSON bằng `write_json()`.** Nó ghi ra file tạm rồi đổi tên, nên mất điện giữa chừng cũng không hỏng file.
5. **Thứ gì làm thay đổi âm thanh phải có mặt trong khóa bộ nhớ đệm.** Quên điều này thì người dùng đổi cấu hình mà nghe vẫn như cũ. Lỗi rất khó tìm.
6. **Thứ gì làm thay đổi đầu ra của khâu phải có mặt trong dấu vân tay**, tức là trong `fingerprint` hoặc `inputs` của khâu.
7. **API ghi dữ liệu phải nằm trong `work_lock(work)`.**
8. **Giải phóng bộ nhớ card đồ họa** trước khi nạp mô hình khác. Dùng `unload()` và `free_gpu()`.
9. **Không nâng `transformers` lên 5, không thêm `gradio`.** Lý do ở [bài 02](02-cai-dat.md).
10. **Thông báo cho người dùng viết bằng tiếng Việt**, và nói luôn cách xử lý.

## 3. Chạy kiểm thử

```powershell
.venv\Scripts\python -m pytest -q
```

Toàn bộ khoảng 220 kiểm thử chạy trong khoảng 20 giây. Chúng không gọi mạng và không đụng vào `work/`. Hãy chạy trên máy có card NVIDIA: khi giả lập máy không có card (`CUDA_VISIBLE_DEVICES=-1`), file `test_cli_and_io.py` **có lúc** làm Python dừng đột ngột (segmentation fault), có lúc lại qua bình thường. Nguyên nhân chưa được tìm ra.

```powershell
.venv\Scripts\python -m pytest -q tests/test_align.py
.venv\Scripts\python -m pytest -q -k "subtitle"
```

| File | Kiểm tra |
|---|---|
| `test_segment.py` | Cắt, gộp câu |
| `test_textnorm.py` | Đọc số, đơn vị, IPA |
| `test_translate.py`, `test_manual_length.py` | Dịch, prompt, độ dài |
| `test_align.py`, `test_stage6_7.py` | Xếp giờ, mốc, ngữ điệu |
| `test_subtitles_split.py` | Tách phụ đề |
| `test_dubbing_quality.py` | Đối chiếu nội dung, nhãn ngữ điệu |
| `test_pipeline_integrity.py` | Bộ nhớ đệm, đồng bộ, chống xuất dữ liệu cũ |
| `test_cli_and_io.py` | Dòng lệnh, đọc ghi file, trộn |
| `test_publish_and_web.py` | Web và gói YouTube |
| `test_misc.py` | Các hàm nhỏ |

### Viết kiểm thử theo kiểu của dự án

- Dùng `tmp_path` của pytest làm thư mục `work/<id>` giả. Không bao giờ dùng `work/` thật.
- Thay LLM bằng lớp giả `FakeLLM` trong `tests/test_translate.py`. Nó còn cố tình bỏ sót một câu để thử phần hỏi lại.
- Tạo âm thanh bằng sóng sin của NumPy thay vì dùng file thật.
- Ghi sẵn con số mong đợi do bạn tự tính. Đừng tính nó bằng chính hàm đang thử.

## 4. Quy trình sửa một thứ

1. **Tạo nhánh:** `git switch -c ten-thay-doi`.
2. **Viết kiểm thử trước** và chạy để thấy nó thất bại. Nếu nó qua ngay thì nó chưa kiểm tra được gì.
3. **Sửa code** vừa đủ để qua.
4. **Chạy cả bộ kiểm thử**, không chỉ kiểm thử của bạn.
5. **Nghe thử thật** trên một video ngắn. Kiểm thử không biết giọng có hay không.
6. **Cập nhật tài liệu** nếu hành vi thay đổi: `README.md`, chú thích trong `config.yaml`, và bài tương ứng trong thư mục này.

Khi thử trên video thật, sao lưu `translated.json` trước, và nhớ mỗi lúc chỉ chạy một pipeline.

## 5. Công thức cho các thay đổi hay gặp

### Thêm một khóa cấu hình

1. Đọc khóa kèm mặc định: `float(cfg.get("ten_khoa", 0.5))`. Dự án cũ chưa có khóa này vẫn phải chạy được.
2. Thêm vào `config.yaml` kèm chú thích.
3. Kiểm tra dấu vân tay trong `build_stages()`. Các nhóm `asr`, `segment`, `align`, `mix`, `separate`, `tts` được theo dõi trọn nhóm nên khóa mới tự được tính. Riêng `translate` và phần `prosody` ảnh hưởng tới `tts`, `mix` thì theo dõi **từng khóa**, bạn phải tự thêm vào danh sách.

### Thêm một đơn vị đo

Thêm vào danh sách `UNITS` trong `textnorm.py`, đặt đơn vị dài trước đơn vị ngắn. Thêm kiểm thử trong `test_textnorm.py`.

### Thêm một phong cách dịch

Thêm vào `STYLE_PRESETS` trong `translate.py`. Ô chọn trên web tự cập nhật.

### Thêm một cảnh báo QC

Thêm vào danh sách `issues` trong `evaluate_timeline()`. Nếu muốn `fix-qc` biết yêu cầu LLM làm gì với lỗi đó, sửa thêm phần chọn `action` trong `export_qc_fix_prompt()`. Phần này dò theo **chữ** trong lý do, nên đổi câu chữ của cảnh báo có thể làm hỏng nó.

### Thêm một lệnh phụ

Trong `cli.py`: viết hàm `cmd_xxx(args)`, thêm tên vào `subcmds`, khai báo tham số trong `main()`, và thêm vào bảng ánh xạ ở cuối.

### Thêm một API cho web

Thêm hàm trong `create_app()`. Luôn lấy thư mục bằng `_safe_work()` để chặn đường dẫn lạ. Nếu ghi dữ liệu thì dùng `work_lock()`. Việc dài phải chạy qua `JobManager`, không chạy thẳng trong API.

| Nhóm API | Đường dẫn |
|---|---|
| Khởi tạo | `GET /api/bootstrap`, `POST /api/config` |
| Dự án | `GET` và `DELETE /api/project/{vid}`, `POST .../config` |
| Sửa nội dung | `POST .../sentences`, `.../source`, `.../phonemes` |
| Dịch | `POST .../regenerate-prompt`, `.../import-reply`, `.../save-terms` |
| Sửa QC | `GET .../qc-fix-prompt`, `POST .../apply-partial` |
| Nghe thử | `POST .../preview-mix` |
| Xuất bản | `GET .../publish-prompt`, `POST .../apply-publish`, `.../publish-pack` |
| Tác vụ nền | `POST /api/jobs/run`, `/api/jobs/stop`, `GET /api/jobs/current` |
| File | `GET /api/media/{vid}/{đường dẫn}`, chỉ cho phép `out/`, `tts/`, `tts_fit/` |

`...` thay cho `/api/project/{vid}`.

## 6. Bài tập có lời giải: phát hiện lặp cụm từ

### Vấn đề

Giọng đọc đôi khi lặp một cụm, ví dụ "các bạn thấy các bạn thấy". Trong câu dài, CER vẫn dưới 0,35 nên câu được coi là đạt ([bài 08, mục 7](08-doc-tieng-viet.md#7-kiểm-tra-câu-vừa-đọc)). Hãy làm cho hệ thống tự phát hiện và đọc lại.

Lời giải dưới đây đã được chạy thử trên một bản sao của dự án. Nó **chưa** có trong code chính, để bạn tự làm.

### Bước 1. Viết kiểm thử

Tạo `tests/test_repeat.py`:

```python
from dub.tts import cer, repeated_phrase


def test_bat_cum_tu_bi_doc_lap():
    text = "Ở bên trái, các bạn thấy công cụ mặc định."
    heard = "Ở bên trái, các bạn thấy các bạn thấy công cụ mặc định."
    assert cer(text, heard) < 0.35          # lỗi này lọt qua ngưỡng CER
    assert repeated_phrase(text, heard) == "các bạn thấy"


def test_khong_bao_khi_cau_goc_co_y_lap():
    text = "Chạy thử, chạy thử rồi mới sửa."
    assert repeated_phrase(text, text) is None


def test_khong_bao_tu_lay():
    assert repeated_phrase("Từ từ thôi.", "Từ từ thôi.") is None
```

Chạy thử. Nó phải báo lỗi vì hàm chưa tồn tại:

```powershell
.venv\Scripts\python -m pytest -q tests/test_repeat.py
```

Hãy thử tự viết hàm trước khi xem tiếp.

### Bước 2. Viết hàm

<details><summary>Lời giải</summary>

Thêm vào `dub/tts.py`, ngay trên `class Listener`:

```python
def repeated_phrase(text: str, heard: str, min_words: int = 2) -> str | None:
    """Cụm từ Whisper nghe thấy lặp liền nhau mà câu cần đọc không lặp."""
    want, got = _plain(text).split(), _plain(heard).split()
    for n in range(len(got) // 2, min_words - 1, -1):
        for i in range(len(got) - 2 * n + 1):
            twice = got[i:i + 2 * n]
            if twice[:n] != twice[n:]:
                continue
            if not any(want[j:j + 2 * n] == twice for j in range(len(want))):
                return " ".join(twice[:n])
    return None
```

Hàm thử cụm dài trước, cụm ngắn sau. Chỉ xét từ 2 từ trở lên, vì tiếng Việt có rất nhiều từ láy như "từ từ". Nếu câu gốc vốn đã lặp như vậy thì bỏ qua.

</details>

### Bước 3. Nối vào phần kiểm tra

<details><summary>Lời giải</summary>

Vẫn trong `dub/tts.py`, có ba chỗ cần sửa.

Trong `_listen()`, ngay sau dòng `entry["heard"] = heard`:

```python
                entry.pop("repeat", None)
                phrase = repeated_phrase(entry["text"], heard)
                if phrase:
                    entry["repeat"] = phrase
```

Trong `_is_bad()`, sau phần kiểm tra `cer`:

```python
        if self.qc_whisper and entry.get("repeat"):
            return True
```

Trong `_score()`, thay dòng `return`:

```python
        repeat_pen = 1.0 if entry.get("repeat") else 0.0
        return entry.get("cer", 0.0) + 0.5 * self._duration_badness(entry, rate) + gap_pen + repeat_pen
```

Chỗ thứ ba hay bị quên. `_score()` quyết định bản đọc lại có tốt hơn bản cũ không. Không cộng điểm phạt ở đây thì bản bị lặp vẫn có thể thắng.

</details>

### Bước 4. Kiểm tra

```powershell
.venv\Scripts\python -m pytest -q
```

### Bước 5. Nghĩ tiếp

Câu đã đọc từ trước có được kiểm tra lại không? Không, vì `qc_key` của chúng không đổi. Muốn áp dụng cho video cũ, bạn phải làm cho `qc_key` thay đổi, ví dụ thêm một khóa cấu hình mới vào `tts.qc`. Đây là nguyên tắc số 5 và 6 trong thực tế.

## 7. Bài tập tự làm

Xếp từ dễ đến khó. Đây đều là những điểm thật trong dự án.

1. **Đơn vị mới.** Cho hệ thống đọc đúng `Mbps`.
2. **Thuật ngữ chung.** Tìm một từ bị "Việt hóa" trong video của bạn, viết IPA và thêm vào `phonemes_en.csv`.
3. **Bớt báo nhầm điều kiện.** `fidelity.py` coi *"If we look at..."* là câu điều kiện. Hãy bỏ qua mẫu này mà vẫn bắt được *"If it fails, restart it."*
4. **Bớt báo nhầm xưng hô.** `validate_translation()` đếm cả "chính mình" khi quyết định người nói có xưng "mình" hay không. Hãy sửa.
5. **Dự án từ file trên máy.** `video_id()` không nhận tên thư mục trong `work/`, nên web không chạy lại được loại dự án này. Hãy đề xuất cách sửa, và nghĩ xem khâu `download` sẽ ra sao khi không còn đường dẫn gốc.

## Tự kiểm tra

1. Bạn thêm khóa `align.foo`. Có cần sửa dấu vân tay không? Còn `translate.foo`?
2. Vì sao phụ đề phải dùng `effective_text()`?
3. Bạn sửa thuật toán tăng âm lượng trong `prosody.py`, chạy lại nhưng WAV trong `tts_fit/` vẫn cũ. Vì sao?

<details><summary>Đáp án</summary>

1. `align.foo` thì không, cả nhóm đã được theo dõi. `translate.foo` thì có, vì nhóm này liệt kê từng khóa.
2. Để chữ trên màn hình khớp với lời đang phát, kể cả khi câu đã được rút gọn.
3. Khóa bộ nhớ đệm tính từ dữ liệu và cấu hình, không tính từ code. Khi sửa thuật toán, hãy xóa `tts_fit/` để thử.

</details>

Bài trước: [15. Xử lý sự cố](15-xu-ly-su-co.md) · [Mục lục](README.md) · Bài sau: [17. Bảng thuật ngữ](17-thuat-ngu.md)
