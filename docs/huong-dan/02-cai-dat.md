# Bài 02. Cài đặt

Bài trước: [01. Tổng quan](01-tong-quan.md) · [Mục lục](README.md) · Bài sau: [03. Video đầu tiên](03-video-dau-tien.md)

Học xong bài này, bạn có môi trường chạy được và hiểu vì sao phải cài đúng thứ tự.

> Nếu thư mục dự án đã có sẵn `.venv`, hãy nhảy thẳng tới [bước 6](#bước-6-kiểm-tra) để kiểm tra. Có thể mọi thứ đã cài xong.

## 1. Bạn cần những gì

| Thứ cần có | Chi tiết |
|---|---|
| Windows | Dự án được phát triển và kiểm tra trên Windows 11 |
| Python 3.11 | Bản này khớp với PyTorch 2.5.1 mà dự án dùng |
| Card NVIDIA | Cấu hình mặc định chỉnh cho card 4 GB (RTX 3050). Không có card thì vẫn chạy bằng CPU, nhưng chậm hơn nhiều |
| Ổ đĩa | Khoảng 6 GB cho thư viện trong `.venv`, 2 GB cho các mô hình tải về, và 136 MB đến 1,2 GB cho mỗi video |
| Mạng | Để tải thư viện, mô hình và video |

Các con số này được đo trên máy thật. Ví dụ: video 2 phút rưỡi chiếm 136 MB, video 17 phút rưỡi chiếm khoảng 1,2 GB.

## 2. Cài từng bước

Mở PowerShell tại thư mục gốc của dự án.

### Bước 1. Tạo môi trường ảo

```powershell
py -3.11 -m venv .venv
```

**Môi trường ảo** (virtual environment) là một bản Python riêng nằm trong thư mục `.venv`. Thư viện cài vào đây không đụng tới Python chung của máy. Vì vậy mọi lệnh trong tài liệu đều gọi `.venv\Scripts\python` thay vì `python`.

### Bước 2. Cài PyTorch bản CUDA trước

```powershell
.venv\Scripts\python -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
```

Phải cài bước này **trước** bước 3. Nếu để `pip` tự chọn, nó có thể cài bản PyTorch chỉ chạy CPU. Phần `cu121` nghĩa là bản dành cho CUDA 12.1.

### Bước 3. Cài các thư viện còn lại

```powershell
.venv\Scripts\python -m pip install -c constraints.txt -r requirements.txt
```

Phần `-c constraints.txt` giữ nguyên ba phiên bản: `torch==2.5.1`, `torchaudio==2.5.1` và `transformers<5`. Lý do của dòng cuối: transformers bản 5 tắt PyTorch khi PyTorch cũ hơn 2.6.

### Bước 4. Cài Demucs và VieNeu không kèm phụ thuộc

```powershell
.venv\Scripts\python -m pip install demucs==4.0.1 vieneu --no-deps
```

`--no-deps` nghĩa là chỉ cài đúng hai gói này. Nếu bỏ cờ đó:

- `demucs 4.0.1` đòi `torchaudio` cũ hơn 2.1, xung đột với bản 2.5.1.
- `vieneu` kéo theo `gradio`, gói này đòi `huggingface_hub` từ 1.0 trở lên, xung đột với `transformers` dòng 4.

Các thư viện mà hai gói này thật sự cần đã được liệt kê sẵn trong `requirements.txt`.

### Bước 5. ffmpeg

Bạn thường không phải làm gì. VietDub tìm ffmpeg theo thứ tự:

1. Đường dẫn trong `config.yaml` (khóa `ffmpeg`).
2. ffmpeg có sẵn trong PATH của máy.
3. Bản đi kèm thư viện `imageio-ffmpeg`, đã cài ở bước 3.

### Bước 6. Kiểm tra

```powershell
.venv\Scripts\python -m dub check
```

Kết quả trên một máy đã cài đúng:

```
Python 3.11.9 (...\.venv\Scripts\python.exe)
  [OK] PyTorch CUDA: torch 2.5.1+cu121, NVIDIA GeForce RTX 3050 Laptop GPU, 4.0 GB VRAM
  [OK] ffmpeg: ...\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe
  [OK] yt_dlp: đã cài
  [OK] faster_whisper: đã cài
  [OK] vieneu: đã cài
  [OK] demucs: đã cài
  [OK] google.genai: đã cài
  [OK] fastapi: đã cài
  [OK] uvicorn: đã cài
  [OK] Silero VAD (faster_whisper.vad): sẵn sàng (ONNX)
  [OK] FFmpeg rubberband (GĐ 7 cao độ bảo toàn formant): sẵn sàng
  [OK] deno (yt-dlp cần để tải YouTube): ...\.venv\Scripts\deno.EXE
  [OK] CTranslate2 (Whisper) thấy GPU: 1 GPU, ctranslate2 4.9.3
  [OK] Dịch thuật: thủ công (manual — dùng export-translate / import-translate, không cần API key)
  [OK] Giọng VieNeu: v3turbo — Hải Đăng (xem tất cả: python -m dub voices)
Mọi thứ sẵn sàng.
```

Cách đọc:

| Ký hiệu | Nghĩa |
|---|---|
| `[OK]` | Dùng được |
| `[!!]` | Phải xử lý trước khi chạy |
| `[--]` | Thiếu nhưng không bắt buộc. Ví dụ ffmpeg không có `rubberband` thì hệ thống dùng `atempo`, khi đó vẫn đổi được tốc độ nhưng không đổi được cao độ |

Dòng `[!!] PyTorch CUDA ... KHÔNG thấy GPU` thường là do bước 2 bị bỏ qua hoặc cài sau bước 3. Cách sửa ở [bài 15](15-xu-ly-su-co.md).

## 3. Lần chạy đầu tiên sẽ tải mô hình

Các mô hình tự tải về khi được dùng lần đầu. Kích thước đo trên máy thật:

| Mô hình | Dùng cho | Dung lượng |
|---|---|---|
| Whisper `large-v3-turbo` | Nhận dạng, nghe lại giọng Việt | khoảng 1,5 GB |
| VieNeu-TTS v3 Turbo | Đọc tiếng Việt | khoảng 0,3 GB |
| MOSS Audio Tokenizer Nano | Phần đi kèm của VieNeu | khoảng 85 MB |
| Demucs `htdemucs` | Tách nhạc | khoảng 80 MB |

Chúng nằm trong thư mục người dùng, không nằm trong dự án:

- `%USERPROFILE%\.cache\huggingface\hub` cho Whisper và VieNeu.
- `%USERPROFILE%\.cache\torch\hub\checkpoints` cho Demucs.

Vì vậy lần chạy đầu lâu hơn hẳn những lần sau. Silero VAD đi kèm sẵn trong `faster-whisper` nên không phải tải riêng.

## 4. Chọn giọng đọc

Xem 25 giọng có sẵn:

```powershell
.venv\Scripts\python -m dub voices
```

Mỗi dòng cho biết giới tính, vùng miền và phong cách. Một vài giọng để bắt đầu:

| Giọng | Mô tả |
|---|---|
| Hải Đăng | Nam, Bắc, tự nhiên (mặc định) |
| Trúc Ly | Nữ, Bắc, tự nhiên |
| Ngọc Huyền | Nữ, Bắc, tự nhiên |
| Thiện Minh | Nam, Bắc, kể chuyện |
| Thục Đoan | Nữ, Nam, kể chuyện |
| Quang Sơn | Nam, Trung, tự nhiên |

Nên chọn giọng cùng giới tính với người nói trong video. Đổi giọng mặc định bằng khóa `tts.vieneu.voice` trong `config.yaml`, hoặc chọn trên giao diện web.

### Dùng giọng của chính bạn (tùy chọn)

1. Ghi âm 5 đến 10 giây trong phòng yên tĩnh.
2. Chạy lệnh chuẩn bị giọng mẫu. Thêm `--start` và `--end` nếu muốn cắt lấy đoạn đẹp.
   ```powershell
   .venv\Scripts\python -m dub prepare-voice "C:\ghi-am.m4a" --start 1.2 --end 9.5
   ```
3. Mở `voices/ref_vi.txt` và sửa cho đúng từng chữ bạn đã đọc. File này do Whisper chép lời nên có thể sai.
4. Đặt `tts.vieneu.use_ref_audio: true` trong `config.yaml`.

Chỉ dùng giọng của chính bạn, hoặc giọng mà bạn được phép dùng.

## 5. Chuẩn bị cách dịch

**Dịch thủ công** (mặc định): không cần cài gì thêm. Bạn chỉ cần một tài khoản ChatGPT hoặc Claude trên web.

**Dịch bằng Gemini:** tạo API key tại <https://aistudio.google.com/apikey>, lưu vào biến môi trường, rồi **mở cửa sổ PowerShell mới**.

```powershell
setx GEMINI_API_KEY "dán-key-vào-đây"
```

Sau đó đổi `translate.provider` thành `gemini`, hoặc thêm `--provider gemini` vào lệnh chạy. Đừng ghi API key vào `config.yaml`, vì file này được đưa lên git.

**Dịch bằng Ollama:** cài Ollama, tải model, rồi dùng `--provider ollama`.

```powershell
ollama pull qwen2.5:7b
```

## 6. Nếu máy không có card NVIDIA

Theo code, Whisper, Demucs và VieNeu đều tự chuyển sang CPU khi không thấy GPU, nên bạn không bắt buộc phải sửa cấu hình. Tuy nhiên, dự án mới chỉ được chạy thật trên máy có card NVIDIA. Nếu bạn dùng máy không có card, hãy thử với một video thật ngắn trước. Lệnh `check` vẫn báo `[!!]` ở dòng PyTorch CUDA và CTranslate2, điều này là bình thường trong trường hợp của bạn. Để giảm thời gian chờ:

- Dùng chế độ `thuyet_minh` để bỏ qua khâu tách nhạc.
- Cân nhắc tắt Whisper nghe lại bằng `tts.qc.whisper: false`. Đổi lại, hệ thống sẽ không tự phát hiện câu đọc vấp.

## Tự kiểm tra

1. Vì sao phải cài PyTorch trước `requirements.txt`?
2. `--no-deps` ở bước 4 để làm gì?
3. Dòng `[--]` trong kết quả `check` có cần sửa ngay không?
4. Bạn vừa `setx GEMINI_API_KEY` nhưng `check` vẫn báo chưa đặt. Vì sao?

<details><summary>Đáp án</summary>

1. Để có bản CUDA. Nếu `pip` tự chọn, nó có thể cài bản chỉ chạy CPU.
2. Ngăn `demucs` và `vieneu` kéo theo các thư viện xung đột phiên bản.
3. Không. Đó là tính năng tùy chọn, hệ thống có cách thay thế.
4. `setx` chỉ có hiệu lực với cửa sổ mở sau đó. Hãy mở PowerShell mới.

</details>

Bài trước: [01. Tổng quan](01-tong-quan.md) · [Mục lục](README.md) · Bài sau: [03. Video đầu tiên](03-video-dau-tien.md)
