"""Gazdasági kiértékelés: várható éves költség gépenként, munkapontok és érzékenységvizsgálat.

Bemenet:  eredmenyek/mc_gorbe_<mag>.csv, eredmenyek/mc_gepek_<mag>.csv (monte_carlo.py)
Kimenet:  eredmenyek/gazdasag_<mag>.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import pandas as pd

from pdm import kiertekeles as E

# A téves riasztási követelmény: legfeljebb 1 téves riasztás gépenként évente (~0,25 / 90 nap);
# a becslés statisztikai bizonytalansága miatt 20% tartalékkal alkalmazom: 0,2 / 90 nap
TEVES_KORLAT_90 = 0.20


def munkapontok(gorbe: pd.DataFrame, gepek: pd.DataFrame, p: E.KoltsegParameterek) -> dict:
    ki = {}
    for det, csop in gorbe.groupby("detektor"):
        sorok = []
        for _, s in csop.iterrows():
            el = gepek[(gepek.detektor == det) & (gepek.parameter == s.parameter)].elorejelzes_h.values
            sorok.append({"parameter": float(s.parameter), "teves_90": float(s.teves_per_gep_90nap),
                          "median_h": float(s.elorejelzes_median_h), "p10_h": float(s.elorejelzes_p10_h),
                          "arany_R": float((el >= p.szukseges_elorejelzes_h).mean()),
                          "koltseg_ft": E.eves_koltseg_per_gep(el, s.teves_per_gep_90nap, p)})
        megfelelo = [s for s in sorok if s["teves_90"] <= TEVES_KORLAT_90]
        ki[det] = {"gorbe": sorok,
                   "kovetelmeny_szerinti": max(megfelelo, key=lambda s: s["median_h"]) if megfelelo else None,
                   "koltsegoptimum": min(sorok, key=lambda s: s["koltseg_ft"])}
    return ki


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mag", type=int, default=2026)
    ap.add_argument("--mappa", default="eredmenyek")
    a = ap.parse_args()
    m = Path(a.mappa)
    gorbe = pd.read_csv(m / f"mc_gorbe_{a.mag}.csv")
    gepek = pd.read_csv(m / f"mc_gepek_{a.mag}.csv")
    alap = E.KoltsegParameterek()

    eredmeny = {"parameterek": E.asdict_param(alap), "teves_korlat_90": TEVES_KORLAT_90,
                "felugyelet_nelkul_ft": alap.hibak_per_gep_ev * alap.nemtervezett(),
                "alapeset": munkapontok(gorbe, gepek, alap)}

    # érzékenységvizsgálat: egy-egy paraméter mozgatása, a többi az alapértéken; a munkapont rögzített
    valtozatok = {
        "fedezet_ft_ora": [150_000, 600_000],
        "teves_riasztas_ft": [30_000, 240_000],
        "szukseges_elorejelzes_h": [12, 48],
        "allasido_nemtervezett_h": [4, 16],
    }
    erzekenyseg = []
    for mezo, ertekek in valtozatok.items():
        for ertek in ertekek:
            p = replace(alap, **{mezo: ertek})
            mp = munkapontok(gorbe, gepek, p)
            sor = {"parameter": mezo, "ertek": ertek}
            for det in ("fix", "iso_alap", "ewma"):
                kov = mp[det]["kovetelmeny_szerinti"]
                sor[det] = kov["koltseg_ft"] if kov else None
            erzekenyseg.append(sor)
    eredmeny["erzekenyseg"] = erzekenyseg
    (m / f"gazdasag_{a.mag}.json").write_text(json.dumps(eredmeny, indent=2, ensure_ascii=False), encoding="utf-8")
    for det, d in eredmeny["alapeset"].items():
        k = d["kovetelmeny_szerinti"]
        print(f"{det:9s} követelmény szerinti munkapont: p={k['parameter']}  FA/90={k['teves_90']:.2f}  "
              f"medián={k['median_h']:.1f} h  R felett={k['arany_R']:.2f}  költség={k['koltseg_ft']:,.0f} Ft/gép/év")
    print(f"felügyelet nélkül: {eredmeny['felugyelet_nelkul_ft']:,.0f} Ft/gép/év")


if __name__ == "__main__":
    main()
