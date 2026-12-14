"""Monte Carlo-kiértékelés: a három detektor téves riasztás–előrejelzési idő görbéje.

Futtatás:  python monte_carlo.py --gepek 400 --mag 2026
Kimenet:   eredmenyek/mc_gorbe_<mag>.csv, eredmenyek/mc_osszegzes_<mag>.json
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from pdm import detektorok as D
from pdm import kiertekeles as E
from pdm import konfig as K
from pdm import modell as M

PARAMETER_RACS = {
    "fix": [1.6, 1.8, 2.0, 2.2, 2.4, 2.6, 2.8, 3.2, 3.6, 4.0, 4.5, 5.0, 5.6, 6.3],
    "iso_alap": [0.3, 0.4, 0.5, 0.6, 0.7, 0.85, 1.0, 1.2, 1.4, 1.7, 2.0, 2.5, 3.0],
    "ewma": [6, 8, 10, 12, 14, 17, 20, 24, 28, 32, 36, 40, 48],
}


def kiertekel(gepek: int, mag: int, napok: float, racs=PARAMETER_RACS, naplo=True):
    flotta = M.flotta_generalas(gepek, mag)
    sim = M.szimulal(flotta, napok, mag)
    sorok, gep_eredmenyek = [], {}
    for nev, ertekek in racs.items():
        for p in ertekek:
            t0 = time.perf_counter()
            det = D.detektor_letrehoz(nev, gepek, p)
            aktiv = D.futtat(det, sim.v_meres)
            ge = E.gepenkenti_metrikak(sim.t_nap, aktiv, flotta.t_kezdet_nap, sim.tf_idx)
            o = E.osszesit(ge)
            o.update({"detektor": nev, "parameter": p})
            sorok.append(o)
            gep_eredmenyek[(nev, p)] = ge
            if naplo:
                print(f"{nev:9s} p={p:<5} FA/90nap={o['teves_per_gep_90nap']:6.2f}  "
                      f"medián={o['elorejelzes_median_h']:6.1f} h  p10={o['elorejelzes_p10_h']:6.1f} h  "
                      f"kimaradt={o['kimaradt_arany']:.3f}  ({time.perf_counter() - t0:.1f} s)")
    return flotta, sim, pd.DataFrame(sorok), gep_eredmenyek


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gepek", type=int, default=400)
    ap.add_argument("--mag", type=int, default=2026)
    ap.add_argument("--napok", type=float, default=40.0)
    ap.add_argument("--kimenet", default="eredmenyek")
    a = ap.parse_args()

    ki = Path(a.kimenet)
    ki.mkdir(exist_ok=True)
    flotta, sim, df, ge = kiertekel(a.gepek, a.mag, a.napok)
    cols = ["detektor", "parameter", "teves_per_gep_90nap", "teves_ci", "elorejelzes_median_h",
            "elorejelzes_median_ci", "elorejelzes_p10_h", "elorejelzes_p90_h", "elorejelzes_min_h",
            "teves_ido_arany", "aranya_R_felett", "kimaradt_arany", "n_gep", "egeszseges_gepnap"]
    df[cols].to_csv(ki / f"mc_gorbe_{a.mag}.csv", index=False)

    # gépenkénti előrejelzési idők mentése (az ábrákhoz és a gazdasági modellhez)
    gep_df = []
    for (nev, p), e in ge.items():
        gep_df.append(pd.DataFrame({"detektor": nev, "parameter": p, "gep": flotta.azonositok,
                                    "v_alap": flotta.v_alap, "elorejelzes_h": e.elorejelzes_h,
                                    "n_teves": e.n_teves, "egeszseges_nap": e.egeszseges_nap}))
    pd.concat(gep_df).to_csv(ki / f"mc_gepek_{a.mag}.csv", index=False)

    osszegzes = {"gepek": a.gepek, "mag": a.mag, "napok": a.napok,
                 "tonkremenes_nap_median": float(np.nanmedian(sim.t_tonkremenes_nap)),
                 "kopas_hossz_nap_median": float(np.nanmedian(sim.t_tonkremenes_nap - flotta.t_kezdet_nap)),
                 "nem_ment_tonkre": int(np.sum(sim.tf_idx >= len(sim.t_nap)))}
    (ki / f"mc_osszegzes_{a.mag}.json").write_text(json.dumps(osszegzes, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(osszegzes, ensure_ascii=False))


if __name__ == "__main__":
    main()
