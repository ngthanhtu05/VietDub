# Bài 04. Giao diện Web

Bài trước: [03. Video đầu tiên](03-video-dau-tien.md) · [Mục lục](README.md) · Bài sau: [05. Cơ chế pipeline](05-co-che-pipeline.md)

Học xong bài này, bạn làm được toàn bộ công việc trên trình duyệt và hiểu từng nút, từng trạng thái.

## 1. Mở giao diện

Nhấp đúp `start.bat`, hoặc chạy:

```powershell
.venv\Scripts\python -m dub web
```

Trình duyệt tự mở `http://127.0.0.1:8765`. Giữ cửa sổ dòng lệnh mở trong lúc dùng, vì đó là máy chủ. Nhấn `Ctrl+C` trong cửa sổ đó để dừng.

Nếu máy chủ đang chạy sẵn, `start.bat` chỉ mở thêm tab trình duyệt. Sau khi **sửa code Python**, bạn phải dừng và mở lại máy chủ thì thay đổi mới có hiệu lực.

Địa chỉ `127.0.0.1` nghĩa là chỉ máy của bạn truy cập được. Giao diện không có đăng nhập, nên đừng đổi `--host` để mở ra mạng ngoài.

## 2. Bố cục màn hình

```
┌──────────────┬──────────────────────────────────────────────┐
│ VietDub      │ Tên video                  [Sẵn sàng] [Tải MP4]│
│ [Dự án mới]  ├──────────────────────────────────────────────┤
│ Thư viện     │ Phòng thu │ Lời thoại & QC │ Dịch & IPA │ Xuất bản │
│ [Tìm dự án]  ├──────────────────────────────────────────────┤
│  video 1     │                                              │
│  video 2     │            nội dung của tab đang chọn         │
│  video 3     │                                              │
│ Máy cục bộ   ├──────────────────────────────────────────────┤
│ Dịch thủ công│ Nhật ký   (bấm để mở rộng)                    │
└──────────────┴──────────────────────────────────────────────┘
```

### Thư viện

Mỗi video trong `work/` là một dự án. Dòng chữ nhỏ dưới tên cho biết trạng thái:

| Chữ hiện ra | Nghĩa | Việc tiếp theo |
|---|---|---|
| **Chờ dịch** | Chưa có bản dịch | Mở tab Dịch & IPA |
| **Chờ đọc** | Đã dịch, chưa có MP4 | Bấm Chạy TTS & Xuất MP4 |
| **QC 97.3%** | Đã có MP4, kèm tỷ lệ câu đạt | Nghe và sửa nếu cần |
| **MP4** | Đã có MP4 nhưng không có báo cáo QC | Nghe lại |
| **Cần xuất lại** | Bạn đã sửa gì đó, MP4 trên đĩa là bản cũ | Xuất lại |

Nút thùng rác xóa **toàn bộ** thư mục của video đó, gồm cả video gốc đã tải. Không khôi phục được. Các video khác không bị ảnh hưởng.

### Trạng thái tác vụ

Góc trên bên phải hiện **Sẵn sàng**, **Đang chạy · 35s**, **Hoàn tất** hoặc **Có lỗi**. Khi có tác vụ, nút **Dừng tác vụ** xuất hiện. Mỗi lúc chỉ có **một** tác vụ chạy nền. Bấm thêm tác vụ khác sẽ bị từ chối.

Thanh **Nhật ký** ở đáy màn hình chính là những dòng bạn thấy khi chạy bằng dòng lệnh. Khi báo "Có lỗi", hãy mở thanh này và đọc vài dòng cuối.

### Dự án mới

Bấm **Dự án mới**, dán link, rồi chọn một trong hai nút:

| Nút | Làm gì | Dùng khi |
|---|---|---|
| **Tải và tạo prompt** | Chạy khâu 1 đến 4 rồi tạo prompt | Dịch thủ công |
| **Chạy toàn bộ** | Chạy hết pipeline | Đã cấu hình Gemini hoặc Ollama, hoặc đã có bản dịch |

Giọng đọc và chế độ trộn đang chọn ở tab Phòng thu được áp dụng cho dự án mới.

## 3. Tab Phòng thu

### Khung xem video

Phát, tua 10 giây, chỉnh âm lượng, đổi tốc độ phát, toàn màn hình. Dải sóng bên dưới được vẽ từ mốc giờ và số chữ của từng câu, không phải từ âm thanh thật. Cột cao nghĩa là chỗ đó nhiều chữ.

Phía trên video có thể hiện một dải thông báo cho biết **việc cần làm tiếp**, ví dụ "Prompt dịch đã sẵn sàng" hay "Cần xuất lại video sau khi chỉnh sửa".

### Bộ trộn âm

| Điều khiển | Ý nghĩa | Lưu ở đâu |
|---|---|---|
| **Giọng đọc** | 25 giọng VieNeu | Chung và riêng |
| **Chế độ trộn** | Lồng tiếng hoặc Thuyết minh | Chung và riêng |
| **Âm thanh gốc** | Âm lượng tiếng gốc, chỉ dùng ở Thuyết minh | Chung và riêng |
| **Nhạc nền** | Âm lượng nhạc, chỉ dùng ở Lồng tiếng | Chung và riêng |
| **Nền phòng hội thảo** | Âm lượng nền khi video gần như không có nhạc | Chung và riêng |
| **Mượn thời gian** | Bật hoặc tắt GĐ 6 | Chỉ chung |
| **Giữ ngữ điệu gốc** | Bật hoặc tắt GĐ 7 | Chỉ chung |

"Chung" nghĩa là ghi vào `config.yaml`, ảnh hưởng mọi video chưa có cài đặt riêng. "Riêng" nghĩa là ghi vào `work/<id>/project.json`, chỉ ảnh hưởng video đang mở. Nhãn **Tùy chỉnh** cho biết video có cài đặt riêng.

> Điều dễ nhầm: nút **Lưu** ghi vào **cả hai nơi**. Chỉnh giọng cho một video rồi bấm Lưu cũng đổi giọng mặc định cho các video mới.

Nếu giọng bạn chọn khác giới tính với diễn giả, khung **Lệch giới tính giọng** hiện ra kèm nút đổi sang giọng phù hợp. Hệ thống đoán giới tính từ cao độ giọng gốc, và chỉ đoán khi đủ chắc: từ 175 Hz trở lên là nữ, từ 135 Hz trở xuống là nam. Ở giữa thì không cảnh báo. Thông tin này chỉ có sau khi khâu đọc đã chạy ít nhất một lần.

Ba nút hành động:

| Nút | Làm gì |
|---|---|
| **Nghe thử 15s** | Trộn nhanh 15 giây từ mốc bạn chọn, không tạo MP4. Cần đã có giọng Việt từ lần xuất trước |
| **Lưu** (`Ctrl+S`) | Chỉ lưu cấu hình |
| **Lưu & xuất lại MP4** | Lưu rồi trộn lại. Nếu bạn đổi giọng, các khâu đọc và căn giờ cũng tự chạy lại |

Nghe thử chỉ áp dụng các mức âm lượng và chế độ trộn. Đổi giọng đọc thì phải xuất lại mới nghe được.

### Bốn thẻ số liệu

| Thẻ | Ý nghĩa | Bấm vào |
|---|---|---|
| **Câu đạt QC** | Tỷ lệ câu không có lỗi đo được | Danh sách câu cần xem lại |
| **Độ lệch mốc** | Mốc quan trọng lệch nhiều nhất bao nhiêu mili-giây | Danh sách câu mượn nhịp |
| **Cao độ gốc** | Cao độ trung vị của diễn giả | Không có hành động |
| **Thuật ngữ IPA** | Số từ tiếng Anh tìm thấy | Bảng phát âm |

## 4. Tab Lời thoại & QC

Đây là nơi bạn dành nhiều thời gian nhất.

### Bộ lọc

| Nút | Hiện những câu |
|---|---|
| **Tất cả** | Mọi câu |
| **Cần xem lại** | Bị QC gắn cờ: lệch giờ, quá nhanh, im lặng dư, đọc vấp |
| **Đối chiếu dịch** | Có thể sai nội dung: số liệu, phủ định, điều kiện, tên phần mềm |
| **Mượn nhịp** | Bị dời so với câu gốc từ 0,08 giây trở lên |

Ô tìm kiếm nhận chữ tiếng Anh, tiếng Việt, hoặc `#12` để tới câu 12.

### Đọc một dòng

**Cột ID.** Nhãn *Anchor* nghĩa là câu này bị ghim đúng giờ gốc, không được dời để mượn thời gian.

**Cột Mốc & Audio.** Giờ của câu gốc và nút **Nghe** đoạn giọng Việt.

**Cột Chỉ số QC:**

| Phần | Ý nghĩa |
|---|---|
| Nhãn **Đạt** / **Xem lại** | Kết quả QC |
| Nhãn **Cần đọc lại** | Bạn đã sửa câu này sau lần đọc gần nhất |
| Nhãn **Chưa đọc** / **Chưa kiểm tra** | Chưa có file giọng, hoặc có rồi nhưng chưa chấm QC |
| `R=0.92` | Thời lượng đọc chia cho khung gốc. Gần 1 là đẹp |
| Thanh màu | Xanh khi R từ 0,88 đến 1,08. Vàng khi R từ 0,75 đến 0,88 hoặc từ 1,08 đến 1,20. Đỏ khi vượt ra ngoài |
| `×0.9` | Tốc độ sau xử lý. Dưới 1 là bị kéo chậm, trên 1 là bị tua nhanh |
| `+0.28s` hoặc `-0.28s` | Câu bắt đầu trễ hơn hoặc sớm hơn câu gốc |
| Ô chọn ngữ điệu | **Tự động** hoặc một trong 11 nhãn |

**Cột Lời lồng tiếng.** Ô soạn thảo. Nếu có dòng **Bản đọc**, hệ thống đang đọc một bản đã rút gọn hoặc viết dài hơn, khác với câu trong ô.

### Sửa và lưu

1. Sửa chữ trong ô, hoặc đổi ngữ điệu.
2. Nhãn "n câu chưa lưu" hiện ra.
3. **Lưu sửa đổi** chỉ lưu. **Lưu và xuất MP4** lưu, đọc lại đúng các câu đã sửa rồi xuất.

Nên sửa hết các câu cần sửa rồi xuất một lần, vì mỗi lần xuất đều phải trộn lại cả video.

### Sửa nhanh QC

Dùng khi có nhiều câu trượt và bạn muốn nhờ ChatGPT viết lại:

1. Bấm **Sửa nhanh QC**, rồi **Tạo và sao chép prompt**. Prompt chỉ chứa các câu trượt, kèm thời lượng thật và lý do trượt.
2. Dán vào ChatGPT hoặc Claude.
3. Dán JSON trả về vào ô bên phải.
4. Bấm **Gộp, đọc lại & Xuất MP4**.

## 5. Tab Dịch & IPA

### Kiểm tra lời gốc

Mở khối này để sửa lời tiếng Anh **trước khi dịch**. Hệ thống đánh dấu giúp bạn:

| Ghi chú | Nghĩa |
|---|---|
| **Tạm loại** | Đoạn Whisper có vẻ bịa ra, đã bị bỏ khỏi danh sách câu |
| **Cần nghe lại** | Đáng ngờ nhưng vẫn giữ |
| **Đã nhận dạng lại** | Đoạn này được nghe lại riêng và có kết quả tốt hơn |
| Từ bị tô dưới số câu | Whisper không chắc chắn về từ đó |

Bấm **Lưu lời gốc và tạo prompt**. Mốc thời gian được giữ nguyên. Nếu đã có bản dịch, hệ thống chỉ yêu cầu dịch lại những câu bạn vừa sửa.

### Cột trái: dịch theo ba số

**① Prompt dịch thủ công.** Chọn phong cách dịch, bấm **Tạo lại Prompt** để áp dụng, rồi **Sao chép prompt**.

**② Dán JSON trả về.** Dán vào ô, rồi chọn:

| Nút | Khi nào dùng |
|---|---|
| **Chỉ nhập JSON** | Lần đầu. Bạn xem cảnh báo trước. Nếu có câu lệch độ dài, prompt sửa được tự sao chép sẵn |
| **Nhập & Xuất MP4** | Khi đã yên tâm với bản dịch |

Nếu thông báo "Còn thiếu n câu", hãy dán phần bổ sung nối vào cuối ô rồi nhập lại.

LLM chọn cách dịch theo ngữ cảnh của video. Nếu muốn đổi cách dùng từ, bạn có thể sửa từng câu trong **Lời thoại & QC**.

### Cột phải: kiểm tra phát âm

**③ Kiểm tra phát âm IPA** liệt kê mọi từ tiếng Anh trong bản dịch cùng cách hệ thống sẽ đọc.

| Trạng thái | Nghĩa |
|---|---|
| **Chú ý** | Có vấn đề: bị đọc kiểu Việt, đọc không nhất quán, hoặc viết lúc số ít lúc số nhiều |
| **Từ điển** | Đã có cách đọc trong từ điển |
| **Tự động** | Để VieNeu tự đọc |

Bấm **Sửa** để đưa từ đó vào khung `phonemes.json`, chỉnh phần IPA, rồi **Lưu & Kiểm tra IPA**. Trong lúc bạn gõ, dòng chữ bên dưới cho biết có bao nhiêu câu sẽ phải đọc lại. [Bài 08](08-doc-tieng-viet.md#4-từ-điển-ipa-sửa-từ-đọc-sai) dạy cách viết IPA.

## 6. Tab Xuất bản

| Nút | Làm gì |
|---|---|
| **Tạo Metadata** | Sinh tiêu đề, mô tả, chapters, tags, bình luận ghim bằng quy tắc có sẵn, không cần AI |
| **Biên tập bằng LLM** | Mở khung tạo prompt và dán JSON, giống cách dịch thủ công |

Nhãn **Sinh tự động** hay **Biên tập LLM** cho biết bản đang hiển thị đến từ đâu. Chữ bạn sửa trực tiếp trong các ô ở tab này **không được lưu**. Hãy sao chép sang YouTube Studio ngay.

## 7. Phím tắt

| Phím | Tab Phòng thu | Tab Lời thoại & QC | Tab Dịch & IPA |
|---|---|---|---|
| `Ctrl+S` | Lưu cấu hình | Lưu câu đã sửa | Lưu bảng IPA |
| `Esc` | Đóng hộp thoại, thu gọn nhật ký | như bên trái | như bên trái |

## 8. Quy trình gợi ý

```
Dự án mới ► Tải và tạo prompt
      │
      ▼
Dịch & IPA ► Kiểm tra lời gốc (sửa tên riêng sai)
      │
      ▼
Sao chép prompt ► ChatGPT ► dán JSON ► Chỉ nhập JSON ► xem cảnh báo
      │
      ▼
Kiểm tra IPA các từ "Chú ý"
      │
      ▼
Phòng thu ► kiểm tra giọng đọc ► Chạy TTS & Xuất MP4
      │
      ▼
Lời thoại & QC ► lọc "Cần xem lại", "Đối chiếu dịch" ► sửa ► Lưu và xuất MP4
      │
      ▼
Nghe lại cả video ► Xuất bản
```

## Tự kiểm tra

1. Bạn chỉnh âm lượng nhạc cho video A rồi bấm Lưu. Điều gì xảy ra với một video mới tạo sau đó?
2. Khác nhau giữa bộ lọc "Cần xem lại" và "Đối chiếu dịch"?
3. Nút "Nghe thử 15s" bị mờ. Vì sao?
4. Bạn đổi ngữ điệu một câu rồi bấm Lưu sửa đổi, nhưng nghe MP4 vẫn như cũ. Vì sao?

<details><summary>Đáp án</summary>

1. Video mới dùng mức âm lượng vừa chỉnh, vì nút Lưu ghi cả vào `config.yaml`.
2. "Cần xem lại" là lỗi đo được trên âm thanh và thời gian. "Đối chiếu dịch" là nghi ngờ sai nội dung.
3. Chưa có giọng Việt hợp lệ: video chưa xuất lần nào, hoặc bạn đã sửa và cần xuất lại.
4. Lưu không tạo lại video. Phải bấm Lưu và xuất MP4.

</details>

Bài trước: [03. Video đầu tiên](03-video-dau-tien.md) · [Mục lục](README.md) · Bài sau: [05. Cơ chế pipeline](05-co-che-pipeline.md)
