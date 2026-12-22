# VietDub · Quy tắc làm việc của AI

Áp dụng cho toàn bộ kho mã. Dùng tiếng Việt có dấu và UTF-8 cho giao diện, thông báo, prompt và tài liệu. Chủ động duy trì ngữ cảnh theo quy trình dưới đây, không chờ người dùng nhắc.

## Khi bắt đầu phiên hoặc tiếp tục sau gián đoạn

1. Đọc [HANDOFF.md](HANDOFF.md) để biết mục tiêu, điểm dừng, thay đổi có sẵn và việc còn mở. Đọc [PROJECT.md](PROJECT.md) để định vị mã, sau đó [DECISIONS.md](DECISIONS.md) để hiểu lý do và giới hạn của các lựa chọn hiện hành.
2. Chạy `git status --short --branch` và `git log -1 --oneline`. So với mốc bàn giao, xem cả thay đổi đã đưa vào vùng chờ, chưa đưa vào vùng chờ và tệp chưa được Git theo dõi liên quan đến nhiệm vụ. Không hoàn tác hoặc nhận là mình đã làm các sửa đổi có sẵn.
3. Đối chiếu yêu cầu mới nhất với mã, cấu hình và kiểm thử liên quan. Nếu tài liệu lệch với hành vi thực tế, xác minh đó là tài liệu cũ hay lỗi cần sửa. Ghi rõ điều chưa chắc chắn. Không yêu cầu người dùng kể lại thông tin đã có.
4. Nếu người dùng yêu cầu tiếp tục, làm từ bước còn dang dở đã xác minh. Yêu cầu mới được ưu tiên. Gợi ý trong bàn giao không tự cấp quyền sửa dữ liệu, mở rộng phạm vi hoặc phát hành.

## Khi hoàn thành hoặc phải dừng

Trước khi trả lời cuối, tự cập nhật đúng tệp theo bảng. Với nhiệm vụ dài, ghi lại mốc có thể tiếp tục sau mỗi phần quan trọng, kể cả khi bị chặn. Tôn trọng yêu cầu chỉ đọc hoặc giới hạn phạm vi ghi của người dùng.

| Tệp | Khi nào ghi | Cách ghi |
| --- | --- | --- |
| [PROJECT.md](PROJECT.md) | Kiến trúc, luồng xử lý, giao diện giữa các thành phần, cấu hình hoặc dữ liệu lâu dài thay đổi | Sửa trực tiếp phần liên quan để mô tả hệ thống hiện tại. |
| [DECISIONS.md](DECISIONS.md) | Chọn hoặc thay đổi một phương án kỹ thuật có ảnh hưởng lâu dài | Thêm mục có mã kế tiếp, ngày, căn cứ, lý do và hệ quả. Nếu đổi lựa chọn, liên kết hai mục và đánh dấu mục cũ đã được thay thế. |
| [HANDOFF.md](HANDOFF.md) | Sau mỗi nhiệm vụ quan trọng, kể cả điều tra có kết luận hữu ích hoặc việc đang dở | Ghi sau cùng. Thay phần trạng thái đã cũ, giữ việc còn mở và bối cảnh cần thiết của thay đổi có sẵn. |
| `AGENTS.md` | Rất hiếm, khi quy tắc làm việc chung thay đổi | Giữ hướng dẫn điều phối ngắn, chuyển chi tiết kỹ thuật và tiến độ sang đúng tệp trên. |

Một thay đổi mã, cấu hình, kiểm thử hoặc tài liệu ảnh hưởng phiên sau là nhiệm vụ quan trọng. Câu hỏi đơn giản, lần đọc lại và chính việc cập nhật bàn giao không tạo thêm vòng ghi. Không biến đề xuất chưa chốt thành quyết định.

**Bàn giao đủ dùng** gồm ngày, nhánh và mốc Git đã đối chiếu, mục tiêu, kết quả và tệp liên quan, lệnh kiểm tra cùng kết quả thực tế, phần chưa kiểm tra, trở ngại và bước tiếp theo cụ thể. Nếu đã xong, ghi rõ không còn việc được giao. Giữ gọn trong khoảng một màn hình, tránh chép nhật ký, lời thoại, dữ liệu cá nhân hoặc bí mật. Lịch sử chi tiết nằm trong Git.

Đọc lại phần vừa sửa, kiểm tra liên kết và `git status`, kể cả tệp mới. Nếu tệp ngữ cảnh bị thiếu, kiểm tra Git và các thay đổi của người dùng trước khi phục hồi từ bằng chứng sẵn có. Nếu không thể ghi, báo rõ nội dung cần bàn giao trong phản hồi cuối.

## Khi sửa VietDub

- Giữ luồng thủ công, ba tab Studio, một giọng VieNeu v3 Turbo và cấu hình theo video. Giữ quy tắc dịch, điều kiện dừng QC, cách căn WAV và mức âm lượng trừ khi yêu cầu liên quan trực tiếp. Đổi tên nút hoặc luồng thao tác thì cập nhật cả [README](README.md) và [sổ tay](so-tay.md).
- Thử bằng `tmp_path` hoặc `work_dir` riêng. Trước khi chủ động chia lại câu hay xóa dự án, sao lưu lời gốc, bản dịch, IPA và trạng thái duyệt ở nơi còn giữ được sau thao tác. Không đưa `work/`, mô hình, môi trường ảo hay bí mật vào Git.
- Giữ `utils.work_lock` khi ghi dự án, ghi JSON nguyên tử bằng `utils.write_json`. Giữ kiểm tra đường dẫn, danh sách media được phép và chặn nguồn Web bắt đầu bằng `-`. Bảo vệ bản nháp và dữ liệu chỉnh tay khi nâng cấp hoặc đổi dự án.
- Khi đổi phụ thuộc, kiểm tra `Stage.inputs`, `outputs`, `fingerprint`, khóa từng câu và `sync.render_state`. Giữ `validate_timeline` trước khi dùng lại hoặc trộn. Không báo đã xuất chỉ dựa vào mã thoát 0.

## Kiểm tra trước khi bàn giao

Dùng môi trường hiện có từ gốc kho mã trên Windows. Xem [PROJECT.md](PROJECT.md) để chọn nhóm kiểm thử. Chạy toàn bộ khi sửa nhiều khâu.

```powershell
$env:PYTHONUTF8 = "1"
$py = ".\.venv\Scripts\python.exe"
& $py -m dub --help
& $py -m dub check
& $py -m pytest -q
```

- **Studio** kiểm tra màn hình hẹp và rộng, chưa dịch, đã dịch chưa có QC, chờ biên tập, đã xuất có hoặc không có cảnh báo và bản xuất cũ. Thử giữ nháp khi đổi tab, đổi video và lưu từ hai cửa sổ.
- **SRT** tạo tệp tạm, so đủ ba bản về toàn văn, thứ tự, mốc đầu cuối, thời lượng, chồng lấn, số dòng và cụm từ ở ranh giới khung.
- **Âm thanh** khi có nguồn và mô hình phù hợp, nghe cùng đoạn trước và sau sửa, cả câu kề, nền và phụ đề. Nếu chỉ kiểm thử tự động, báo rõ phạm vi đó.
