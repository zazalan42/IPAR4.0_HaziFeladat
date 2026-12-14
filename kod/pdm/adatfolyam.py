"""A publikált adatfolyam közös definíciója.

Ugyanezt a függvényt használja a publikáló (ezt küldi el) és az offline referencia (ezt
dolgozza fel közvetlenül, hálózat nélkül). Ha a feliratkozó riasztásai megegyeznek a
referenciáéval, akkor az adatút torzítás nélkül szállította az adatot.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import detektorok as D
from . import konfig as K
from . import modell as M


@dataclass
class Ablak:
    gep: str
    kezd_nap: float
    veg_nap: float

    @staticmethod
    def ertelmez(szoveg: str) -> "Ablak":
        """'M03:12:12.5' -> az M03 gépen a 12. és 12,5. nap között."""
        gep, a, b = szoveg.split(":")
        return Ablak(gep, float(a), float(b))

    def tartalmaz(self, gep: str, t_nap: float) -> bool:
        return gep == self.gep and self.kezd_nap <= t_nap < self.veg_nap


def letrehoz(gepek: int, mag: int, napok: float):
    flotta = M.flotta_generalas(gepek, mag)
    sim = M.szimulal(flotta, napok, mag)
    return flotta, sim


def ertek(sim, flotta, k: int, i: int, erzekelo_hibak: list[Ablak]) -> float | None:
    """A k-adik lépésben az i-edik gép publikált értéke (None = érzékelőhiba)."""
    gep = flotta.azonositok[i]
    t = sim.t_nap[k]
    if any(a.tartalmaz(gep, t) for a in erzekelo_hibak):
        return None
    return round(float(sim.v_meres[k, i]), 4)


DETEKTOR_NEVEK = ("fix", "iso_alap", "ewma")


def detektor_keszlet(parameterek: dict | None = None) -> dict:
    p = {"fix": K.ZONA_BC, "iso_alap": K.ISO_ALAP_DELTA, "ewma": 40.0}
    p.update(parameterek or {})
    return {nev: D.detektor_letrehoz(nev, 1, p[nev]) for nev in DETEKTOR_NEVEK}


def referencia_esemenyek(flotta, sim, erzekelo_hibak: list[Ablak], parameterek: dict | None = None) -> list[dict]:
    """Az offline (hálózat nélküli) feldolgozás riasztási eseményei – ezzel vetem össze a feliratkozót."""
    esemenyek = []
    for i, gep in enumerate(flotta.azonositok):
        dets = detektor_keszlet(parameterek)
        elozo = {nev: False for nev in dets}
        for k in range(min(sim.tf_idx[i], len(sim.t_nap))):
            v = ertek(sim, flotta, k, i, erzekelo_hibak)
            x = np.array([np.nan if v is None else v])
            for nev, det in dets.items():
                a = bool(det.lepes(x)[0])
                if a != elozo[nev]:
                    esemenyek.append({"gep": gep, "detektor": nev, "tipus": "BE" if a else "KI",
                                      "seq": k, "t_sim_s": round(float(sim.t_nap[k] * 86400.0), 1)})
                    elozo[nev] = a
    return esemenyek
