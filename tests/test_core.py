"""Unit tests for the parts that do not need the speech model.
Run:  python -m pytest -q
(MT-dependent tests are skipped when the translation models are not downloaded.)
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from touchline.asr.streaming import HypothesisBuffer, Word  # noqa: E402
from touchline.config import MODELS_DIR  # noqa: E402
from touchline.glossary.corrector import Corrector  # noqa: E402
from touchline.glossary.lexicon import Lexicon, arabic_skeleton, latin_phonetic, short_name  # noqa: E402
from touchline.glossary.slang import load_glossary  # noqa: E402
from touchline.glossary.translit import latin_to_arabic  # noqa: E402
from touchline.mt.protect import _roman, build_mt_input, enforce_names, restore  # noqa: E402
from touchline.pipeline.chunker import Chunker  # noqa: E402
from touchline.pipeline.segmenter import layout  # noqa: E402
from touchline.rag.events import detect_types  # noqa: E402
from touchline.setup.parse import build_entities, parse_csv, parse_players  # noqa: E402
from touchline.textnorm import normalize_arabic, normalize_for_wer, strip_accents  # noqa: E402

SETUP = {
    "home": {"name": "Real Madrid", "players": [
        {"name": "Kylian Mbappé", "number": 10}, {"name": "Jude Bellingham", "number": 5},
        {"name": "Vinícius Júnior", "number": 7, "aliases": ["Vini"]}, {"name": "Brahim Díaz", "number": 21},
        {"name": "Rodrygo", "number": 11}]},
    "away": {"name": "FC Barcelona", "short": "Barça", "players": [
        {"name": "Robert Lewandowski", "number": 9}, {"name": "Frenkie de Jong", "number": 21}]},
}


def lex(lang="es", setup=SETUP):
    return Lexicon(build_entities(setup), lang)


# ---------------------------------------------------------------- streaming ASR policy
def W(t, s, e=None):
    return Word(s, e if e is not None else s + 0.3, t)


def test_local_agreement_commits_only_agreed_prefix():
    hb = HypothesisBuffer()
    hb.insert([W("gol", 0.0), W("de", 0.4), W("Mbapé", 0.8)], 0.0)
    assert hb.flush() == []  # first pass: nothing to agree with
    hb.insert([W("gol", 0.0), W("de", 0.4), W("Mbappé", 0.8), W("ahora", 1.2)], 0.0)
    committed = [w.text for w in hb.flush()]
    assert committed == ["gol", "de"]  # third word changed -> stays tentative
    hb.insert([W("Mbappé", 0.8), W("ahora", 1.2)], 0.0)
    assert [w.text for w in hb.flush()] == ["Mbappé", "ahora"]


def test_committed_words_are_never_revised():
    hb = HypothesisBuffer()
    hb.insert([W("uno", 0), W("dos", 0.5)], 0)
    hb.flush()
    hb.insert([W("uno", 0), W("dos", 0.5)], 0)
    first = [w.text for w in hb.flush()]
    hb.insert([W("UNO!", 0), W("dos", 0.5), W("tres", 1.0)], 0)  # older words "change" in a later pass
    second = [w.text for w in hb.flush()]
    assert first == ["uno", "dos"] and "UNO!" not in second


# ---------------------------------------------------------------- names
def test_short_name_rules():
    assert short_name("Kevin De Bruyne") == "De Bruyne"
    assert short_name("Vinícius Júnior") == "Vinícius"
    assert short_name("Pedri") == "Pedri"


def test_phonetic_keys():
    assert latin_phonetic("Lewandowski") == latin_phonetic("Levandovski")
    assert arabic_skeleton("فيرتز") == arabic_skeleton("فيرتس")


def test_corrector_fixes_misspelled_names_spanish():
    c = Corrector(lex(), load_glossary("es"))
    pieces = c.correct("Golazo de Mbapé tras el pase de Belingham".split())
    fixed = {p.heard: p.text for p in pieces if p.heard}
    assert fixed == {"Mbapé": "Mbappé", "Belingham": "Bellingham"}


def test_corrector_does_not_touch_common_words():
    c = Corrector(lex(), load_glossary("es"))
    pieces = c.correct("el Barça se queda con diez".split())
    assert not any(p.heard == "diez" for p in pieces)  # 'diez' (ten) must not become Díaz


def test_corrector_keeps_articles_out_of_team_names():
    c = Corrector(lex(), load_glossary("es"))
    pieces = c.correct("contragolpe del Madrid".split())
    names = [p for p in pieces if p.kind == "name"]
    assert names and names[0].text == "Madrid" and not names[0].heard


def test_corrector_glossary_terms():
    c = Corrector(lex(), load_glossary("es"))
    terms = {p.text.lower(): p.en for p in c.correct("la clava en la escuadra".split()) if p.kind == "term"}
    assert terms.get("escuadra") == "top corner"


def test_arabic_proclitic_and_transliteration():
    setup = {"home": {"name": "Liverpool", "players": [{"name": "Mohamed Salah", "aliases": ["محمد صلاح", "صلاح"]},
                                                       {"name": "Florian Wirtz", "aliases": ["فيرتز"]}]},
             "away": {"name": "Manchester City", "players": [{"name": "Erling Haaland"}]}}
    c = Corrector(lex("ar", setup), load_glossary("ar"))
    pieces = c.correct("هدف لمحمد صلاح بعد تمريرة من فيرتس".split())
    names = [(p.pre.strip(), p.latin) for p in pieces if p.kind == "name"]
    assert ("ل", "Mohamed Salah") in names
    assert any(lat == "Florian Wirtz" or lat == "Wirtz" for _, lat in names)
    assert latin_to_arabic("Haaland")[0] == "هالاند"


# ---------------------------------------------------------------- protection
def test_placeholder_restore_tolerates_mangling():
    mapping = {"ZZ1": "Mbappé", "ZZ2": "top corner", "ZZ4": "goal"}
    text, missing = restore("Z1 fires into the ZZ 2! Then XXIV.", mapping)
    assert "Mbappé" in text and "top corner" in text and "goal" in text and not missing
    assert _roman(24) == "XXIV"


def test_enforce_names_snaps_near_misses():
    assert enforce_names("Great pass from Mbape", ["Mbappé"]) == "Great pass from Mbappé"


def test_build_mt_input_masks_names():
    c = Corrector(lex(), load_glossary("es"))
    text, mapping, names = build_mt_input(c.correct("pase de Mbapé".split()), "placeholder", "es")
    assert "ZZ1" in text and mapping["ZZ1"] == "Mbappé" and names == ["Mbappé"]


# ---------------------------------------------------------------- chunking & layout
def test_chunker_waits_for_phrase_end_not_asr_cadence():
    ch = Chunker()
    assert ch.add(W("Pedri", 0.0)) == []
    assert ch.add(W("abre", 0.4)) == []
    assert ch.poll(audio_t=1.5, tentative=True) == []  # speaker still talking -> keep waiting
    out = ch.poll(audio_t=2.5, tentative=False)  # real pause
    assert [w.text for w in out[0]] == ["Pedri", "abre"]


def test_chunker_sentence_end():
    ch = Chunker()
    ch.add(W("Gol", 0))
    out = ch.add(W("Mbappé!", 0.5))
    assert [w.text for w in out[0]] == ["Gol", "Mbappé!"]


@pytest.mark.parametrize("text", [
    "Goal!",
    "Stunning goal from Mbappé! He fires it into the top corner, one-nil.",
    "A very long commentary sentence that keeps going and going well past what two subtitle lines could ever hold on screen.",
])
def test_layout_never_more_than_two_lines(text):
    for cue in layout(text, 42):
        assert 1 <= len(cue) <= 2
        assert all(len(line) <= 42 for line in cue)


# ---------------------------------------------------------------- setup parsing
def test_parse_players_free_text():
    res = parse_players("1. Courtois GK\nVinícius Júnior (7) [Vini]\nCoach: Xabi Alonso\nSubs: Lunin 13, Ceballos 19")
    by = {p["name"]: p for p in res["players"]}
    assert by["Courtois"]["number"] == 1 and by["Courtois"]["position"] == "GK"
    assert by["Vinícius Júnior"]["aliases"] == ["Vini"] and by["Vinícius Júnior"]["number"] == 7
    assert by["Lunin"]["bench"] and res["coach"] == "Xabi Alonso"


def test_parse_csv():
    res = parse_csv("team,number,name,position,role\nA,1,Keeper One,GK,player\nB,9,Striker Two,FW,player\n,,Ref,,referee\n")
    assert res["home"]["name"] == "A" and res["away"]["players"][0]["name"] == "Striker Two" and res["referee"] == "Ref"


# ---------------------------------------------------------------- events
def test_event_detection():
    assert "goal" in detect_types("Goal! Mbappé scores", [])
    assert "goal" not in detect_types("A fine save from the goalkeeper", [])
    assert "corner" not in detect_types("Fires it into the top corner", [])
    assert detect_types("Final whistle, Madrid win by two goals to one", []) == ["fulltime"]


# ---------------------------------------------------------------- normalisation
def test_normalisation():
    assert normalize_arabic("الأهلى") == normalize_arabic("الاهلي")
    assert strip_accents("Yıldız Højbjerg") == "Yildiz Hojbjerg"
    assert normalize_for_wer("¡Gol de Mbappé!", "es") == "gol de mbappé"


# ---------------------------------------------------------------- store + offline QA
def test_store_and_abstention():
    from touchline.rag.qa import QA
    from touchline.store.db import Store

    st = Store(Path(tempfile.mkdtemp()) / "t.db")
    mid = st.create_match("es", "Real Madrid", "FC Barcelona", SETUP)
    lx = lex()
    qa = QA(st)
    res = qa.answer(mid, "Who scored first?", lx, as_of=10, use_llm=False)
    assert res["status"] == "not_mentioned"
    st.add_segment(mid, 52, 56, "Gol de Mbappé", "Gol de Mbappé", "Goal from Mbappé!",
                   [{"text": "Mbappé", "kind": "name", "entity": "home-0"}], [["Goal from Mbappé!"]], {})
    from touchline.rag.events import EventTracker
    EventTracker(st, mid, lx).on_segment(st.segments(mid)[0])
    assert qa.answer(mid, "Who scored first?", lx, as_of=30, use_llm=False)["status"] == "not_mentioned"
    res = qa.answer(mid, "Who scored first?", lx, as_of=60, use_llm=False)
    assert "Mbappé" in res["answer"] and res["citations"]
    assert qa.answer(mid, "Did Haaland score?", lx, as_of=60, use_llm=False)["status"] == "not_mentioned"


# ---------------------------------------------------------------- MT (needs local models)
needs_mt = pytest.mark.skipif(not (MODELS_DIR / "mt" / "opus-mt-de-en-ct2" / "model.bin").exists(),
                              reason="MT models not downloaded")


@needs_mt
def test_team_name_survives_translation():
    from touchline.pipeline.processor import ChunkProcessor

    setup = {"home": {"name": "FC Bayern München", "players": [{"name": "Harry Kane"}]},
             "away": {"name": "Borussia Dortmund", "players": [{"name": "Gregor Kobel"}]}}
    p = ChunkProcessor("de", lex("de", setup), load_glossary("de"))
    en = p.process("Tor für Bayern! Kane verwandelt den Elfmeter.".split()).en
    assert "Bayern" in en and "Bavaria" not in en and "penalty" in en.lower()


# ---------------------------------------------------------------- v2 additions
def test_custom_terms_parse_and_match():
    from touchline.glossary.slang import glossary_for_match, parse_custom_terms

    terms = parse_custom_terms("el Pistolero = the Gunslinger\nnot a term\nla Pulga => the Flea")
    assert terms == [{"term": "el Pistolero", "en": "the Gunslinger"}, {"term": "la Pulga", "en": "the Flea"}]
    g = glossary_for_match("es", terms)
    c = Corrector(lex(), g)
    t = [p for p in c.correct("gran pase de la Pulga".split()) if p.kind == "term"]
    assert t and t[0].en == "the Flea" and not t[0].keep


def test_glossary_loads_all_files_per_language():
    for lang in ("es", "fr", "de", "it", "ar"):
        g = load_glossary(lang)
        assert len(g.entries) >= 85, (lang, len(g.entries))


def test_fake_engine_picks_script_by_language():
    from touchline.asr.fake import pick_script

    root = Path(__file__).resolve().parent.parent / "eval" / "data" / "scripts"
    for lang in ("es", "fr", "de", "it", "ar"):
        assert json_lang(pick_script(str(root), lang)) == lang


def json_lang(path):
    import json
    return json.loads(Path(path).read_text(encoding="utf-8"))["lang"]


def test_gemini_json_parsing_is_tolerant():
    from touchline.rag.llm import _parse_json, _without_schema

    assert _parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert _parse_json('Here you go: {"status": "answered"} thanks') == {"status": "answered"}
    body = {"generationConfig": {"responseSchema": {"x": 1}}, "contents": [{"parts": [{"text": "q"}]}]}
    out = _without_schema(body, {"type": "OBJECT"})
    assert "responseSchema" not in out["generationConfig"] and "JSON" in out["contents"][0]["parts"][0]["text"]


def test_chunker_does_not_cut_while_speaker_continues():
    ch = Chunker()
    for i, w in enumerate("Contragolpe del Madrid Vinicius conduce".split()):
        ch.add(W(w, i * 0.4))
    # decoder is ahead but still holds tentative words: keep the phrase open
    assert ch.poll(audio_t=3.0, tentative=True) == []
    assert ch.poll(audio_t=3.0, tentative=False)[0][-1].text == "conduce"


def test_collapse_repeats_keeps_chants_but_stops_loops():
    from touchline.asr.streaming import collapse_repeats

    loop = [W("Kein,", i * 0.2) for i in range(40)]
    assert len(collapse_repeats(loop)) == 3
    chant = [W("Tor!", 0), W("Tor!", 0.4), W("Tor!", 0.8), W("Bayern", 1.2)]
    assert [w.text for w in collapse_repeats(chant)] == ["Tor!", "Tor!", "Tor!", "Bayern"]


def test_ollama_schema_and_router_fallback():
    from touchline.rag import llm as L

    s = L._std_schema({"type": "OBJECT", "properties": {"a": {"type": "ARRAY", "items": {"type": "STRING"}}}})
    assert s == {"type": "object", "properties": {"a": {"type": "array", "items": {"type": "string"}}}}

    class Fake:
        def __init__(self, name, ok=True, fail=False, local=False):
            self.provider, self.model_in_use, self.available, self.fail, self.local = name, name, ok, fail, local
            self.calls = 0

        def generate_json(self, *a, **k):
            self.calls += 1
            if self.fail:
                raise L.LLMError("429 quota")
            return {"ok": self.provider}

    r = L.LLMRouter(mode="auto")
    r.gemini, r.ollama = Fake("Gemini", fail=True), Fake("Ollama", local=True)
    assert r.generate_json("s", "p", {}) == {"ok": "Ollama"}  # quota error falls through to the local model
    assert r.generate_json("s", "p", {}) == {"ok": "Ollama"} and r.gemini.calls == 1  # Gemini on cooldown
    assert r.local and r.provider == "Ollama"
    r = L.LLMRouter(mode="gemini")
    r.gemini, r.ollama = Fake("Gemini", fail=True), Fake("Ollama", local=True)
    with pytest.raises(L.LLMError):
        r.generate_json("s", "p", {})
    assert r.ollama.calls == 0


def test_llm_citations_tolerate_decoration(monkeypatch):
    from touchline.rag import qa as Q

    class Fake:
        def generate_json(self, *a, **k):
            return {"status": "answered", "answer": "Mbappe scored.", "citations": ["[S7 00:52]", "S9, E2", "bogus"]}

    monkeypatch.setattr(Q, "get_llm", lambda: Fake())
    obj = Q.QA.__new__(Q.QA)
    res = obj._llm_answer("Who scored?", lex(), [{"id": 7, "t_start": 52, "en": "Goal", "src": "Gol"}],
                          [{"id": 2, "t": 52, "type": "goal", "segment_id": 7, "source": "rule"}], 60)
    assert res["status"] == "answered" and "S7" in res["citations"] and "E2" in res["citations"]
