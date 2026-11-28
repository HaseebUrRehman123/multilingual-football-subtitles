"""Which placeholder shape survives each OPUS-MT model? (decides `protect.PH_FMT`)
Also shows what happens when names are injected directly in Latin script.

  python scripts/probe_placeholders.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from touchline.mt.translator import get_translator  # noqa: E402

FMTS = ["XX{n}", "ZZ{n}", "[{n}]", "N{n}X", "#{n}", "PH{n}"]
SRC = {
    "es": ["Gran pase de {a} para {b}, que dispara a puerta.", "{a} se va de {b} y centra.",
           "Falta de {a} sobre {b}, amarilla."],
    "fr": ["Belle passe de {a} pour {b}, qui frappe au but.", "{a} élimine {b} et centre.",
           "Faute de {a} sur {b}, carton jaune."],
    "de": ["Toller Pass von {a} auf {b}, der aufs Tor schießt.", "{a} lässt {b} stehen und flankt.",
           "Foul von {a} an {b}, Gelb."],
    "it": ["Grande passaggio di {a} per {b}, che tira in porta.", "{a} salta {b} e crossa.",
           "Fallo di {a} su {b}, giallo."],
    "ar": ["تمريرة رائعة من {a} إلى {b} الذي يسدد على المرمى.", "{a} يتخطى {b} ويرسل عرضية.",
           "خطأ من {a} على {b}، بطاقة صفراء."],
}


def main() -> None:
    print(f"{'format':8s} " + " ".join(f"{l:>6s}" for l in SRC) + "   total")
    for f in FMTS:
        cells, tot, n = [], 0, 0
        for lang, sents in SRC.items():
            tr = get_translator(lang)
            k = 0
            for s in sents:
                a, b = f.format(n=1), f.format(n=2)
                out = tr.translate([s.format(a=a, b=b)])[0]
                k += (a in out) + (b in out)
            cells.append(f"{k}/{2 * len(sents)}")
            tot += k; n += 2 * len(sents)
        print(f"{f:8s} " + " ".join(f"{c:>6s}" for c in cells) + f"   {tot}/{n}")
    print("\nLatin injection (Mbappé / Bayern):")
    for lang, sents in SRC.items():
        print(f"  {lang}: {get_translator(lang).translate([sents[0].format(a='Mbappé', b='Bayern')])[0]}")


if __name__ == "__main__":
    main()
