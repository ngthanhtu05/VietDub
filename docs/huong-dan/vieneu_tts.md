# VieNeu-TTS v3 Turbo trong VietDub

Tài liệu cấu hình engine **VieNeu-TTS v3 Turbo (`vieneu 3.8.7`, Apache 2.0)** — engine giọng đọc duy nhất, mặc định của VietDub (F5-TTS và Edge-TTS đã được gỡ khỏi dự án; kiểm chứng trên **AMD Ryzen 5 6600HS + NVIDIA RTX 3050 Laptop 4 GB, PyTorch 2.5.1+cu121**).

---

## 1. Điểm nổi bật của `vieneu 3.8.7` (`v3turbo`)
- **Chạy thẳng PyTorch trên RTX 3050 4 GB VRAM** (~500 MB VRAM, tốc độ batch ~0.33 giây/câu — tự động rơi về ONNX/CPU nếu không có GPU).
- **Không cần `eSpeak NG` hay `llama-cpp-python`** (dùng `sea-g2p` thuần Python/Rust wheel).
- **48 kHz xuyên suốt (TTS → align → mix) + 25 giọng preset tự nhiên** (Nam/Nữ, Bắc/Trung/Nam: *Hải Đăng*, *Trúc Ly*, *Thiện Minh*, *Ngọc Huyền*, *Xuân Vĩnh*, *Thục Đoan*...), kèm nhân bản giọng tức thì từ tệp WAV do bạn chỉ định ở `tts.ref_audio`.
- **Đọc song ngữ Việt–Anh tự nhiên (*bilingual code-switching*)**: tự đọc chuẩn `React`, `pull request`, `production`, `code`, `Docker`... và hỗ trợ ghi đè IPA qua `dub/assets/phonemes_en.csv` / `work/<id>/phonemes.json`.

---

## 2. Cách sử dụng ngay trong VietDub

- Xem danh sách 25 giọng có sẵn:
  ```powershell
  python -m dub voices
  ```
- Kiểm tra môi trường:
  ```powershell
  python -m dub check
  ```
- Chạy một video với giọng tùy chọn (*Trúc Ly* hoặc *Hải Đăng*):
  ```powershell
  python -m dub "<link hoặc video_id>" --voice "Trúc Ly"
  ```
- Đọc lại từ bước TTS khi đổi giọng hoặc cập nhật `phonemes.json`:
  ```powershell
  python -m dub O_zcc6Xl12g --voice "Trúc Ly" --redo-from tts
  ```
- Đặt giọng mặc định: sửa `tts.vieneu.voice` trong `config.yaml` (hoặc chọn trên Web UI).

---

## 3. Cài đặt lại trên máy khác
Để tránh `gradio` nâng `huggingface_hub >= 1.0` làm xung đột `transformers 4.x`:
```powershell
pip install -c constraints.txt -r requirements.txt
pip install demucs==4.0.1 vieneu --no-deps
```
