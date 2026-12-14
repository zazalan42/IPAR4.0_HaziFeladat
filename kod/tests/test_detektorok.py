"""A detektorok viselkedésének tesztjei (elvárt és megfigyelt viselkedés összevetése)."""
import numpy as np

from pdm import detektorok as D
from pdm import kiertekeles as E


def fut(det, sor):
    return [bool(det.lepes(np.array([x]))[0]) for x in sor]


def test_fix_kuszob_egyetlen_tuske_nem_riaszt():
    det = D.FixKuszob(1, kuszob=2.8, k=3)
    assert not any(fut(det, [1.0, 1.0, 5.0, 1.0, 1.0]))


def test_fix_kuszob_harom_egymast_koveto_tullepes_riaszt():
    det = D.FixKuszob(1, kuszob=2.8, k=3)
    assert fut(det, [3.0, 3.0, 3.0]) == [False, False, True]


def test_fix_kuszob_hiszterezis():
    det = D.FixKuszob(1, kuszob=2.8, k=3)
    ki = fut(det, [3.0] * 3 + [2.7] * 5 + [2.4] * 3)
    assert ki[2] and all(ki[3:8])        # 2,7 > 0,9*2,8 = 2,52 -> még riaszt
    assert ki[-1] is False                # 3 minta 2,52 alatt -> megszűnik


def test_nan_nem_valtoztat_allapotot():
    det = D.FixKuszob(1, kuszob=2.8, k=3)
    assert fut(det, [3.0, 3.0, np.nan, np.nan, 3.0]) == [False, False, False, False, True]


def test_ewma_tanul_majd_relativ_valtozasra_riaszt():
    rng = np.random.default_rng(0)
    alap = 1.0 + 0.02 * rng.normal(size=500)
    det = D.EwmaDetektor(1, L=10, lam=0.05, n_tanulo=432)
    assert not any(fut(det, alap))                     # egészséges: nincs riasztás
    assert abs(det._tan.mu[0] - 1.0) < 0.01
    # +40% a saját alapszinthez képest -> riaszt, pedig 1,4 mm/s messze a 2,8-as fix küszöb alatt
    assert any(fut(det, np.full(200, 1.4)))


def test_iso_alap_kuszob_a_tanult_alapertekhez_igazodik():
    det = D.IsoAlapKuszob(1, delta=0.7, n_tanulo=10)
    fut(det, [2.0] * 10)
    assert det.kuszob_aktualis()[0 ] == 2.7


def test_vektorizalt_es_egyenkenti_futas_azonos():
    rng = np.random.default_rng(4)
    X = 1.2 + 0.3 * rng.random((800, 4))
    X[600:] += np.linspace(0, 3, 200)[:, None]
    egyutt = D.futtat(D.EwmaDetektor(4, L=8), X)
    for j in range(4):
        assert np.array_equal(egyutt[:, j], D.futtat(D.EwmaDetektor(1, L=8), X[:, [j]])[:, 0])


def test_metrikak_kezi_peldan():
    t = np.arange(10) / 1.0
    aktiv = np.array([0, 1, 0, 0, 0, 0, 1, 1, 1, 0], dtype=bool)[:, None]
    e = E.gepenkenti_metrikak(t, aktiv, t_kezdet_nap=np.array([4.0]), tf_idx=np.array([8]), t_ertekeles_kezd=0.0)
    assert e.n_teves[0] == 1                   # az 1. napi riasztás a kopás előtt volt
    assert e.elorejelzes_h[0] == (8 - 6) * 24  # az első kopás utáni riasztás a 6. napon
