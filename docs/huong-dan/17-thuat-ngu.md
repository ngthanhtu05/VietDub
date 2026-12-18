# Bài 17. Bảng thuật ngữ

Bài trước: [16. Sửa code](16-sua-code.md) · [Mục lục](README.md) · Bài sau: [18. Luồng chạy trong log](18-luong-chay-trong-log.md)

## Khái niệm riêng của VietDub

| Từ | Nghĩa | Học ở |
|---|---|---|
| **Anchor** (mốc cố định) | Câu bị ghim đúng giờ gốc, vì trùng chuyển cảnh hoặc chuyển ý | [09](09-can-thoi-gian.md#mốc-cố-định-anchor) |
| **Bản đọc** | Lời thật sự được đọc. Có thể là bản rút gọn, khác với bản dịch | [07](07-dich-thuat.md#tự-chỉnh-độ-dài) |
| **Bộ nhớ đệm** (cache) | Kết quả cũ được giữ lại để khỏi làm lại | [05](05-co-che-pipeline.md#6-bộ-nhớ-đệm-bên-trong-từng-khâu) |
| **Cửa sổ** | Khung câu gốc cộng phần được lấn sang khoảng lặng phía sau | [09](09-can-thoi-gian.md#2-bước-một-phân-loại-từng-câu) |
| **Dấu vân tay** (fingerprint) | Mã tóm tắt đầu vào và cấu hình, để biết khâu có cần chạy lại không | [05](05-co-che-pipeline.md#1-ý-tưởng-chính) |
| **Delivery** | Nhãn ngữ điệu của câu: hỏi, nhấn, nối ý... | [07](07-dich-thuat.md#8-nhãn-ngữ-điệu) |
| **GĐ 5, 6, 7** | Ba đợt nâng cấp: QC tự động, mượn thời gian, chuyển ngữ điệu | [01](01-tong-quan.md#3-dây-chuyền-9-khâu) |
| **Im lặng dư** | Phần lặng nhiều hơn video gốc, do giọng Việt xong sớm | [10](10-kiem-soat-chat-luong.md#im-lặng-dư-tính-thế-nào) |
| **Khâu** (stage) | Một bước trong pipeline | [01](01-tong-quan.md#3-dây-chuyền-9-khâu) |
| **Khối** | Nhóm câu nằm giữa hai mốc cố định | [09](09-can-thoi-gian.md#4-mượn-thời-gian-gđ-6) |
| **Khung** (slot) | Khoảng thời gian câu gốc được nói | [07](07-dich-thuat.md#2-ngân-sách-âm-tiết) |
| **Mượn thời gian** | Dời câu sớm hoặc trễ một chút để khỏi phải tua nhanh | [09](09-can-thoi-gian.md#4-mượn-thời-gian-gđ-6) |
| **Ngân sách âm tiết** | Số âm tiết câu dịch nên có để đọc vừa khung | [07](07-dich-thuat.md#2-ngân-sách-âm-tiết) |
| **R** | Thời lượng giọng Việt chia cho khung gốc | [09](09-can-thoi-gian.md#2-bước-một-phân-loại-từng-câu) |
| **Sticky** (dính) | Khâu không tự ghi đè kết quả đã có | [05](05-co-che-pipeline.md#7-khâu-dính-sticky) |

## Âm thanh

| Từ | Nghĩa |
|---|---|
| **Bán cung** (semitone) | Khoảng cách cao độ nhỏ nhất giữa hai phím đàn piano liền nhau |
| **Cao độ, F0** | Độ cao của giọng, đo bằng Hz. Giọng nam thường khoảng 85 đến 155 Hz, giọng nữ khoảng 165 đến 255 Hz |
| **dB** (decibel) | Đơn vị so sánh độ to. Giảm 6 dB là biên độ còn một nửa |
| **dBFS** | Độ to của âm thanh số. 0 là mức to nhất, số âm là nhỏ hơn |
| **Ducking** | Tự hạ nhạc khi có người nói |
| **Formant** | Đặc trưng tạo nên chất giọng. Giữ formant thì đổi cao độ không bị giọng "sóc chuột" |
| **Highpass** | Bộ lọc bỏ âm trầm. VietDub bỏ dưới 75 Hz để giảm tiếng ù |
| **kHz, tần số lấy mẫu** | Số lần đo âm thanh mỗi giây. 48 kHz là 48.000 lần |
| **LRA** | Mức chênh giữa chỗ to và chỗ nhỏ |
| **LUFS** | Độ to theo cảm nhận của tai. YouTube lấy −14 làm chuẩn |
| **Loudnorm** | Bộ lọc của ffmpeg đưa âm thanh về mức LUFS mong muốn |
| **Rubberband, atempo** | Hai cách đổi tốc độ mà giữ cao độ. Rubberband còn đổi được cao độ |
| **Stem** | Một phần âm thanh đã tách riêng: giọng, hoặc nhạc |
| **WAV** | File âm thanh không nén |

## AI và ngôn ngữ

| Từ | Nghĩa |
|---|---|
| **API key** | Chuỗi bí mật để dùng dịch vụ như Gemini. Không chia sẻ, không đưa lên git |
| **ASR** | Nhận dạng giọng nói thành chữ |
| **CER** | Tỷ lệ ký tự sai. 0 là giống hệt, có thể vượt 1 |
| **G2P** | Chuyển chữ thành âm vị |
| **Glossary** | Bảng thuật ngữ dùng thống nhất |
| **Hallucination** | AI bịa ra nội dung không có thật |
| **IPA** | Bảng ký hiệu phiên âm quốc tế |
| **LLM** | Mô hình ngôn ngữ lớn, như ChatGPT, Claude, Gemini |
| **PAVA** | Thuật toán tìm cách xếp giờ ít lệch nhất mà giữ đúng thứ tự |
| **Prompt** | Yêu cầu gửi cho LLM |
| **Temperature** | Mức ngẫu nhiên của AI. Cao thì đa dạng, thấp thì ổn định |
| **TTS** | Chuyển chữ thành giọng nói |
| **VAD** | Phát hiện lúc nào có tiếng nói |

## Máy tính và lập trình

| Từ | Nghĩa |
|---|---|
| **CSV** | Bảng dữ liệu dạng văn bản, các cột cách nhau bằng dấu phẩy |
| **CUDA** | Nền tảng để chạy tính toán trên card NVIDIA |
| **JSON** | Định dạng dữ liệu `{"khóa": "giá trị"}` |
| **MP4, track** | File video chứa nhiều dải riêng: hình, âm thanh, phụ đề |
| **Pipeline** | Dây chuyền xử lý, đầu ra bước này là đầu vào bước sau |
| **Provider** | Nơi thực hiện việc dịch: `manual`, `gemini`, `ollama` |
| **SRT, VTT** | Hai định dạng phụ đề |
| **venv** | Môi trường Python riêng của dự án |
| **VRAM** | Bộ nhớ của card đồ họa |
| **YAML** | Định dạng file cấu hình, phân cấp bằng dấu cách đầu dòng |

Bài trước: [16. Sửa code](16-sua-code.md) · [Mục lục](README.md) · Bài sau: [18. Luồng chạy trong log](18-luong-chay-trong-log.md)
