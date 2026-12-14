"""A fizikai folyamat és a mérési lánc szimulációja.

Két szintje van:
  * gyors (analitikus) út: közvetlenül a rezgéssebesség RMS-értékét állítja elő mintánként –
    ezt használja a Monte Carlo-kiértékelés és alapértelmezésben a publikáló;
  * hullámforma-út: 1 s hosszú gyorsulásjelet állít elő 2560 Hz-en, és abból számol RMS-t
    ugyanúgy, ahogy egy peremeszköz tenné. A teszt igazolja, hogy a két út egyezik.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import konfig as K


@dataclass
class Flotta:
    """A szimulált gépek paraméterei (n darab gép)."""
    azonositok: list
    v_alap: np.ndarray        # egészséges alapszint teljes terhelésen [mm/s RMS]
    kal_hiba: np.ndarray      # az érzékelő rendszeres érzékenységi hibája [-]
    t_kezdet_nap: np.ndarray  # a csapágykopás kezdete [nap]
    beta_per_nap: np.ndarray  # a hibakomponens exponenciális növekedési üteme [1/nap]


@dataclass
class Szimulacio:
    t_nap: np.ndarray      # (T,) időpontok [nap]
    v_valodi: np.ndarray   # (T, n) valódi rezgéssebesség RMS [mm/s]
    v_hiba: np.ndarray     # (T, n) a csapágyhiba okozta komponens [mm/s]
    v_meres: np.ndarray    # (T, n) mért érték [mm/s]
    tf_idx: np.ndarray     # (n,) a meghibásodás (C/D határ elérése) mintaindexe; T, ha nem következett be

    @property
    def t_tonkremenes_nap(self) -> np.ndarray:
        idx = np.minimum(self.tf_idx, len(self.t_nap) - 1)
        return np.where(self.tf_idx < len(self.t_nap), self.t_nap[idx], np.nan)


def flotta_generalas(n: int, mag: int) -> Flotta:
    """n gép véletlen, de a maggal reprodukálható paraméterei."""
    rng = np.random.default_rng(mag)
    v_alap = rng.uniform(0.7, 2.4, n)                 # A és B zóna: rendben lévő, eltérő alapozású gépek
    kal = rng.normal(0.0, K.KALIBRACIOS_SZORAS, n)
    t0 = rng.uniform(6.0, 22.0, n)                    # a kopás kezdete
    delta = rng.uniform(4.0, 14.0, n)                 # a kopás kezdetétől a C/D határig [nap]
    v_hiba_f = np.sqrt(K.ZONA_CD ** 2 - v_alap ** 2)  # teljes terhelésen ekkora hibakomponensnél éri el a C/D határt
    beta = np.log(v_hiba_f / K.HIBA_KEZDO_AMPLITUDO + 1.0) / delta
    azon = [f"M{i + 1:02d}" for i in range(n)]
    return Flotta(azon, v_alap, kal, t0, beta)


def tonkremenes_nap(flotta: Flotta) -> np.ndarray:
    """A meghibásodás (C/D határ teljes terhelésen) analitikus időpontja [nap]."""
    v_hiba_f = np.sqrt(K.ZONA_CD ** 2 - flotta.v_alap ** 2)
    return flotta.t_kezdet_nap + np.log(v_hiba_f / K.HIBA_KEZDO_AMPLITUDO + 1.0) / flotta.beta_per_nap


def terhelesi_tenyezo(t_nap: np.ndarray) -> np.ndarray:
    """A rezgés terhelésfüggő szorzója: három műszak, hétvégén csökkentett terhelés."""
    ora = (np.asarray(t_nap) % 1.0) * 24.0
    nap = np.floor(t_nap) % 7
    terheles = np.where((ora >= 6) & (ora < 14), 1.0, np.where((ora >= 14) & (ora < 22), 0.9, 0.6))
    terheles = np.where(nap >= 5, 0.6, terheles)
    return 0.55 + 0.45 * terheles


def kiterjesztett_bizonytalansag(v: np.ndarray) -> np.ndarray:
    """Egy mért RMS-érték kiterjesztett bizonytalansága (k = 2, ~95%) [mm/s]."""
    v = np.asarray(v, dtype=float)
    return 2.0 * np.sqrt((K.KALIBRACIOS_SZORAS * v) ** 2 + (K.ISMETELHETOSEG * v) ** 2 + K.ZAJ_PADLO_MM_S ** 2)


def szimulal(flotta: Flotta, napok: float, mag: int, tranziens_val: float = 0.004) -> Szimulacio:
    """A flotta futtatása a megadott ideig (a meghibásodás után is számol, a kiértékelés levágja)."""
    rng = np.random.default_rng(mag + 1_000_003)  # a paraméterektől független zajfolyam
    n = len(flotta.azonositok)
    T = int(round(napok * K.MINTA_NAPONTA))
    t = np.arange(T) / K.MINTA_NAPONTA
    g = terhelesi_tenyezo(t)[:, None]

    # lassú, hőmérséklet jellegű sodródás: AR(1), ~3% szórás, ~1,4 napos időállandó
    phi = 0.995
    drift = np.empty((T, n))
    e = rng.normal(0.0, 0.03, n)
    zaj = rng.normal(0.0, 0.03 * np.sqrt(1 - phi ** 2), (T, n))
    for k in range(T):
        e = phi * e + zaj[k]
        drift[k] = e

    # üzemi epizódok (kavitáció, áramlási instabilitás, terheléslökés): átlagosan 8 naponta egy,
    # 1–6 óra hosszú, a rezgést 1,25–1,8-szorosára emeli – ez a téves riasztások fő forrása
    epizod = np.ones((T, n))
    for i in range(n):
        for _ in range(rng.poisson(napok / 8.0)):
            k0 = rng.integers(0, T)
            hossz = int(rng.uniform(1.0, 6.0) * K.MINTA_NAPONTA / 24.0)
            epizod[k0:k0 + hossz, i] *= rng.uniform(1.25, 1.8)
    g = g * epizod

    v_ok = flotta.v_alap[None, :] * g * (1.0 + drift)
    dt = t[:, None] - flotta.t_kezdet_nap[None, :]
    kitevo = np.clip(flotta.beta_per_nap[None, :] * np.maximum(dt, 0.0), 0.0, 30.0)
    v_hiba = np.where(dt > 0, K.HIBA_KEZDO_AMPLITUDO * (np.exp(kitevo) - 1.0), 0.0) * g
    v_valodi = np.sqrt(v_ok ** 2 + v_hiba ** 2)

    meres = v_valodi * (1.0 + flotta.kal_hiba[None, :]) * (1.0 + rng.normal(0.0, K.ISMETELHETOSEG, (T, n)))
    meres = meres + rng.normal(0.0, K.ZAJ_PADLO_MM_S, (T, n))
    # rövid külső ütések (pl. targonca, szomszédos gép indulása): egyetlen mintát emelnek meg
    maszk = rng.random((T, n)) < tranziens_val
    meres[maszk] *= rng.uniform(1.4, 2.5, int(maszk.sum()))
    meres = np.maximum(meres, 0.0)

    # funkcionális meghibásodás: a hibakomponens teljes terhelésen a C/D határra emeli a rezgést
    # (az üzemi epizódoktól független, így a meghibásodás időpontja a kopás állapotától függ)
    tf_nap = tonkremenes_nap(flotta)
    tf_idx = np.minimum(np.ceil(tf_nap * K.MINTA_NAPONTA).astype(int), T)
    return Szimulacio(t, v_valodi, v_hiba, meres, tf_idx)


# ----------------------------------------------------------------------------------------------
# Hullámforma-szint: a peremeszköz mérési lánca
# ----------------------------------------------------------------------------------------------

def hullamforma(v_ok: float, v_hiba: float, rng: np.random.Generator,
                fs: float = K.FS_HZ, ablak_s: float = K.ABLAK_S) -> np.ndarray:
    """Gyorsulásjel [m/s^2] egy mérési ablakra.

    A rezgéssebesség energiája: 80% forgási frekvencián (kiegyensúlyozatlanság), 15% kétszeres
    forgási frekvencián (beállítási hiba), 5% szélessávú zaj; a csapágyhiba a BPFO-n és
    felharmonikusain jelenik meg.
    """
    N = int(round(fs * ablak_s))
    t = np.arange(N) / fs
    komponensek = [
        (K.F_FORGAS_HZ, np.sqrt(0.80) * v_ok),
        (2 * K.F_FORGAS_HZ, np.sqrt(0.15) * v_ok),
        (K.F_BPFO_HZ, np.sqrt(0.60) * v_hiba),
        (2 * K.F_BPFO_HZ, np.sqrt(0.25) * v_hiba),
        (3 * K.F_BPFO_HZ, np.sqrt(0.15) * v_hiba),
    ]
    a = np.zeros(N)
    for f, rms in komponensek:
        fazis = rng.uniform(0, 2 * np.pi)
        # v(t) = sqrt(2)*rms*sin(2*pi*f*t + fazis) [mm/s]  ->  a(t) = dv/dt [m/s^2]
        a += np.sqrt(2) * rms * 2 * np.pi * f * np.cos(2 * np.pi * f * t + fazis) * 1e-3

    # szélessávú sebességzaj a 10–1000 Hz-es sávban, frekvenciatartományban előállítva
    fr = np.fft.rfftfreq(N, 1 / fs)
    sav = (fr >= K.SAV_ALSO_HZ) & (fr <= K.SAV_FELSO_HZ)
    V = np.zeros(len(fr), dtype=complex)
    V[sav] = rng.normal(size=sav.sum()) + 1j * rng.normal(size=sav.sum())
    v_zaj = np.fft.irfft(V, N)
    v_zaj *= np.sqrt(0.05) * v_ok / max(np.sqrt(np.mean(v_zaj ** 2)), 1e-12)
    A = np.fft.rfft(v_zaj * 1e-3) * (1j * 2 * np.pi * fr)
    a += np.fft.irfft(A, N)
    return a


def v_rms_hullamformabol(a: np.ndarray, fs: float = K.FS_HZ,
                         f_also: float = K.SAV_ALSO_HZ, f_felso: float = K.SAV_FELSO_HZ) -> float:
    """Gyorsulásjelből sávkorlátozott rezgéssebesség RMS [mm/s] (frekvenciatartománybeli integrálás)."""
    N = len(a)
    A = np.fft.rfft(a)
    fr = np.fft.rfftfreq(N, 1 / fs)
    sav = (fr >= f_also) & (fr <= min(f_felso, fs / 2 - 1e-9)) & (fr > 0)
    V = A[sav] / (1j * 2 * np.pi * fr[sav])
    return float(np.sqrt(2.0 * np.sum(np.abs(V) ** 2)) / N * 1e3)


def sebessegspektrum(a: np.ndarray, fs: float = K.FS_HZ):
    """Rezgéssebesség amplitúdóspektruma [mm/s RMS] – ábrákhoz és diagnosztikához."""
    N = len(a)
    A = np.fft.rfft(a * np.hanning(N)) / (np.sum(np.hanning(N)) / 2)
    fr = np.fft.rfftfreq(N, 1 / fs)
    V = np.zeros_like(A)
    V[1:] = A[1:] / (1j * 2 * np.pi * fr[1:])
    return fr, np.abs(V) * 1e3 / np.sqrt(2)
