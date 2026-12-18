import pytest

from dub.textnorm import apply_readings, count_syllables, normalize, read_int, read_number


@pytest.mark.parametrize("n, text", [
    (0, "không"), (5, "năm"), (10, "mười"), (14, "mười bốn"), (15, "mười lăm"), (21, "hai mươi mốt"),
    (24, "hai mươi tư"), (25, "hai mươi lăm"), (100, "một trăm"), (105, "một trăm linh năm"),
    (110, "một trăm mười"), (1000, "một nghìn"), (1005, "một nghìn không trăm linh năm"),
    (2024, "hai nghìn không trăm hai mươi tư"), (1_000_000, "một triệu"),
    (1_250_000, "một triệu hai trăm năm mươi nghìn"), (3_000_000_000, "ba tỷ"),
    (10**18, "một " + " ".join(["không"] * 18)),
    (-1234567890123456789, "âm một hai ba bốn năm sáu bảy tám chín không một hai ba bốn năm sáu bảy tám chín"),
])
def test_read_int(n, text):
    assert read_int(n) == text


@pytest.mark.parametrize("token, text", [
    ("3,5", "ba phẩy năm"), ("3.5", "ba phẩy năm"), ("1.000", "một nghìn"), ("10,000", "mười nghìn"),
    ("1.234,5", "một nghìn hai trăm ba mươi tư phẩy năm"), ("0,05", "không phẩy không năm"),
    ("007", "không không bảy"),
])
def test_read_number(token, text):
    assert read_number(token) == text


def test_normalize_units_and_currency():
    assert normalize("Giá $5 triệu") == "Giá năm triệu đô la"
    assert normalize("Tăng 50% trong 2 năm") == "Tăng năm mươi phần trăm trong hai năm"
    assert normalize("Card 8GB chạy 60fps") == "Card tám gi ga bai chạy sáu mươi khung hình trên giây"
    assert normalize("Từ 5-10 phút") == "Từ năm đến mười phút"
    assert normalize("Lúc 10:30 sáng") == "Lúc mười giờ ba mươi sáng"
    assert normalize("Đây là lần thứ 4") == "Đây là lần thứ tư"


def test_acronyms_and_readings():
    readings = [{"term": "Nvidia", "doc_la": "en vi đi a"}]
    assert normalize("GPU của Nvidia", readings) == "gi pi diu của en vi đi a"
    assert normalize("AI rất mạnh", acronyms=False) == "AI rất mạnh"
    assert apply_readings("dùng nvidia", readings) == "dùng en vi đi a"
    assert apply_readings("tác tử", [{"en":"agent", "vi":"tác tử", "doc_la":"ây giừn"}]) == "tác tử"
    # không thay một phần của từ khác
    assert apply_readings("Nvidiax", readings) == "Nvidiax"


def test_cleanup_and_lowercase():
    assert normalize('“Xin chào” (các bạn)!  ') == "Xin chào, các bạn!"
    assert normalize("Xin Chào", lowercase=True) == "xin chào"


def test_count_syllables():
    assert count_syllables("Xin chào các bạn, hôm nay trời đẹp.") == 8
    assert count_syllables(normalize("có 25 người")) == 5


def test_camel_case_file_extensions_and_upper_words():
    readings = [{"term": "agents", "doc_la": "ây giừn"}, {"term": "electron", "doc_la": "i lếch tron"},
                {"term": "main", "doc_la": "mên"}]
    # AGENTS.md không bị đánh vần từng chữ cái và đọc rõ đuôi .md
    out = normalize("file AGENTS.md và README.md", readings, lowercase=True)
    assert "ây giừn chấm em đi" in out
    assert "ây gi i en ti ét" not in out
    assert "chấm em đi" in out
    # Tách camelCase/PascalCase trước khi hạ chữ thường và áp dụng từ điển cho từ con
    assert normalize("thư mục ElectronMain và useEffect", readings, lowercase=True) == "thư mục i lếch tron mên và use effect"
    # Viết tắt thật sự (không nguyên âm hoặc <=4 chữ) vẫn đánh vần
    assert normalize("giao thức HTTPS và GPU") == "giao thức ếch ti ti pi ét và gi pi diu"


def test_normalize_bilingual_preserves_english_and_fixes_sea_g2p_quirks():
    from dub.textnorm import normalize_bilingual

    out = normalize_bilingual("Đội xAI tại SpaceX dùng Next.js, Node.js, AGENTS.md, useEffect và 3.000 pull request.")
    assert out == "Đội Ex AI tại Space ex dùng Next JS, Node JS, AGENTS.md, use Effect và ba nghìn pull request."


def test_sanitize_ipa_and_count_syllables_bilingual():
    from dub.textnorm import count_syllables_bilingual, sanitize_ipa

    assert sanitize_ipa("/ˈpaɪ.θɑːn/") == "ˈpaɪθɑːn"
    assert sanitize_ipa("[ˈdʒæŋgoʊ]") == "ˈdʒæŋɡoʊ"
    assert sanitize_ipa("ˈtɛnsər floʊ") == "ˈtɛnsɚ floʊ"
    assert sanitize_ipa("p'aɪ:r") == "p'aɪːɹ"
    # Từ tiếng Anh đa âm tiết & viết tắt được đếm sát thực tế (API=3, Application=4, Programming=3, Interface=3)
    n = count_syllables_bilingual("API viết tắt của Application Programming Interface.")
    assert 14 <= n <= 17
    assert count_syllables_bilingual("Xin chào các bạn, hôm nay trời đẹp.") == 8


def test_decimals_dates_decades_and_tech_alphanumeric_tokens():
    from dub.textnorm import normalize_bilingual

    assert read_number("0.005") == "không phẩy không không năm"
    assert read_number("0,005") == "không phẩy không không năm"
    assert read_number("0.125") == "không phẩy một hai năm"
    assert read_number("1.000") == "một nghìn"

    assert normalize_bilingual("Mô hình GPT-4o và Llama-3.1 chạy trên Web3") == (
        "Mô hình GPT bốn o và Llama ba phẩy một chạy trên Web ba"
    )
    assert normalize_bilingual("Thập niên 1990s dùng C++ và C# với CI/CD") == (
        "Thập niên một nghìn chín trăm chín mươi dùng C cộng cộng và C thăng với CI CD"
    )
    assert normalize_bilingual("Xuất file MP4 độ phân giải 4K và 3D ở phiên bản v3.5") == (
        "Xuất file MP bốn độ phân giải bốn ca và ba D ở phiên bản v ba phẩy năm"
    )
    assert normalize_bilingual("Công thức H2O, mạng 5G, ngày 2024-05-01, sai số 0.005 giây") == (
        "Công thức H hai O, mạng năm G, ngày một tháng năm năm hai nghìn không trăm hai mươi tư, "
        "sai số không phẩy không không năm giây"
    )


def test_normalize_bilingual_allcaps_dotfiles_and_broken_extensions():
    from dub.textnorm import normalize_bilingual

    # Từ tiếng Anh viết HOA toàn bộ đứng độc lập (AGENTS, README, CLAUDE) hạ chữ thường để sea-g2p không đánh vần Việt
    out = normalize_bilingual("Mở file AGENTS chấm md, tệp README và AGENTS.md qua HTTPS và OAuth.")
    assert "agents chấm md" in out
    assert "readme" in out
    assert "AGENTS.md" in out
    assert "HTTPS" in out
    assert "oauth" in out

    # Đuôi tệp hay bị sea-g2p biến dấu chấm thành dấu phẩy/chấm hết câu (.tsx, .css, .env, .sql) được chuyển sang 'dot ...'
    ext_out = normalize_bilingual("Sửa index.tsx, style.css, schema.sql và tệp .env trong dự án.")
    assert "index dot tsx" in ext_out
    assert "style dot css" in ext_out
    assert "schema dot sql" in ext_out
    assert "dot env" in ext_out


def test_sanitize_ipa_oov_and_oxford_detection():
    from dub.textnorm import ipa_skeleton, is_native_english_ipa, looks_like_oxford_ipa, sanitize_ipa

    # ɝ là ký tự OOV trong tokenizer VieNeu -> phải đổi sang ɜː; bỏ tie-bar, đổi ɫ/ɒ
    assert sanitize_ipa("ˈsɝvɚ") == "ˈsɜːvɚ"
    assert sanitize_ipa("ˈtɝmɪnəl") == "ˈtɜːmɪnəl"
    assert sanitize_ipa("t͡ʃɛk d͡ʒɒɫ") == "tʃɛk dʒɑːl"

    # Nhận diện IPA tiếng Anh gốc của sea-g2p vs bị Việt hóa (có thanh điệu 2/3/4/5/6 hoặc ɜ không ː)
    assert is_native_english_ipa("sˈɜːvɚ") is True
    assert is_native_english_ipa("fˈaɪl") is True
    assert is_native_english_ipa("pˈiɜp") is False          # pip bị sắc hóa thành píp
    assert is_native_english_ipa("ɹˈæbɪt mˈəː2 kwj") is False
    assert is_native_english_ipa("sˈe lˈəː2 ˈi") is False

    # Nhận diện IPA Oxford (trọng âm trước phụ âm / thiếu trọng âm) vs espeak chuẩn (trọng âm trước nguyên âm)
    assert looks_like_oxford_ipa("ˈsɜːvɚ") is True
    assert looks_like_oxford_ipa("kənˈsuːm") is True
    assert looks_like_oxford_ipa("faɪl") is True
    assert looks_like_oxford_ipa("ˌsiː ɛl ˈaɪ") is True
    assert looks_like_oxford_ipa("sˈɜːvɚ") is False
    assert looks_like_oxford_ipa("fˈaɪl") is False
    assert looks_like_oxford_ipa("sˌiːˈɛlˈaɪ") is False
    assert looks_like_oxford_ipa("ɡɹˈɑːk bˈɑːt") is False

    # So sánh khung đồng âm: server Oxford == server espeak, nhưng Vite sửa (vˈiːt) != Vite gốc (vˈaɪt)
    assert ipa_skeleton("ˈsɝvɚ") == ipa_skeleton("sˈɜːvɚ")
    assert ipa_skeleton("ˈtɝmɪnəl") == ipa_skeleton("tˈɜːmɪnəl")
    assert ipa_skeleton("ˌsiː ɛl ˈaɪ") == ipa_skeleton("sˌiːˈɛlˈaɪ")
    assert ipa_skeleton("ˈviːt") != ipa_skeleton("vˈaɪt")
