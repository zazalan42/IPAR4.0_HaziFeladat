"""Mutatók: téves riasztási arány, előrejelzési idő, valamint a gazdasági értékelés."""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np

from . import konfig as K


@dataclass
class GepEredmeny:
    n_teves: np.ndarray          # téves riasztási események száma az egészséges szakaszban [db]
    egeszseges_nap: np.ndarray   # kiértékelt egészséges időtartam [nap]
    elorejelzes_h: np.ndarray    # előrejelzési idő a meghibásodás előtt [óra]; 0, ha nem jelzett
    jelzett: np.ndarray          # volt-e riasztás a kopás kezdete és a meghibásodás között
    teves_minta: np.ndarray      # riasztásban töltött minták száma az egészséges szakaszban [db]
    egeszseges_minta: np.ndarray # az egészséges szakasz mintaszáma [db]


def gepenkenti_metrikak(t_nap, aktiv, t_kezdet_nap, tf_idx, t_ertekeles_kezd=K.TANULASI_NAPOK) -> GepEredmeny:
    """t_nap: (T,), aktiv: (T, n) bool, t_kezdet_nap: (n,), tf_idx: (n,)."""
    T, n = aktiv.shape
    elozo = np.vstack([np.zeros((1, n), dtype=bool), aktiv[:-1]])
    felfuto = aktiv & ~elozo
    idx = np.arange(T)
    n_teves = np.zeros(n, dtype=int)
    eg_nap = np.zeros(n)
    elore = np.zeros(n)
    jelzett = np.zeros(n, dtype=bool)
    teves_minta = np.zeros(n, dtype=int)
    eg_minta = np.zeros(n, dtype=int)
    for i in range(n):
        eg = (t_nap >= t_ertekeles_kezd) & (t_nap < t_kezdet_nap[i]) & (idx < tf_idx[i])
        n_teves[i] = int(felfuto[eg, i].sum())
        teves_minta[i] = int(aktiv[eg, i].sum())
        eg_minta[i] = int(eg.sum())
        eg_nap[i] = max(min(t_kezdet_nap[i], t_nap[min(tf_idx[i], T - 1)]) - t_ertekeles_kezd, 0.0)
        if tf_idx[i] >= T:
            continue
        ert = (t_nap >= t_kezdet_nap[i]) & (idx <= tf_idx[i])
        talalat = np.nonzero(aktiv[:, i] & ert)[0]
        if len(talalat):
            jelzett[i] = True
            elore[i] = (t_nap[tf_idx[i]] - t_nap[talalat[0]]) * 24.0
    return GepEredmeny(n_teves, eg_nap, elore, jelzett, teves_minta, eg_minta)


def osszesit(e: GepEredmeny, R_h: float = 24.0, B: int = 1000, mag: int = 7) -> dict:
    """Flottaszintű mutatók 95%-os bootstrap konfidenciaintervallummal (gépek újramintavételezése)."""
    n = len(e.n_teves)
    fa_90 = e.n_teves.sum() / max(e.egeszseges_nap.sum(), 1e-9) * 90.0
    rng = np.random.default_rng(mag)
    bs_fa, bs_med = [], []
    for _ in range(B):
        j = rng.integers(0, n, n)
        bs_fa.append(e.n_teves[j].sum() / max(e.egeszseges_nap[j].sum(), 1e-9) * 90.0)
        bs_med.append(np.median(e.elorejelzes_h[j]))
    return {
        "teves_per_gep_90nap": float(fa_90),
        "teves_ci": [float(np.percentile(bs_fa, 2.5)), float(np.percentile(bs_fa, 97.5))],
        "elorejelzes_median_h": float(np.median(e.elorejelzes_h)),
        "elorejelzes_median_ci": [float(np.percentile(bs_med, 2.5)), float(np.percentile(bs_med, 97.5))],
        "elorejelzes_p10_h": float(np.percentile(e.elorejelzes_h, 10)),
        "elorejelzes_p90_h": float(np.percentile(e.elorejelzes_h, 90)),
        "elorejelzes_min_h": float(np.min(e.elorejelzes_h)),
        "teves_ido_arany": float(e.teves_minta.sum() / max(e.egeszseges_minta.sum(), 1)),
        "aranya_R_felett": float(np.mean(e.elorejelzes_h >= R_h)),
        "kimaradt_arany": float(np.mean(~e.jelzett)),
        "n_gep": int(n),
        "egeszseges_gepnap": float(e.egeszseges_nap.sum()),
    }


# ----------------------------------------------------------------------------------------------
# Gazdasági modell
# ----------------------------------------------------------------------------------------------

@dataclass
class KoltsegParameterek:
    """Feltételezett költségek [Ft]; a dolgozat érzékenységvizsgálata ezeket mozgatja."""
    fedezet_ft_ora: float = 300_000.0       # elmaradó fedezet egy óra nem tervezett állás alatt
    allasido_nemtervezett_h: float = 8.0    # nem tervezett meghibásodás okozta állásidő
    javitas_nemtervezett_ft: float = 900_000.0  # sürgősségi javítás + másodlagos kár (tengely, tömítés)
    javitas_tervezett_ft: float = 250_000.0     # tervezett csapágycsere alkatrész + munka, tervezett leállásban
    teves_riasztas_ft: float = 60_000.0     # egy téves riasztás kivizsgálása (diagnosztikai mérés, 2 fő * 1,5 óra)
    szukseges_elorejelzes_h: float = 24.0   # ennyi idő kell a csere megtervezéséhez (R)
    hibak_per_gep_ev: float = 1.0           # csapágyhiba-gyakoriság

    def nemtervezett(self):
        return self.fedezet_ft_ora * self.allasido_nemtervezett_h + self.javitas_nemtervezett_ft


def eves_koltseg_per_gep(elorejelzes_h: np.ndarray, teves_per_gep_90nap: float, p: KoltsegParameterek) -> float:
    """Várható éves karbantartási költség egy gépre [Ft/gép/év]."""
    p_terv = float(np.mean(np.asarray(elorejelzes_h) >= p.szukseges_elorejelzes_h))
    hiba_koltseg = p_terv * p.javitas_tervezett_ft + (1 - p_terv) * p.nemtervezett()
    return p.hibak_per_gep_ev * hiba_koltseg + teves_per_gep_90nap * 365.0 / 90.0 * p.teves_riasztas_ft


def asdict_param(p: KoltsegParameterek) -> dict:
    return asdict(p)
