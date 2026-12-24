# VietDub · Rà soát đề xuất chất lượng đợt 5–7

**23/12/2026 · `main` tại `6c34ce1` · Đề xuất để lựa chọn, chưa chốt triển khai.**

Nên bắt đầu bằng **đối chiếu nghĩa ở đợt 6**. Ba lỗi chính của đợt 5 đã có bản sửa và kiểm thử. Hai trong ba ví dụ đảo nghĩa nêu ngày 22/12 vẫn lọt qua bộ rà dịch. Việc phục hồi nháp sau khi đóng trang là một cải tiến riêng, có thể làm độc lập.

Phạm vi lấy từ đề xuất trong phiên rà soát VietDub ngày 22/12 sau [đợt 4](ket-qua-chat-luong-dot-4.md). Bàn giao tại `322c4b8` ghi các lỗi, chưa có kế hoạch chi tiết cho ba đợt. Các số thứ tự dưới đây là mức ưu tiên mới. Mã mẫu SO chỉ video biểu đồ điểm số, KT là hướng dẫn Docker, HT là hội thoại và NH là đoạn mở đầu có nhạc.

## Thứ tự triển khai đề nghị

| Ưu tiên | Phạm vi | Căn cứ và bước đầu tiên |
| --- | --- | --- |
| 1 | Đợt 6 · Phủ định, điều kiện, số và thời lượng | Lỗi có thể đảo nghĩa trong bản xuất. Viết các cặp kiểm thử đúng và sai bên dưới. Xử lý phủ định trước, sau đó đến số liệu gắn với từng vế. |
| 2 | Mở rộng đợt 5 · Nháp sau khi tải lại hoặc đóng trang | Chrome mất phần chưa lưu khi mở lại trang. Tách bản nháp khỏi dữ liệu đã duyệt, cho chọn khôi phục hoặc bỏ. |
| 3 | Đợt 7 · Ngắt cụm và thời gian đọc song ngữ | Đã có bộ đo và 15 SRT đối chứng. Thử đồng thời chỗ ngắt và mốc chuyển của cả hai tiếng, bắt đầu với mẫu SO. |
| 4 | Đợt 7 · Đối chiếu lời với hình | Dùng mốc nguồn, độ lệch có dấu và cảnh để đưa người biên tập tới đoạn cần xem. Thử trên dãy số SO và đoạn chuyển cảnh KT. |
| 5 | Đợt 6 · Phát âm thuật ngữ | Thu thập mẫu nghe có đánh giá của người nghe trước khi tự động gợi ý lỗi âm cuối. IPA đúng chưa chứng minh cách đọc đúng. |
| 6 | Đợt 7 · Chi phí làm nóng CUDA khi đặt seed | Chỉ ảnh hưởng một cấu hình tùy chọn. Đo thời gian và tính lặp lại trên GPU trước khi thay đổi đường tạo giọng. |

**Bổ sung mẫu đối chứng ngay từ đầu** song song với các thay đổi trên. Mẫu HT hiện là hội thoại tổng hợp, NH chủ yếu có nhạc trước lời. Cần thêm hội thoại tự nhiên và nhạc phủ liên tục trong lúc có lời. Ghi mốc, giọng, thiết bị, seed, cấu hình và nhận xét nghe theo từng đoạn. Giữ video và âm thanh ngoài Git. Dùng bộ mẫu này trước khi kết luận về phát âm, nhịp hoặc mức nền.

## Đợt 5 · Những gì đã được bảo vệ

| Đề xuất gốc | Đối chiếu mã và kiểm thử |
| --- | --- |
| Giữ nháp khi chuyển video | `6ee51e5` sửa [selectProject và mergeDrafts](../dub/web_ui.html). Kiểm tra nháp sau khi nhận đúng phản hồi và trước khi thay dự án. [Kiểm thử Chrome](../tests/test_studio_browser.py) bao gồm gõ trong lúc chờ, phản hồi cũ và hai cửa sổ cùng sửa. |
| Phục hồi nếu lưu lời, IPA hoặc lịch sử bị lỗi | `6ee51e5` dùng [edit_history.writing](../dub/edit_history.py) và [nhật ký giới hạn ở tệp biên tập](../dub/translation_transaction.py). [Kiểm thử lỗi ghi](../tests/test_editor_tools.py) đối chiếu cả lời đọc riêng, SRT nháp và trạng thái dựng. |
| Tách khóa WAV theo bộ tạo, thiết bị và độ chính xác | `abedbbc` đưa [voice_runtime](../dub/tts.py) vào chữ ký câu, [dấu vân tay TTS](../dub/cli.py) và [nghe thử](../dub/preview.py). Có [kiểm thử đổi bộ tạo](../tests/test_voice_seed.py) và [dựng lại một lần](../tests/test_export_state.py). Khóa cũ có thể yêu cầu tạo lại WAV khi dựng. |

**Phần còn thiếu ở Studio.** Trên dự án tạm ở 390 và 1366 px, gõ lời Việt, đổi tab rồi quay lại vẫn thấy nháp. Điều hướng lại cùng URL và mở đúng video làm mất phần vừa gõ ở cả hai kích thước, không có hộp thoại. Bản đã lưu trên đĩa vẫn nguyên. Thử nghiệm này kiểm tra việc mở lại trang, chưa mô phỏng trình duyệt bị dừng đột ngột.

Nên thử lưu cục bộ lời, ngữ điệu, cụm nhấn và IPA theo dự án, nguồn và phiên sửa. Đối chiếu `source_revision`, `translation_revision`, `ipa_revision` trước khi phục hồi. Khi hai cửa sổ cùng sửa hoặc nguồn đổi, giữ được phần gõ để người dùng chọn. Xóa đúng nháp khi lưu thành công hoặc chủ động bỏ. Kiểm tra cả khi trình duyệt từ chối lưu. Phục hồi không tự ghi dự án, chạy TTS hay thay bản xuất.

## Đợt 6 · Những lỗi còn tái hiện

Đã chạy [fidelity.check](../dub/fidelity.py) và [validate_translation](../dub/translate.py) trên 17 cặp câu tự tạo, kiểm tra thêm đầu vào giọng bằng [tts.speech_input](../dub/tts.py) và [textnorm](../dub/textnorm.py). Đây là các tình huống chọn có chủ đích, không dùng để ước tính tỷ lệ lỗi trên video khác.

| Nội dung thử | Kết quả tại `6c34ce1` |
| --- | --- |
| “You can log in.” → “Bạn đăng nhập không được.” | Bỏ sót. Đổi thành “Bạn không đăng nhập được.” thì có cảnh báo. |
| “It is safe.” → “Điều này không hề an toàn.” | Đã cảnh báo đúng sau `abedbbc`. |
| “You can log in without a password.” → “Bạn không đăng nhập được nếu không có mật khẩu.” | Bỏ sót. Câu đúng “Không cần mật khẩu vẫn đăng nhập được.” cũng không bị cảnh báo. |
| Cho phép đăng nhập, cấm chỉnh sửa → cấm đăng nhập, cho phép chỉnh sửa | Bỏ sót dù hai hành động đều bị đảo nghĩa. |
| A mất 5 ms, B mất 10 ms → A mất 10 ms, B mất 5 ms | Bỏ sót. Đảo thứ tự trình bày nhưng giữ đúng giá trị từng đối tượng cũng không bị cảnh báo. |
| Một giờ ba mươi phút và một phút ba mươi giây → “Video dài 01:30, clip dài 01:30.” | Đầu vào TTS đọc cả hai theo phút–giây. Bộ rà đưa bốn gợi ý đơn vị. Một mốc riêng “Thời lượng 01:30” với nguồn chỉ giờ–phút được đọc đúng. |
| “July 24, 2026.” → “Ngày 24/7/2026.” | Đã nhận đúng ngày. |
| Mẫu NH 1, ghép lại lời từ ba khung song ngữ đầu | “at May” và “If we look at” vẫn gây hai gợi ý dễ báo nhầm về mức độ chắc chắn và điều kiện. |

**Cách triển khai và kiểm tra**

1. Trong `_check_polarity`, một từ như `without` đang khiến phần kiểm tra phủ định thêm dừng trên cả câu. Xét theo hành động và vế rõ nghĩa, kể cả “đăng nhập không được”. Giữ các đối chứng “Bạn đăng nhập được không?”, “không cần mật khẩu”, phủ định đúng ở vế khác và giá trị `None`.
2. `check` đối chiếu số và đơn vị theo số lần xuất hiện. Thử ghép theo đối tượng khi có căn cứ rõ ràng. `_localize_duration` bỏ qua nhiều mốc, sau đó `_read_pairs` có thể mặc định đọc phút–giây. Nếu mơ hồ, gợi ý viết rõ đơn vị. Giữ nguyên số phía Việt và chữ trên phụ đề. Thêm kiểm thử vào [nhóm dịch và cách đọc](../tests/test_translation_quality.py), thử cả câu đảo thứ tự nhưng đúng nghĩa.
3. Giữ gợi ý tách khỏi điều kiện dừng QC và danh sách mặc định của prompt ③. Đối chiếu lời đọc hiệu lực, nghe thử, khóa WAV từng câu và `sync.render_state` nếu đổi chuẩn hóa. Chỉ thay gợi ý thì không làm mới WAV.

**Phát âm.** [audit_terms và Whisper](../dub/tts.py) kiểm tra chữ, IPA và sai khác nhận dạng toàn câu. [Rà giọng](../dub/voice_review.py) đo cả 25 ms cuối WAV. Cả hai chưa xác định phụ âm cuối của một từ giữa câu. Dùng `eval` ở SO 1 theo [nhận xét nghe đợt 4](ket-qua-chat-luong-dot-4.md), thêm đối chứng đọc rõ cùng từ giữa và cuối câu. Nghe câu đã căn và câu kề, ghi nhận báo nhầm và bỏ sót trước khi thêm gợi ý. Tận dụng mục **Sai phát âm** để người nghe xác nhận.

## Đợt 7 · Phụ đề, hình ảnh và hiệu năng

### Độ dài cụm và thời gian hiển thị

Đếm lại 15 SRT đã lưu tại `build/doi-chieu-dot-4/sau/` cho kết quả khớp [báo cáo đợt 4](ket-qua-chat-luong-dot-4.md). Trong 2.204 khung của ba bản, có **307/1.032 khung song ngữ** vượt 20 ký tự/giây ở ít nhất một tiếng, 13 khung vượt 42 ký tự một dòng và 9 khung dưới 1,2 giây. Đây là các nhóm có thể giao nhau.

Gộp các khung song ngữ có mốc cuối bằng đúng mốc đầu khung sau. Có 188 nhóm chứa khung đọc nhanh. Ở mốc 20 ký tự/giây, mỗi ký tự cần 50 ms. Với mỗi khung, lấy thời gian cần cho dòng dài hơn, tối thiểu 1.200 ms khi chia câu, rồi cộng trong nhóm.

| Kết quả tính với mốc ngoài và số khung cố định | Nhóm | Khung nhanh hiện tại | Hướng thử |
| --- | ---: | ---: | --- |
| Đủ tổng thời gian nếu giữ các phần chữ hiện tại | 89 | 110 | Thử dời mốc chuyển bên trong trước. |
| Mỗi tiếng riêng lẻ có thể đủ thời gian, các phần hiện tại dùng chung mốc thì thiếu | 22 | 39 | Thử đổi cả chỗ ngắt và mốc chuyển. |
| Chỉ riêng tổng chữ của một tiếng đã cần nhiều thời gian hơn cả nhóm | 77 | 158 | Giữ đủ chữ, gợi ý biên tập. Chỉ dời mốc bên trong không giải quyết được cả nhóm. |

SRT không có ID câu và mốc hết lời. Cần đối chiếu hai thông tin đó trước khi đổi mốc. Các con số trên dùng để chọn mẫu thử, chưa cho biết bao nhiêu khung sẽ cải thiện khi xem thực tế.

[Bộ chia](../dub/subtitles.py) tối ưu chỗ ngắt từng tiếng rồi tính mốc chung theo phần Việt. [Bộ xem trước](../dub/preview.py) đo tốc độ sau khi chia. Thử riêng SO 1–6 bằng cách ghép lại chữ từ SRT và lấy thời lượng đã căn trong `ket-qua.json`. [Bộ ghi SRT](../dub/mix.py) hiện tại tái tạo đúng cả ba bản về chữ, dòng và mốc, lần lượt 7, 9 và 6 khung Việt, song ngữ và Anh.

| Thử trên SO, không sửa mã nguồn | Chỗ ngắt song ngữ | Dòng Anh khung đầu | Khung nhanh trong 9 khung |
| --- | --- | ---: | ---: |
| Hiện tại | Tách “cửa hàng” và “hill climbing” | 17,3 ký tự/giây | 0 |
| Thêm hai cụm vào `_PAIRS` trong bộ nhớ | Giữ cả hai, mốc đầu chuyển ở 2,105 s | 21,6 ký tự/giây | 1 |
| Thử dời riêng mốc chuyển trên tới 2,300 s | Giữ cả hai, giữ mốc ngoài | 19,4 ký tự/giây | 0 |

Mốc 2,300 s chỉ minh họa một phương án khả thi về chữ và thời gian. Cần xem cùng hình và giọng. Khi chọn phương án, kiểm tra cả hai tiếng, ưu tiên giữ trọn cụm khi còn đủ chỗ, giữ nguyên toàn văn, thứ tự, mốc ngoài và giới hạn thời gian nói. So lại 15 SRT, số khung ngắn, dòng dài, chồng lấn và các cụm ở ranh giới. Nếu đổi cách chia, tăng `LAYOUT_VERSION` và [kiểm tra chỉ làm mới mix](../tests/test_subtitles_split.py) khi các đầu vào khác còn hợp lệ.

### Đối chiếu hình và lời

[Timeline](../dub/timeline.py) đã ghim chuyển cảnh. [QC](../dub/qc.py) phân biệt mốc ghim với mượn nhịp trong cụm. Studio lọc **Mượn nhịp** từ 80 ms theo trị tuyệt đối. SO 3–5 bắt đầu muộn 136, 454 và 713 ms so với lời nguồn, đều trong giới hạn 1.200 ms của câu nội khối. Những số đó chưa cho biết khi nào con số xuất hiện trên hình.

Thử gợi ý **xem lại hình** cho dãy số có độ trễ tăng, kèm mốc nguồn, mốc đọc và đoạn xem cả câu kề. Đối chiếu với mốc xuất hiện thực trên hình, ví dụ SO 3–5, KT 58 và 67. Phân biệt đọc sớm, đọc muộn và nghỉ có chủ ý. Bỏ qua timeline cũ, giữ `validate_timeline`, không tự kéo giọng hoặc siết QC.

### Chi phí TTS

[VieNeuEngine._infer_batch](../dub/tts.py) có thể gọi suy diễn hai lần cho một câu khi đặt seed, dùng PyTorch và có CUDA. [Cấu hình chung](../config.advanced.yaml) không đặt seed. [Đợt 3](ket-qua-chat-luong-dot-3.md) từng ghi nhận mẫu đầu khác dù cùng độ dài. Đo thời gian khởi động, đọc tiếp và dựng lại một câu trước khi tối ưu. So cùng seed, đổi thứ tự, kích thước lô, nhiệt độ, nghe thử và lượt đọc lại sau QC trên GPU thật. Kiểm tra [khóa WAV và seed](../tests/test_voice_seed.py) cùng [trạng thái xuất](../tests/test_export_state.py). Chưa có số đo để khuyến nghị bỏ bước làm nóng.

## Phạm vi xác minh

Trên Windows với Python 3.11.9 trong `.venv`, `PYTHONUTF8=1` và `PYTHONPATH` trỏ tới `build/test-browser-deps`, các lệnh `-m dub --help`, `-m dub check` thành công. `-m pytest -q --tb=short` đạt **721/721** trong 169,70 giây. Các phép thử bổ sung chạy riêng, không nằm trong 721 kiểm thử. Không dựng lại dự án người dùng, không nghe lại WAV, xem lại cảnh hay đo GPU trong lần rà soát này. Các nhận xét nghe và hình kế thừa báo cáo đợt 3–4.
