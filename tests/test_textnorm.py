import pytest

from dub.textnorm import (
    count_syllables_bilingual,
    normalize_bilingual,
    read_int,
    read_number,
)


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
    assert normalize_bilingual("Giá $5 triệu") == "Giá năm triệu đô la"
    assert normalize_bilingual("Tăng 50% trong 2 năm") == "Tăng năm mươi phần trăm trong hai năm"
    assert normalize_bilingual("Card 8GB chạy 60fps") == "Card tám gi ga bai chạy sáu mươi khung hình trên giây"
    assert normalize_bilingual("Từ 5-10 phút") == "Từ năm đến mười phút"
    assert normalize_bilingual("Lúc 10:30 sáng") == "Lúc mười giờ ba mươi sáng"
    assert normalize_bilingual("Đây là lần thứ 4") == "Đây là lần thứ tư"


@pytest.mark.parametrize("text,spoken", [
    ("Mất 1,234 giây.", "Mất một phẩy hai ba bốn giây."),
    ("-5% và −5 USD", "âm năm phần trăm và âm năm đô la"),
    ("-$5 và $-5", "âm năm đô la và âm năm đô la"),
    ("5-10%", "năm đến mười phần trăm"),
    ("5%–10%", "năm phần trăm đến mười phần trăm"),
    ("-5–-2°C", "âm năm đến âm hai độ xê"),
    ("50-60s", "năm mươi đến sáu mươi giây"),
    ("thập niên 60s", "thập niên sáu mươi"),
    ("1/2 và 3/4", "một phần hai và ba phần tư"),
    ("1/2 kg", "một phần hai ki lô gam"),
    ("3/4GB", "ba phần tư gi ga bai"),
    ("5kg-10kg", "năm ki lô gam đến mười ki lô gam"),
    ("-1,234 GB", "âm một phẩy hai ba bốn gi ga bai"),
])
def test_spoken_numbers(text, spoken):
    assert normalize_bilingual(text) == spoken


@pytest.mark.parametrize("en,vi,spoken", [
    ("1.234 seconds", "1,234 giây", "một phẩy hai ba bốn giây"),
    ("1.234 seconds", "1.234 giây", "một phẩy hai ba bốn giây"),
    ("1,234 seconds", "1,234 giây", "một nghìn hai trăm ba mươi tư giây"),
    ("1,234 seconds", "1.234 giây", "một nghìn hai trăm ba mươi tư giây"),
    ("-1.234 GB", "-1,234 GB", "âm một phẩy hai ba bốn gi ga bai"),
])
def test_fidelity_and_tts_use_same_precision(en, vi, spoken):
    from dub import fidelity, tts

    row = {"id": 1, "en": en, "vi": vi}
    assert not fidelity.check(en, vi)
    assert normalize_bilingual(tts.speech_input(row, {})) == spoken
    assert tts.effective_text(row, {}) == vi


def test_fraction_meaning_and_unusual_groups():
    from dub import fidelity

    assert fidelity.check("Use 1/2.", "Dùng 2/1.")
    assert not fidelity.check("Use 0.5 GB.", "Dùng 1/2 GB.")
    assert not fidelity.check("It takes 5-10 seconds.", "Mất 5–10 giây.")
    assert not fidelity.check("0,000,000 USD", "0 USD")


def test_acronyms_and_bilingual_normalization():
    assert normalize_bilingual("GPU của Nvidia") == "GPU của Nvidia"
    assert normalize_bilingual("AI rất mạnh") == "AI rất mạnh"


def test_cleanup_punctuation():
    assert normalize_bilingual('“Xin chào” (các bạn)!  ') == "Xin chào, các bạn!"


def test_count_syllables():
    assert count_syllables_bilingual("Xin chào các bạn, hôm nay trời đẹp.") == 8
    assert count_syllables_bilingual(normalize_bilingual("có 25 người")) == 5


def test_normalize_bilingual_preserves_english_and_fixes_sea_g2p_quirks():
    out = normalize_bilingual("Đội xAI tại SpaceX dùng Next.js, Node.js, AGENTS.md, useEffect và 3.000 pull request.")
    assert out == "Đội Ex AI tại Space ex dùng Next JS, Node JS, AGENTS.md, use Effect và ba nghìn pull request."


def test_sanitize_ipa_and_count_syllables_bilingual():
    from dub.textnorm import sanitize_ipa

    assert sanitize_ipa("/ˈpaɪ.θɑːn/") == "ˈpaɪθɑːn"
    assert sanitize_ipa("[ˈdʒæŋgoʊ]") == "ˈdʒæŋɡoʊ"
    assert sanitize_ipa("ˈtɛnsər floʊ") == "ˈtɛnsɚ floʊ"
    assert sanitize_ipa("p'aɪ:r") == "p'aɪːɹ"
    # Từ tiếng Anh đa âm tiết & viết tắt được đếm sát thực tế (API=3, Application=4, Programming=3, Interface=3)
    n = count_syllables_bilingual("API viết tắt của Application Programming Interface.")
    assert 14 <= n <= 17
    assert count_syllables_bilingual("Xin chào các bạn, hôm nay trời đẹp.") == 8


def test_decimals_dates_decades_and_tech_alphanumeric_tokens():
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
    from dub.textnorm import (
        ipa_skeleton,
        is_native_english_ipa,
        looks_like_oxford_ipa,
        sanitize_ipa,
    )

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
