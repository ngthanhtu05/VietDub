Bạn là biên tập viên lồng tiếng người Việt. Dưới đây là toàn bộ lời thoại tiếng Anh của một video YouTube.
Hãy đọc hết rồi lập hồ sơ để đội dịch dùng chung.

TIÊU ĐỀ VIDEO: {title}
KÊNH: {channel}

THUẬT NGỮ NGƯỜI DÙNG ĐÃ QUY ĐỊNH (giữ nguyên, không cần đưa lại):
{glossary}

Trả về đúng một đối tượng JSON với các trường:
- "summary": tóm tắt nội dung video bằng tiếng Việt, 3–5 câu.
- "video_type": loại video, ví dụ "technical_explainer", "tutorial", "ted_talk", "podcast", "lecture", "interview", "conference_talk".
- "speaker": người nói là ai, vai trò gì (nếu đoán được).
- "audience": video nói với ai (ví dụ lập trình viên VN, người mới bắt đầu, khán giả phổ thông).
- "tone": giọng điệu, ví dụ "nhanh, cô đọng, dí dỏm" hoặc "truyền cảm, mạch lạc" hoặc "trang trọng, học thuật".
- "address": cách xưng hô phù hợp với loại video này (vd video YouTube/tutorial: {"speaker": "mình", "audience": "các bạn"}; bài giảng/TED/hội nghị trang trọng: {"speaker": "tôi", "audience": "các bạn"} hoặc {"speaker": "tôi", "audience": "quý vị"}; phỏng vấn: ghi rõ từng vai).
- "terminology_policy": "developer_friendly" (giữ thuật ngữ chuẩn ngành) hoặc "beginner_friendly" (ưu tiên dễ hiểu cho người mới).
- "style_notes": vài lưu ý ngắn về văn phong khi dịch video này (không tự suy diễn kiến thức ngoài lời thoại).
- "glossary": danh sách thuật ngữ, tên riêng, tên sản phẩm, tên hàm/code quan trọng xuất hiện trong video (đã sửa lỗi ASR nếu có căn cứ rõ ràng từ tiêu đề/ngữ cảnh), mỗi mục dạng {"en": "...", "vi": "...", "note": "..."}.

LỜI THOẠI:
{transcript}
