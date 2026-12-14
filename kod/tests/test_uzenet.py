"""Az üzenetséma tesztjei: szám jelentés nélkül nem mehet át."""
import json
import math

import pytest

from pdm import uzenet as U


def test_ervenyes_uzenet_oda_vissza():
    adat = U.olvas(U.rezges_uzenet("M01", 5, 3000.0, 123, 1.23456))
    assert adat["egyseg"] == "mm/s" and adat["sav_hz"] == [10.0, 1000.0]
    assert adat["v_rms"] == 1.2346 and adat["allapot"] == "OK" and adat["U95"] > 0


def test_ervenytelen_meres_erzekelohibakent_utazik():
    adat = U.olvas(U.rezges_uzenet("M01", 5, 3000.0, 123, math.nan))
    assert adat["v_rms"] is None and adat["allapot"] == "ERZEKELO_HIBA"


@pytest.mark.parametrize("modositas", [
    lambda d: d.pop("egyseg"),
    lambda d: d.update(egyseg="g"),
    lambda d: d.update(v_rms=-1.0),
    lambda d: d.update(seq="5"),
    lambda d: d.update(sema="valami.mas"),
])
def test_hibas_uzenet_elutasitva(modositas):
    d = json.loads(U.rezges_uzenet("M01", 5, 3000.0, 123, 1.0))
    modositas(d)
    with pytest.raises(ValueError):
        U.olvas(json.dumps(d).encode())


def test_nem_json_elutasitva():
    with pytest.raises(ValueError):
        U.olvas(b"\xff nem json")
