# Bài 10. Kiểm soát chất lượng

Bài trước: [09. Căn thời gian](09-can-thoi-gian.md) · [Mục lục](README.md) · Bài sau: [11. Trộn âm, phụ đề và xuất MP4](11-tron-va-xuat-mp4.md)

Học xong bài này, bạn đọc được báo cáo QC, biết câu nào đáng sửa trước, và biết điều gì QC không phát hiện được. Code: [`dub/qc.py`](../../dub/qc.py).

## 1. Ba lớp kiểm tra

Chất lượng được kiểm tra ở ba thời điểm, mỗi lớp nhìn một khía cạnh khác nhau:

| Lớp | Lúc nào | Nhìn cái gì | Kết quả ở đâu |
|---|---|---|---|
| Kiểm tra bản dịch | Khi nhập bản dịch | Định dạng, văn phong, độ dài, nội dung | Màn hình, web, `fix_length.txt` |
| Kiểm tra giọng đọc | Sau khi đọc | Đọc vấp, im lặng, nuốt chữ | `tts/index.json` |
| QC tổng | Sau khi căn giờ | Thời gian, tốc độ, và tổng hợp lỗi đọc | `qc_report.json` |

Bài này nói về lớp thứ ba. Hai lớp đầu ở [bài 07](07-dich-thuat.md) và [bài 08](08-doc-tieng-viet.md).

## 2. Các chỉ số

Một câu **đạt** khi không vi phạm điều nào:

| Chỉ số | Ngưỡng | Chữ hiện trong báo cáo |
|---|---|---|
| Chồng lấn | 0 ms | `chồng lấn 40ms` |
| Tốc độ | 0,90 đến 1,15 | `tốc độ x1.27 ngoài [0.90, 1.15]` |
| Lệch bắt đầu ở mốc cố định | 200 ms | `lệch bắt đầu 234ms > 200ms` |
| Mượn giờ ở câu thường | 1200 ms | `mượn quá giới hạn …` |
| Kết thúc trễ ở cuối khối | 300 ms | `lệch kết thúc +542ms > 300ms` |
| Im lặng dư | 500 ms, câu dài được tới 900 ms | `im lặng dư thừa 612ms > 500ms` |
| CER | 0,35 | `CER 0.41 > 0.35` |
| Ngập ngừng giữa câu | 1,2 giây | `ngập ngừng giữa câu …` |

Câu cố định bị xét chặt hơn câu thường, vì người xem dễ nhận ra lệch ở đó.

### "Im lặng dư" tính thế nào

Đây là chỉ số dễ hiểu lầm nhất. Nó **không phải** mọi khoảng lặng. Nó chỉ tính phần lặng **nhiều hơn** video gốc, do giọng Việt đọc xong quá sớm.

Ví dụ câu 3 của bài 09: giọng Việt kết thúc ở giây 10,188, câu sau bắt đầu ở 12,5. Khoảng lặng thật là 2,312 giây. Video gốc ở chỗ đó cũng lặng 1,7 giây (10,8 đến 12,5). Phần dư là 612 ms.

Nếu câu gốc vốn có khoảng lặng ở đuôi, phần trùng với khoảng lặng đó cũng được trừ đi. Giá trị trước khi trừ nằm ở `raw_excess_silence_ms`.

## 3. Đọc báo cáo

```powershell
.venv\Scripts\python -m dub qc-report "<id>" --all
```

Kết quả thật khi chấm ví dụ 4 câu của bài 09:

```
QC tự động: đạt 2/4 câu (50.0%) | chồng lấn: 0 | ngoài tốc độ chuẩn: 1 | lệch mốc anchor max: 0ms | mượn thời gian: 2 câu | im lặng dư max: 612ms.
Các câu gắn cờ kiểm tra thủ công (2 câu):
  - câu 3 (R=0.70, x0.90): im lặng dư thừa 612ms > 500ms
  - câu 4 (R=1.40, x1.27): tốc độ x1.27 ngoài [0.90, 1.15]
```

Cách chẩn đoán từ một dòng:

| Nhìn thấy | Nguyên nhân gốc | Hướng sửa |
|---|---|---|
| R thấp, im lặng dư | Bản dịch quá ngắn | Dịch đầy đủ hơn |
| R cao, tốc độ vượt trần | Bản dịch quá dài | Dịch gọn hơn |
| R rất cao (trên 2) và câu gốc cực ngắn | Có thể Whisper bịa lời | Nghe video gốc ở đoạn đó |
| CER cao | Đọc vấp, hoặc tên riêng lạ | Nghe, thêm IPA, đọc lại |
| Lệch bắt đầu ở mốc | Câu trước tràn sang | Sửa câu **trước** nó |

Để bộ căn giờ xử lý nhịp và tốc độ trước. Chỉ viết lại khi vấn đề còn lại liên quan đến lời.

## 4. QC 100% không có nghĩa là hoàn hảo

QC chỉ biết những gì nó đo. Các vấn đề sau **lọt qua** QC:

| Vấn đề | Vì sao lọt | Cách phát hiện |
|---|---|---|
| Kéo chậm 0,90 lần ở nhiều câu | 0,90 vẫn nằm trong dải cho phép | Nhìn cột `×0.9`, nghe thử |
| Giọng đọc lặp một cụm từ trong câu dài | CER tính trên cả câu nên vẫn thấp | Nghe, hoặc so `text` với `heard` |
| Từ tiếng Anh đọc sai nhẹ | Whisper vẫn đoán ra từ đó | `audit-terms --preview` |
| Dịch sai nghĩa, văn cứng | QC không hiểu nội dung | Đọc lại bản dịch |
| Giọng không hợp diễn giả | Chỉ là cảnh báo riêng | Web, tab Phòng thu |
| Nhạc nền còn sót giọng gốc | Không được đo | Nghe `nhac_nen.m4a` |

Đối chiếu nội dung được báo **tách riêng**, ở mục `fidelity_issues`. Nó không làm giảm tỷ lệ đạt.

## 5. Vòng sửa câu trượt QC

Lượt ③ là tùy chọn. Có thể sửa tay hoặc nhập thêm các ID đã xác nhận sai nghĩa, thiếu tự nhiên hay sai phát âm.

**Bước 1. Xuất prompt** cho các câu cần biên tập sau căn giờ.

```powershell
.venv\Scripts\python -m dub fix-qc "<id>" --clip
```

Mỗi câu được kèm lý do trượt, thời lượng thật, khung mục tiêu, và câu trước, câu sau để giữ mạch. Hệ thống tự chọn yêu cầu:

| `action` | Khi nào |
|---|---|
| `expand` | Còn dư lặng và thực sự thiếu thời lượng nói |
| `shorten` | Câu gây vượt tốc độ hoặc quá dài ở cuối cụm |
| `rewrite_pronounce` | CER cao hoặc ngập ngừng. Kèm câu Whisper nghe được |
| `correct_content` | Người nghe xác nhận sai nghĩa |
| `naturalize` | Người nghe xác nhận lời thoại chưa tự nhiên |

**Bước 2.** Dán vào ChatGPT hoặc Claude. Giữ nguyên `request_id` và lưu phản hồi vào `work/<id>/manual/qc_fix_reply.txt`. Mỗi dòng có thể có nhiều lỗi trong `actions`.

**Bước 3. Áp dụng và xuất lại:**

```powershell
.venv\Scripts\python -m dub fix-qc "<id>" --apply --run
```

**Bước 4.** Nếu còn câu cần sửa, chương trình dừng trước khi trộn. Có thể bỏ qua bằng lệnh `python -m dub "<id>"`.

Sau khi áp dụng, hệ thống nhớ câu nào đã sửa. Nếu bạn xuất prompt lần nữa trước khi đọc lại, những câu đó không bị đưa vào lần hai.

## 6. Chọn câu để sửa trước

Bạn không cần sửa hết. Thứ tự nên theo:

1. **Sai nội dung.** Người xem hiểu sai thì mọi thứ khác vô nghĩa.
2. **Câu bịa.** Lời mà diễn giả không nói.
3. **Lặp từ, vấp.** Nghe là biết máy đọc.
4. **Tua nhanh trên 1,15 lần.** Rất dễ nhận ra.
5. **Im lặng dài** ở chỗ hình ảnh vẫn đang diễn ra.
6. **Kéo chậm.** Chỉ sửa nếu nghe thấy khó chịu.

Đo ngày 18/12/2026 trên 10 video, 937 câu: 71 câu trượt QC, trong đó 63 câu là im lặng dư. Vậy nếu phải chọn một thói quen để tập, hãy tập **dịch đủ dài** cho diễn giả nói chậm.

## 7. Khi nào cần tính lại báo cáo

`qc-report` chỉ đọc báo cáo đã lưu. Nếu dự án được tạo bằng phiên bản cũ hơn, báo cáo có thể thiếu mục mới. Tính lại từ dữ liệu hiện có:

```powershell
.venv\Scripts\python -m dub qc-report "<id>" --recompute
```

Lệnh này không đọc lại và không xuất lại video.

## Tự kiểm tra

1. Câu có R = 0,72, tốc độ 0,90, im lặng dư 700 ms. Nên sửa thế nào?
2. Giọng Việt xong sớm 2 giây, nhưng video gốc ở đó cũng im 2 giây. QC có báo im lặng dư không?
3. Câu 20 báo "lệch bắt đầu 350ms". Nên xem câu nào?
4. Tỷ lệ đạt là 100% nhưng mục "Đối chiếu dịch" có 4 câu. Có mâu thuẫn không?

<details><summary>Đáp án</summary>

1. Bản dịch quá ngắn. Diễn đạt đầy đủ hơn. Đã kéo chậm hết mức mà vẫn thừa, nên chỉnh tốc độ không giúp được.
2. Không. Chỉ phần nhiều hơn video gốc mới bị tính.
3. Câu 19. Nó tràn giờ nên đẩy câu 20 trễ.
4. Không. Đối chiếu nội dung được tính riêng, không ảnh hưởng tỷ lệ đạt.

</details>

Bài trước: [09. Căn thời gian](09-can-thoi-gian.md) · [Mục lục](README.md) · Bài sau: [11. Trộn âm, phụ đề và xuất MP4](11-tron-va-xuat-mp4.md)
