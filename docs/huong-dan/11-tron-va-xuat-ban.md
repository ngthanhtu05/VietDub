# Bài 11. Trộn, phụ đề, xuất bản

Bài trước: [10. Kiểm soát chất lượng](10-kiem-soat-chat-luong.md) · [Mục lục](README.md) · Bài sau: [12. Tra cứu lệnh](12-tra-cuu-lenh.md)

Học xong bài này, bạn hiểu file MP4 được ghép ra sao, chỉnh được nhạc nền, và tạo được gói thông tin để đăng YouTube. Code: [`dub/mix.py`](../../dub/mix.py), [`dub/subtitles.py`](../../dub/subtitles.py), [`dub/publish.py`](../../dub/publish.py).

## 1. Các bước của khâu `mix`

```
1. Kiểm tra dữ liệu còn khớp nhau   (lệch thì dừng, không đụng MP4 cũ)
2. Ghép các câu thành một track     ► vi_voice.wav
3. Ghi phụ đề                       ► vi.srt, song_ngu.srt, en.srt
4. Cân âm lượng nhạc nền
5. Xuất nhạc nền riêng              ► nhac_nen.m4a
6. Đo độ to của giọng (lượt 1)
7. Trộn và đóng gói (lượt 2)        ► dubbed.mp4
```

Hình ảnh được chép nguyên, không mã hóa lại. Nhờ vậy khâu này nhanh và hình không giảm chất lượng.

## 2. Ghép giọng

`build_voice_track()` tạo một dải im lặng dài bằng video, rồi đặt từng câu vào đúng giờ. Trước khi đặt, mỗi câu được:

1. Đưa về cùng mức âm lượng, cộng hoặc trừ theo năng lượng giọng gốc (GĐ 7).
2. Giới hạn đỉnh để không bị rè.
3. Làm mờ 8 mili-giây ở hai đầu để không có tiếng "tách".

## 3. Nhạc nền ở chế độ `long_tieng`

### Cân âm lượng tự động

Nhạc của mỗi video to nhỏ khác nhau. `auto_bg_gain()` đưa nhạc về quanh −24 dBFS. **dBFS** đo độ to của âm thanh số: 0 là to nhất, càng âm càng nhỏ. Kết quả thật:

| Độ to của nhạc gốc | Nhân với | Giải thích |
|---:|---:|---|
| −12 dB | 0,35 | Quá to, giảm mạnh. 0,35 là mức thấp nhất cho phép |
| −18 dB | 0,50 | Hơi to |
| −24 dB | 1,00 | Đúng mức |
| −30 dB | 1,50 | Hơi nhỏ. 1,5 là mức cao nhất cho phép |
| −40 dB | 1,00 | Gần như không có nhạc, không khuếch đại |

Dòng cuối là trường hợp đặc biệt. Dưới −34 dB, thứ còn lại không phải nhạc mà là tiếng ồn phòng. Hệ thống giảm nó xuống 45% (`mix.weak_background_volume`, trên web là **Nền phòng hội thảo**) và không hạ nhạc theo lời nói nữa, để nền không phập phồng.

### Hạ nhạc khi có lời

Kỹ thuật này gọi là **ducking**: nhạc tự nhỏ lại khi giọng Việt vang lên, và to trở lại khi ngắt câu.

| Khóa | Mặc định | Ý nghĩa |
|---|---:|---|
| `duck_threshold` | 0,02 | Giọng to hơn mức này thì bắt đầu hạ nhạc |
| `duck_ratio` | 4,0 | Hạ mạnh tới đâu |
| `duck_attack` | 40 ms | Hạ nhanh cỡ nào |
| `duck_release` | 350 ms | Trở lại chậm cỡ nào |

## 4. Độ to của giọng

**LUFS** đo độ to theo cảm nhận của tai người. Giọng được đưa về −16 LUFS (`mix.voice_lufs`).

Việc này làm hai lượt. Lượt đầu chỉ đo. Lượt sau nhân cả track với **một** hệ số cố định. Làm một lượt thì ffmpeg phải vừa nghe vừa chỉnh, khiến chỗ to chỗ nhỏ bị san bằng và mất ngữ điệu đã tốn công tạo ở GĐ 7.

Sau khi trộn, 10 video đo ngày 18/12/2026 đều ở khoảng −15,8 LUFS. YouTube lấy −14 LUFS làm chuẩn và chỉ giảm video to hơn, nên video có thể nghe nhỏ hơn các video khác khoảng 2 dB. Muốn to hơn, thử `voice_lufs: -14`.

## 5. Phụ đề

| File | Nội dung | Giờ theo |
|---|---|---|
| `vi.srt` | Lời Việt, đúng bản được đọc | Giọng Việt |
| `song_ngu.srt` | Một dòng Việt, một dòng Anh | Giọng Việt |
| `en.srt` | Lời Anh | Câu gốc |

Câu dài được tách thành nhiều phụ đề ngắn, mỗi dòng tối đa 42 ký tự, tối đa 2 dòng, hiện ít nhất 1,2 giây. Chỗ tách được chọn sao cho dễ đọc: ưu tiên dấu câu, rồi tới trước từ nối, tránh kết thúc dòng bằng "của" hay "một".

Ví dụ thật từ `split_cue()`, một câu dài 7 giây:

```
00:00:10,000 --> 00:00:14,605
Hôm nay mình sẽ cùng các bạn xây dựng
một máy chủ web nhỏ từ con số không,

00:00:14,605 --> 00:00:17,000
rồi chạy thử ngay trên laptop của bạn.
```

Giờ chuyển được chia theo số ký tự. Đoạn đầu dài hơn nên hiện lâu hơn.

## 6. Bên trong `dubbed.mp4`

| Track | Nội dung | Mặc định |
|---|---|---|
| Hình | Chép nguyên từ video gốc | Có |
| Âm thanh 1 | Giọng Việt đã trộn nhạc | Có |
| Âm thanh 2 | Âm thanh gốc | Không |
| Phụ đề 1 | Tiếng Việt | Có |
| Phụ đề 2 | Song ngữ | Không |

Phụ đề là phụ đề mềm, tắt bật được trong trình phát như VLC. Nếu không muốn nhúng phụ đề, đặt `mix.embed_subtitles: false`. Các file `.srt` vẫn được tạo.

Khi `dubbed.mp4` đang mở ở trình phát khác, bản mới được lưu thành `dubbed_new.mp4`.

## 7. Gói xuất bản YouTube

### Cách nhanh, không dùng AI

```powershell
.venv\Scripts\python -m dub publish-pack "<id>"
```

Tiêu đề ghép từ tiêu đề gốc. Chapters lấy từ mô tả gốc nếu có, không thì từ các mốc cố định. Tags lấy từ tên kênh và thuật ngữ.

### Cách hay hơn, nhờ ChatGPT hoặc Claude

```powershell
.venv\Scripts\python -m dub publish-pack "<id>" --export-prompt --clip
```

Dán câu trả lời vào `work/<id>/manual/publish_reply.txt`, rồi:

```powershell
.venv\Scripts\python -m dub publish-pack "<id>" --apply
```

Nếu dùng Gemini hoặc Ollama thì gộp thành một lệnh với `--llm`. Cờ này chỉ có tác dụng khi `translate.provider` là `gemini` hoặc `ollama`. Ở chế độ `manual`, hệ thống lặng lẽ dùng cách không có AI.

### Kết quả

| File trong `out/` | Nội dung |
|---|---|
| `youtube_meta.txt` | Tiêu đề, mô tả, tags, bình luận ghim, sẵn để sao chép |
| `youtube_meta.json` | Cùng nội dung, dạng dữ liệu |
| `publish_llm.json` | Bản LLM viết. Còn file này thì mọi lần chạy sau đều ưu tiên dùng nó |

Muốn quay về bản tự động, xóa `publish_llm.json` rồi chạy lại.

### Bản quyền

Video gốc thuộc về tác giả. Việc đăng lại bản lồng tiếng cần được phép, kể cả khi ghi nguồn. README chính của dự án khuyên không đăng lại video đã lồng tiếng. Hãy xin phép chủ kênh trước khi đăng công khai.

## Tự kiểm tra

1. Nhạc gốc đo được −18 dB. Hệ thống làm gì?
2. Vì sao phải đo độ to hai lượt?
3. Bạn rút gọn câu bằng `fix-qc`. `vi.srt` hiện câu cũ hay câu mới?
4. Bạn chạy `publish-pack` sau khi đã áp dụng bản LLM, và vẫn thấy tiêu đề của LLM. Vì sao?

<details><summary>Đáp án</summary>

1. Nhân với khoảng 0,50 để đưa về −24 dB, rồi hạ thêm khi có lời.
2. Để lượt sau dùng một hệ số cố định, giữ nguyên chỗ to chỗ nhỏ.
3. Câu mới. Phụ đề tiếng Việt luôn theo bản được đọc.
4. `publish_llm.json` còn đó nên được ưu tiên.

</details>

Bài trước: [10. Kiểm soát chất lượng](10-kiem-soat-chat-luong.md) · [Mục lục](README.md) · Bài sau: [12. Tra cứu lệnh](12-tra-cuu-lenh.md)
