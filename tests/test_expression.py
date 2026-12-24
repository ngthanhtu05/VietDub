"""Đối chiếu bản đọc Việt–Anh và mốc nhấn với WAV tạm."""
import numpy as np
import pytest

from dub import bilingual, cli, emphasis, preview, tts
from dub.utils import read_json, read_wav, write_json, write_wav


def phones(text, dictionary):
    from vieneu_utils.phonemize_text import (
        normalize_to_chunks_v3_with_gaps,
        phonemize_text_with_emotions,
    )

    normalized = tts.voice_text(tts.normalize_bilingual(text), dictionary)
    batch, local = bilingual.prepare([normalized], dictionary)
    chunks, _ = normalize_to_chunks_v3_with_gaps(batch[0])
    return " ".join(phonemize_text_with_emotions(c, phoneme_dict=local) for c in chunks)


@pytest.mark.parametrize("term,ipa", [
    ("RabbitMQ", "ɹˈæbɪt ˈɛm kjˈuː"), ("JSON", "dʒˈeɪsən"), ("MongoDB", "mˈɑːŋɡoʊ dˈiː bˈiː"),
    ("CPU", "sˈiː pˈiː jˈuː"), ("GPU", "dʒˈiː pˈiː jˈuː"), ("Node.js", "nˈoʊd dʒˈeɪ ˈɛs"),
    ("GitHub", "ɡˈɪthʌb"), ("ChatGPT", "tʃˈæt dʒˈiː pˈiː tˈiː"),
    ("FastAPI", "fˈæst ˈeɪ pˈiː ˈaɪ"), ("LangChain", "lˈæŋ tʃˈeɪn"),
    ("SQLite", "ˈɛs kjˈuː ˈɛl lˈaɪt"), ("Redis", "ɹˈɛdɪs"),
    ("GraphQL", "ɡɹˈæf kjˈuː ˈɛl"), ("LangGraph", "lˈæŋ ɡɹˈæf"),
    ("IoT", "ˈaɪ ˈoʊ tˈiː"), ("Postgres", "pˈoʊstɡɹɛs"),
])
def test_real_normalizer_keeps_complete_terms(tmp_path, term, ipa):
    d = tts.VieNeuEngine({}, cli.ROOT, tmp_path).phoneme_dict
    for text in [f"Bạn có thể dùng {term} để thử.", f"Chúng ta hãy cài {term}."]:
        actual = phones(text, d)
        assert ipa in actual and "vdbph" not in actual


def test_local_ipa_dotted_domain_and_mixed_case(tmp_path):
    local = {"netninja.dev": "nˈɛt nˈɪndʒə dˈɑːt dˈɛv", "NetNinja": "nˈɛt nˈɪndʒə",
             "MongoDB": "mˈɒŋɡə dˈiː bˈiː", "AI": "ˈeɪ ˈaɪ"}
    write_json(tmp_path / "phonemes.json", local)
    d = tts.VieNeuEngine({}, cli.ROOT, tmp_path).phoneme_dict
    assert local["netninja.dev"] in phones("Mở NetNinja.dev để xem.", d)
    assert tts.sanitize_ipa(local["MongoDB"]) in phones("Dùng MongoDB ở đây.", d)
    assert phones("Ai dùng AI ở đây?", d).count(local["AI"]) == 1
    assert phones("Ngôn ngữ Go gặp vấn đề gay go.", d).count("ɡˈoʊ") == 1
    assert read_json(tmp_path / "phonemes.json") == local


def test_bilingual_does_not_change_homographs_or_leak_batch_tokens(tmp_path):
    d = tts.VieNeuEngine({}, cli.ROOT, tmp_path).phoneme_dict
    before = dict(d)
    texts = ["Ai thấy gay go, ui, ram.", "vdbphaaab JSON API.", "JSONify myAPI test."]
    prepared, local = bilingual.prepare(texts, d)
    assert prepared[0] == texts[0] and prepared[2] == texts[2]
    assert prepared[1].startswith("vdbphaaab ") and "vdbphaaab" not in local
    assert d == before and bilingual.prepare(texts, {}) == (texts, {})
    assert tts.normalize_bilingual("Mở file config.yaml với Node.js.") == "Mở file config.yaml với Node JS."


def test_longest_ipa_wins_and_only_used_cache_changes(tmp_path):
    rows = [{"id": n,"vi": text} for n,text in enumerate(
        ["MongoDB.", "MongoDBAtlas.", "Tôi dùng API.", "Ai vậy?", "mongodbatlas."],1)]
    write_json(tmp_path / "translated.json",rows)
    local = {"MongoDB":"mˈɛŋɡoʊ", "API":"ˈeɪ pˈiː ˈaɪ"}
    # MongoDBAtlas được tách thành Mongo DB Atlas. Chữ thường liền nhau vẫn là một từ.
    assert tts.affected_ipa_ids(tmp_path, cli.ROOT, {}, local) == [1,2]
    for text in ["Dùng JSON Server", "Dùng JSON server"]:
        assert list(bilingual.readings(text, {"json":"a","json server":"b"}).values()) == ["b"]


@pytest.mark.parametrize("phrase", ["sửa", "và sửa", "Sửa câu", "lại", "sửa câu và sửa chữ", "sửa câu và"])
def test_selection_is_exact_and_unique(phrase):
    assert emphasis.valid_phrase("sửa câu và sửa chữ.", phrase) == (phrase in ["và sửa", "sửa câu và"])


def test_selection_respects_off_and_effective_text():
    vi = "Bạn không cần phải đọc lại cả video."
    assert emphasis.choose({}, vi, True) == "không cần phải"
    assert emphasis.choose({}, vi, False) == ""
    assert emphasis.choose({"emphasis": "-"}, vi, True) == ""
    assert emphasis.choose({"emphasis": "cả video"}, vi, False) == "cả video"
    assert emphasis.choose({"emphasis": "cả video"}, "Không cần đọc lại.", True) == ""
    assert emphasis.choose({}, "Giới hạn tối đa là 8 GB bộ nhớ.", True) == "8 GB"


def test_matches_whole_words_without_guessing():
    words = [[" không", .2, .4, .95], [" cần", .4, .7, .92]]
    assert emphasis.locate(words, "không cần", 2) == (.2,.7)
    assert emphasis.locate(words, "không c", 2) is None
    assert emphasis.locate(words+words, "không cần", 2) is None
    for a,b,p in [(1.1,1.2,.9),(.4,.7,.05),(.4,.4,.9),(.4,4,.9)]:
        assert emphasis.locate([words[0],[" cần",a,b,p]],"không cần",2) is None
    assert emphasis.locate([["8GB",1.,1.8,.7]], "8 GB", 3.) == (1.,1.8)


def test_focus_keeps_duration_pitch_and_power():
    sr = 16000
    signal = (.23*np.sin(2*np.pi*187*np.arange(3*sr)/sr)).astype("float32")
    out = emphasis.shape(signal, sr, (1.,2.))
    assert len(signal)==len(out)
    assert np.array_equal(np.signbit(out),np.signbit(signal))
    assert np.mean(out**2)==pytest.approx(np.mean(signal**2),rel=1e-5)
    assert np.std(out[sr:2*sr])/np.std(out[:sr]) > 1.2
    assert np.max(abs(emphasis.shape(signal/.23, sr, (1.,2.)))) <= 1
    assert not np.any(emphasis.shape(np.zeros_like(signal),sr,(1.,2.)))


def test_align_focus_keeps_raw_uses_cached_timing_and_removes_old_effect(tmp_path,monkeypatch):
    path = tmp_path/"tts/0001.wav"
    write_wav(path, .2*np.sin(2*np.pi*190*np.arange(48000)/48000),48000)
    before = path.read_bytes()
    calls = []
    def words(self,path):
        calls.append(path)
        return [["Không",0,.2,.9],["cần",.2,.4,.8],["sửa",.4,.6,.9],["lại",.6,.9,.8]]
    monkeypatch.setattr(emphasis.Locator,"words",words)
    row = {"id": 1,"vi": "Không cần sửa lại.","emphasis": "Không cần"}
    bases, state = emphasis.render(tmp_path,[row],{}, {})
    assert state[1]["applied"] and bases[1].parent == tmp_path/"tts_fit"
    first = bases[1].read_bytes()
    row["emphasis"]="sửa lại"
    emphasis.render(tmp_path,[row],{}, {})
    assert bases[1].read_bytes()!=first and path.read_bytes()==before and len(calls)==1
    assert read_wav(bases[1])[0].size==48000
    row["emphasis"]="-"
    assert emphasis.render(tmp_path,[row],{}, {}) == ({},{})
    row.update(vi="Nội dung mới.",emphasis="Nội dung")
    bases, state = emphasis.render(tmp_path,[row],{}, {})
    assert not bases and not state[1]["applied"]


def test_preview_exposes_ipa_and_pending_focus_without_writes(tmp_path):
    from dub import sync
    rows = [{"id": 4,"start": 0,"end": 4,"en": "No need for JSON.","vi": "Bạn không cần dùng JSON."}]
    write_json(tmp_path/"translated.json",rows)
    cfg = cli.load_config(cli.ROOT/"config.yaml",None)
    body = {"revision": sync.digest(rows),"id": 4,"kind": "text","focuses": {"4":"không cần"}}
    line = preview.VoicePreview().render(tmp_path,cli.ROOT,cfg,body)["lines"][0]
    assert line["emphasis"] == "không cần" and line["ipa"]["JSON"]=="dʒˈeɪsən"
    assert "vdbph" not in line["tts"] and read_json(tmp_path/"translated.json")==rows
