"""Az MQTT-üzenetek sémája. A szám mellett mindig utazik a jelentése is: mértékegység, sáv,
mintavételi frekvencia, frissítési periódus, bizonytalanság és az érvényesség."""
from __future__ import annotations

import json
import math

from . import konfig as K

SEMA = "pdm.rezges.v1"

KOTELEZO_MEZOK = {
    "sema": str, "gep": str, "seq": int, "t_sim_s": (int, float), "t_pub_ns": int,
    "v_rms": (int, float, type(None)), "egyseg": str, "sav_hz": list, "fs_hz": (int, float),
    "periodus_s": (int, float), "U95": (int, float, type(None)), "allapot": str,
}
ALLAPOTOK = {"OK", "ERZEKELO_HIBA"}


def rezges_uzenet(gep: str, seq: int, t_sim_s: float, t_pub_ns: int, v_rms: float | None) -> bytes:
    ervenyes = v_rms is not None and math.isfinite(v_rms)
    from .modell import kiterjesztett_bizonytalansag
    adat = {
        "sema": SEMA,
        "gep": gep,
        "seq": int(seq),
        "t_sim_s": round(float(t_sim_s), 1),
        "t_pub_ns": int(t_pub_ns),
        "v_rms": round(float(v_rms), 4) if ervenyes else None,
        "egyseg": "mm/s",
        "sav_hz": [K.SAV_ALSO_HZ, K.SAV_FELSO_HZ],
        "fs_hz": K.FS_HZ,
        "periodus_s": K.MERESI_PERIODUS_S,
        "U95": round(float(kiterjesztett_bizonytalansag(v_rms)), 4) if ervenyes else None,
        "allapot": "OK" if ervenyes else "ERZEKELO_HIBA",
    }
    return json.dumps(adat, separators=(",", ":")).encode("utf-8")


def ellenoriz(adat: dict) -> list[str]:
    """Visszaadja a sémahibák listáját (üres lista = érvényes üzenet)."""
    hibak = []
    for mezo, tipus in KOTELEZO_MEZOK.items():
        if mezo not in adat:
            hibak.append(f"hiányzó mező: {mezo}")
        elif not isinstance(adat[mezo], tipus) or isinstance(adat[mezo], bool):
            hibak.append(f"hibás típus: {mezo}")
    if hibak:
        return hibak
    if adat["sema"] != SEMA:
        hibak.append("ismeretlen séma")
    if adat["egyseg"] != "mm/s":
        hibak.append("a mértékegység nem mm/s")
    if adat["allapot"] not in ALLAPOTOK:
        hibak.append("ismeretlen állapot")
    if adat["allapot"] == "OK" and (adat["v_rms"] is None or adat["v_rms"] < 0):
        hibak.append("OK állapotban érvénytelen érték")
    return hibak


def olvas(nyers: bytes) -> dict:
    """JSON dekódolás + sémaellenőrzés; hibás üzenetre ValueError."""
    try:
        adat = json.loads(nyers.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"nem JSON: {e}") from e
    if not isinstance(adat, dict):
        raise ValueError("nem JSON objektum")
    hibak = ellenoriz(adat)
    if hibak:
        raise ValueError("; ".join(hibak))
    return adat
