"""Riasztási detektorok.

Mindhárom detektor vektorizált: egy lépésben n gép egy-egy mintáját dolgozza fel (a Monte
Carlo-kiértékelés n = több száz géppel, a feliratkozó gépenként n = 1-gyel hívja). A NaN minta
érvénytelen (érzékelőhiba vagy kiesés): a detektor állapota ilyenkor nem változik.
"""
from __future__ import annotations

import numpy as np

from . import konfig as K


class _Tartas:
    """Közös riasztási logika: k egymást követő túllépés kell a bekapcsoláshoz, és k egymást
    követő, a visszaállási szint alatti minta a kikapcsoláshoz (hiszterézis)."""

    def __init__(self, n: int, k: int):
        self.k = k
        self.felett = np.zeros(n, dtype=int)
        self.alatt = np.zeros(n, dtype=int)
        self.aktiv = np.zeros(n, dtype=bool)

    def frissit(self, ervenyes, tullepes, visszaallt):
        self.felett = np.where(ervenyes, np.where(tullepes, self.felett + 1, 0), self.felett)
        self.alatt = np.where(ervenyes, np.where(visszaallt, self.alatt + 1, 0), self.alatt)
        be = self.felett >= self.k
        ki = self.aktiv & (self.alatt >= self.k)
        self.aktiv = (self.aktiv | be) & ~ki
        return self.aktiv.copy()


class FixKuszob:
    """Kiindulási alap: rögzített RMS-küszöb, minden gépre ugyanaz (pl. az ISO B/C határ)."""
    nev = "fix"

    def __init__(self, n: int, kuszob: float = K.ZONA_BC, k: int = K.TARTAS_MINTA):
        self.kuszob = np.full(n, float(kuszob))
        self._t = _Tartas(n, k)

    def kuszob_aktualis(self):
        return self.kuszob

    def lepes(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        ervenyes = ~np.isnan(x)
        xx = np.where(ervenyes, x, 0.0)
        return self._t.frissit(ervenyes, xx > self.kuszob, xx < 0.9 * self.kuszob)


class _Tanulo:
    """Üzembe helyezési tanulóidő: az első n_tanulo érvényes mintából robusztus alapérték
    (medián) és szórás (1,4826 * MAD) becslése gépenként."""

    def __init__(self, n: int, n_tanulo: int):
        self.n_tanulo = n_tanulo
        self.puffer = np.full((n, n_tanulo), np.nan)
        self.db = np.zeros(n, dtype=int)
        self.kesz = np.zeros(n, dtype=bool)
        self.mu = np.full(n, np.nan)
        self.szigma = np.full(n, np.nan)

    def gyujt(self, x, ervenyes):
        tanul = ervenyes & ~self.kesz
        idx = np.nonzero(tanul)[0]
        self.puffer[idx, self.db[idx]] = x[idx]
        self.db[idx] += 1
        uj = idx[self.db[idx] >= self.n_tanulo]
        if len(uj):
            p = self.puffer[uj]
            med = np.median(p, axis=1)
            mad = np.median(np.abs(p - med[:, None]), axis=1)
            self.mu[uj] = med
            self.szigma[uj] = np.maximum(1.4826 * mad, 1e-3)
            self.kesz[uj] = True
        return tanul


class IsoAlapKuszob:
    """Gépenkénti rögzített küszöb: a tanult alapérték + delta (ISO 10816-3 ajánlás: delta =
    a B zóna felső határának 25%-a)."""
    nev = "iso_alap"

    def __init__(self, n: int, delta: float = K.ISO_ALAP_DELTA, k: int = K.TARTAS_MINTA,
                 n_tanulo: int = int(K.TANULASI_NAPOK * K.MINTA_NAPONTA)):
        self.delta = float(delta)
        self._tan = _Tanulo(n, n_tanulo)
        self._t = _Tartas(n, k)

    def kuszob_aktualis(self):
        return self._tan.mu + self.delta

    def lepes(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        ervenyes = ~np.isnan(x)
        tanul = self._tan.gyujt(x, ervenyes)
        mukodik = ervenyes & ~tanul & self._tan.kesz
        T = self.kuszob_aktualis()
        xx = np.where(mukodik, x, 0.0)
        return self._t.frissit(mukodik, xx > T, xx < self._tan.mu + 0.8 * self.delta)


class EwmaDetektor:
    """Adaptív detektor: EWMA-szabályozókártya a gépenként tanult alapérték körül.

    z_t = lambda * x_t + (1 - lambda) * z_{t-1};   riasztás, ha z_t > mu + L * szigma * sqrt(lambda / (2 - lambda))
    """
    nev = "ewma"

    def __init__(self, n: int, L: float = 40.0, lam: float = K.EWMA_LAMBDA, k: int = K.TARTAS_MINTA,
                 n_tanulo: int = int(K.TANULASI_NAPOK * K.MINTA_NAPONTA)):
        self.L = float(L)
        self.lam = float(lam)
        self._tan = _Tanulo(n, n_tanulo)
        self._t = _Tartas(n, k)
        self.z = np.full(n, np.nan)

    def kuszob_aktualis(self):
        return self._tan.mu + self.L * self._tan.szigma * np.sqrt(self.lam / (2 - self.lam))

    def lepes(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        ervenyes = ~np.isnan(x)
        tanul = self._tan.gyujt(x, ervenyes)
        mukodik = ervenyes & ~tanul & self._tan.kesz
        # az EWMA a tanult alapértékről indul
        indul = mukodik & np.isnan(self.z)
        self.z = np.where(indul, self._tan.mu, self.z)
        self.z = np.where(mukodik, self.lam * np.where(mukodik, x, 0.0) + (1 - self.lam) * self.z, self.z)
        T = self.kuszob_aktualis()
        zz = np.where(mukodik, self.z, 0.0)
        vissza = self._tan.mu + 0.8 * (T - self._tan.mu)
        return self._t.frissit(mukodik, zz > T, zz < vissza)


def detektor_letrehoz(nev: str, n: int, parameter: float | None = None):
    if nev == "fix":
        return FixKuszob(n, K.ZONA_BC if parameter is None else parameter)
    if nev == "iso_alap":
        return IsoAlapKuszob(n, K.ISO_ALAP_DELTA if parameter is None else parameter)
    if nev == "ewma":
        return EwmaDetektor(n, 40.0 if parameter is None else parameter)
    raise ValueError(f"ismeretlen detektor: {nev}")


def futtat(detektor, v_meres: np.ndarray) -> np.ndarray:
    """A detektor végigfuttatása egy (T, n) méretű mérési mátrixon; visszaad egy (T, n) bool mátrixot."""
    ki = np.zeros(v_meres.shape, dtype=bool)
    for k in range(v_meres.shape[0]):
        ki[k] = detektor.lepes(v_meres[k])
    return ki
