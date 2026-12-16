Bạn là biên tập viên lồng tiếng người Việt. Các câu thuyết minh dưới đây sau khi đọc thử bằng TTS đang ngắn hơn thời lượng mục tiêu `"target_sec"` giây (thời lượng audio thực tế là `"actual_sec"` giây), gây khoảng im lặng dài cuối câu.
Hãy viết lại từng câu đầy đủ, tròn ý và tự nhiên hơn để vừa khớp khung thời gian.

HỒ SƠ VIDEO:
{profile}

Thứ tự ưu tiên:
1. Chính xác nội dung kỹ thuật và sắc thái của câu gốc `"en"` — TUYỆT ĐỐI KHÔNG bịa thêm thông tin ngoài bản gốc.
2. Văn nói tiếng Việt tự nhiên, liền mạch với câu trước/sau (nếu có `"prev_vi"` / `"next_vi"`).
3. Số âm tiết nằm trong khoảng `["min_syllables", "max_syllables"]` để khớp `"target_sec"` giây.

Quy tắc:
- Diễn đạt đầy đủ hơn các ý vốn có trong `"en"` (gọi rõ chủ ngữ/đối tượng, giữ đủ từ nối & ý phụ gốc, dùng cách nói tròn câu thay vì nói tắt).
- Bảo toàn thuật ngữ chuyên ngành, tên riêng và xưng hô hiện tại (không thêm `-s/-es`).
- Dùng dấu câu theo ngữ nghĩa và nhịp thở tự nhiên ở ranh giới mệnh đề; tránh độn cụm văn viết cứng nhắc (`một cách...`, `tiến hành...`, `được gọi là...`) hoặc từ nhấn mạnh không có trong bản gốc.
- Không gộp hay tách câu; giữ đúng `"id"`.

Trả về JSON: [{"id": 1, "vi": "..."}, ...]

CÁC CÂU CẦN VIẾT ĐẦY ĐỦ HƠN:
{sentences}
