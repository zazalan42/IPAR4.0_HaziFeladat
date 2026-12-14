"""A fizikai modell és a mérési lánc tesztjei."""
import numpy as np
import pytest

from pdm import konfig as K
from pdm import modell as M


def test_reprodukalhato_ugyanazzal_a_maggal():
    f1, f2 = M.flotta_generalas(5, 11), M.flotta_generalas(5, 11)
    s1, s2 = M.szimulal(f1, 30, 11), M.szimulal(f2, 30, 11)
    assert np.array_equal(s1.v_meres, s2.v_meres)
    assert not np.array_equal(s1.v_meres, M.szimulal(M.flotta_generalas(5, 12), 30, 12).v_meres)


def test_meghibasodas_a_cd_hatarnal_kovetkezik_be():
    fl = M.flotta_generalas(50, 3)
    sim = M.szimulal(fl, 45, 3)
    for i in range(50):
        k = sim.tf_idx[i]
        assert k < len(sim.t_nap)
        # a hibakomponens teljes terhelésre visszaszámolva a meghibásodásnál eléri a C/D határt
        v_hiba_teljes = K.HIBA_KEZDO_AMPLITUDO * (np.exp(fl.beta_per_nap[i] * (sim.t_nap[k] - fl.t_kezdet_nap[i])) - 1)
        assert np.hypot(fl.v_alap[i], v_hiba_teljes) >= K.ZONA_CD - 1e-9
        assert sim.t_nap[k] > fl.t_kezdet_nap[i]


def test_egeszseges_szakaszban_nincs_hibakomponens():
    fl = M.flotta_generalas(20, 5)
    sim = M.szimulal(fl, 30, 5)
    for i in range(20):
        assert np.all(sim.v_hiba[sim.t_nap <= fl.t_kezdet_nap[i], i] == 0)


@pytest.mark.parametrize("v_ok,v_hiba", [(1.0, 0.0), (1.5, 0.8), (0.8, 3.0), (2.0, 5.0)])
def test_hullamformabol_szamolt_rms_egyezik_az_analitikussal(v_ok, v_hiba):
    """A peremeszköz gyorsulásjelből számolt RMS-e 3%-on belül egyezik a modell RMS-ével."""
    rng = np.random.default_rng(1)
    becsles = np.mean([M.v_rms_hullamformabol(M.hullamforma(v_ok, v_hiba, rng)) for _ in range(20)])
    assert becsles == pytest.approx(np.hypot(v_ok, v_hiba), rel=0.03)


def test_atlapolodas_alacsony_mintaveteli_frekvencian():
    """fs = 200 Hz-en a 2*BPFO (176,8 Hz) a 200 - 176,8 = 23,2 Hz-re tükröződik – közel a forgási frekvenciához,
    így kiegyensúlyozatlanságnak látszana. 2560 Hz-en ott nincs csúcs."""
    rng = np.random.default_rng(2)
    f_alias = 200.0 - 2 * K.F_BPFO_HZ
    a_jo = M.hullamforma(0.01, 3.0, rng, fs=2560.0, ablak_s=4.0)
    a_rossz = M.hullamforma(0.01, 3.0, rng, fs=200.0, ablak_s=4.0)
    fr_j, V_j = M.sebessegspektrum(a_jo, 2560.0)
    fr_r, V_r = M.sebessegspektrum(a_rossz, 200.0)
    csucs_r = V_r[np.argmin(np.abs(fr_r - f_alias))]
    csucs_j = V_j[np.argmin(np.abs(fr_j - f_alias))]
    assert csucs_r > 10 * csucs_j


def test_bizonytalansag_novekszik_az_ertekkel():
    U = M.kiterjesztett_bizonytalansag(np.array([0.5, 2.0, 7.0]))
    assert np.all(np.diff(U) > 0)
    assert U[1] == pytest.approx(2 * np.sqrt((0.03 * 2) ** 2 + (0.02 * 2) ** 2 + 0.02 ** 2))
