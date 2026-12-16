# Hướng B: VieNeu-TTS v3 Turbo (đã cài đặt và tích hợp sẵn vào VietDub)

Tài liệu cập nhật cho engine **VieNeu-TTS v3 Turbo (`vieneu 3.8.7`, Apache 2.0)** đã được cài đặt và tích hợp trực tiếp vào VietDub trên máy hiện tại (**Lenovo IdeaPad 5 Pro `82SN` — AMD Ryzen 5 6600HS + NVIDIA RTX 3050 Laptop 4 GB, PyTorch 2.5.1+cu121**).

---

## 1. Điểm nâng cấp lớn ở `vieneu 3.8.7` (`v3turbo`)
- **Chạy thẳng PyTorch trên RTX 3050 4 GB VRAM** (đã kiểm chứng: chỉ tốn **~500 MB VRAM**, tốc độ batch **~0.33 giây/câu**, nhanh hơn F5-TTS ~4–5 lần — tự động rơi về ONNX/CPU nếu không có GPU).
- **Không còn cần `eSpeak NG` hay `llama-cpp-python`** (dùng `sea-g2p` thuần Python/Rust wheel).
- **48 kHz + 25 giọng preset tự nhiên** (Nam/Nữ, Bắc/Trung/Nam: *Hải Đăng*, *Trúc Ly*, *Thiện Minh*, *Ngọc Huyền*, *Xuân Vĩnh*, *Thục Đoan*...), kèm nhân bản giọng tức thì từ `voices/ref_vi.wav`.
- **Đọc song ngữ Việt–Anh tự nhiên (*bilingual code-switching*)**: tự đọc chuẩn `React`, `pull request`, `production`, `code`, `Docker`... mà không cần phiên âm sang kiểu tiếng Việt.

---

## 2. Cách sử dụng ngay trong VietDub

- Xem danh sách 25 giọng có sẵn:
  ```powershell
  python -m dub voices
  ```
- Kiểm tra môi trường với VieNeu-TTS:
  ```powershell
  python -m dub check --engine vieneu
  ```
- Chạy một video bằng VieNeu-TTS (giọng nữ tự nhiên *Trúc Ly* hoặc nam tự nhiên *Hải Đăng*):
  ```powershell
  python -m dub "<link hoặc video_id>" --engine vieneu --voice "Trúc Ly"
  ```
- Muốn chạy lại riêng phần đọc/căn/trộn của video đã dịch sẵn (vd `O_zcc6Xl12g`) bằng VieNeu-TTS để so sánh trực tiếp với F5-TTS:
  ```powershell
  python -m dub O_zcc6Xl12g --engine vieneu --voice "Trúc Ly" --redo-from tts
  ```
- Đặt làm engine mặc định (nếu thích VieNeu hơn F5): đổi `tts.engine: vieneu` và `tts.vieneu.voice` trong `config.yaml`.

---

## 3. Cài đặt lại trên máy khác (giữ tương thích với F5-TTS)
Để tránh `gradio` nâng `huggingface_hub >= 1.0` làm hỏng `transformers 4.x` / `f5-tts`:
```powershell
pip install -c constraints.txt sea-g2p kaldi-native-fbank onnxruntime soxr
pip install vieneu --no-deps
```
