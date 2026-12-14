"""Az adatút kísérleteinek automatikus futtatása (saját Mosquitto-példánnyal, a 1884-es porton).

  A  alapeset: 6 gép, QoS 1, hiba nélkül + műszerfal-pillanatkép + összevetés az offline referenciával
  B  üzenetvesztés: QoS 0, 5% mesterséges vesztés a publikálónál
  C  hibainjektálás: érzékelőhiba (M03), kommunikációs kiesés (M04), sémahibás üzenetek
  D  terheléses késleltetésmérés: 100 … 20 000 üzenet/s, QoS 0 és QoS 1

Futtatás:  python kiserletek.py            (kb. 3–4 perc)
Kimenet:   eredmenyek/adatut/<eset>/…, eredmenyek/adatut/kiserletek_osszegzes.json
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import paho.mqtt.client as mqtt

from pdm import adatfolyam as A
from pdm import konfig as K

GYOKER = Path(__file__).resolve().parent
PY = sys.executable
PORT = 1884
MAG = 2026


def mosquitto_utvonal() -> str:
    for jelolt in (shutil.which("mosquitto"), r"C:\Program Files\mosquitto\mosquitto.exe", "/usr/sbin/mosquitto"):
        if jelolt and Path(jelolt).exists():
            return jelolt
    raise SystemExit("A mosquitto nem található – telepítsd (lásd README).")


def py(*args, **kw):
    return subprocess.Popen([PY, "-X", "utf8", *map(str, args)], cwd=GYOKER, **kw)


def eset(nev: str, pub_args: list, sub_args: list | None = None, muszerfal: bool = False, beavatkozas=None) -> dict:
    ki = GYOKER / "eredmenyek" / "adatut" / nev
    if ki.exists():
        shutil.rmtree(ki)
    ki.mkdir(parents=True)
    sub = py("feliratkozo.py", "--port", PORT, "--kimenet", ki, *(sub_args or []),
             stdout=open(ki / "feliratkozo.log", "w", encoding="utf-8"), stderr=subprocess.STDOUT)
    mf = None
    if muszerfal:
        mf = py("muszerfal.py", "--port", PORT, "--mentes", ki / "muszerfal.png", "--idokorlat", 900,
                stdout=open(ki / "muszerfal.log", "w", encoding="utf-8"), stderr=subprocess.STDOUT)
    time.sleep(6.0 if muszerfal else 2.0)
    pub = py("publikalo.py", "--port", PORT, "--naplo", ki, *pub_args,
             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    if beavatkozas:
        beavatkozas()
    pub_ki, _ = pub.communicate()
    sub.wait(timeout=120)
    if mf:
        mf.wait(timeout=120)
    (ki / "publikalo.log").write_text(pub_ki, encoding="utf-8")
    print(f"[{nev}] {pub_ki.strip().splitlines()[-1]}")
    return json.loads((ki / "osszegzes.json").read_text(encoding="utf-8"))


def referencia_osszevetes(nev: str, gepek: int, napok: float, parameterek: dict | None = None) -> dict:
    """A feliratkozó riasztási eseményeit összeveti az offline referenciával, amely PONTOSAN
    azokat a mintákat dolgozza fel, amelyeket a publikáló naplója szerint elküldött."""
    ki = GYOKER / "eredmenyek" / "adatut" / nev
    kuldott = {}
    with open(ki / "kuldott.csv", encoding="utf-8") as f:
        for s in csv.DictReader(f):
            if s["sors"] == "kuldve":
                kuldott.setdefault(s["gep"], []).append((int(s["seq"]), float(s["t_sim_s"]),
                                                         float(s["v_rms"]) if s["v_rms"] else np.nan))
    ref = []
    for gep, mintak in kuldott.items():
        dets = A.detektor_keszlet(parameterek)
        elozo = {d: False for d in dets}
        for seq, t, v in sorted(mintak):
            for d, det in dets.items():
                akt = bool(det.lepes(np.array([v]))[0])
                if akt != elozo[d]:
                    ref.append((gep, d, "BE" if akt else "KI", seq))
                    elozo[d] = akt
    with open(ki / "riasztasok.csv", encoding="utf-8") as f:
        sub = [(s["gep"], s["detektor"], s["tipus"], int(s["seq"])) for s in csv.DictReader(f)] if (ki / "riasztasok.csv").stat().st_size else []
    ref_h, sub_h = set(ref), set(sub)
    return {"referencia_esemeny": len(ref_h), "feliratkozo_esemeny": len(sub_h),
            "csak_referenciaban": sorted(ref_h - sub_h)[:10], "csak_feliratkozonal": sorted(sub_h - ref_h)[:10],
            "egyezik": ref_h == sub_h}


def semahibas_uzenetek():
    """Három szándékosan hibás üzenet a C esetben: nem JSON, hiányzó mértékegység, negatív érték."""
    time.sleep(3.0)
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="hibainjektor")
    c.connect(K.BROKER_HOST, PORT)
    c.loop_start()
    rossz = [b"nem json", json.dumps({"sema": "pdm.rezges.v1", "gep": "M01", "seq": 1, "v_rms": 1.0}).encode(),
             json.dumps({"sema": "pdm.rezges.v1", "gep": "M01", "seq": 10**9, "t_sim_s": 0.0, "t_pub_ns": time.time_ns(),
                         "v_rms": -3.0, "egyseg": "mm/s", "sav_hz": [10, 1000], "fs_hz": 2560.0, "periodus_s": 600.0,
                         "U95": 0.1, "allapot": "OK"}).encode()]
    for r in rossz:
        c.publish(K.tema_rezges("M99"), r, qos=1).wait_for_publish(5)
    c.loop_stop()
    c.disconnect()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csak", default="ABCD", help="mely esetek fussanak (pl. AC)")
    a = ap.parse_args()

    (GYOKER / "eredmenyek" / "adatut").mkdir(parents=True, exist_ok=True)
    log = open(GYOKER / "eredmenyek" / "mosquitto.log", "w", encoding="utf-8")
    broker = subprocess.Popen([mosquitto_utvonal(), "-c", str(GYOKER / "mosquitto" / "mosquitto.conf")],
                              stdout=log, stderr=subprocess.STDOUT)
    time.sleep(1.0)
    osszes_utvonal = GYOKER / "eredmenyek" / "adatut" / "kiserletek_osszegzes.json"
    eredmeny = json.loads(osszes_utvonal.read_text(encoding="utf-8")) if osszes_utvonal.exists() else {}
    try:
        alap = ["--gepek", 6, "--mag", MAG, "--lepes-per-s", 200]
        if "A" in a.csak:
            o = eset("A_alap", alap + ["--qos", 1], ["--qos", 1], muszerfal=True)
            o["referencia"] = referencia_osszevetes("A_alap", 6, 40)
            eredmeny["A_alap"] = o
        if "B" in a.csak:
            o = eset("B_vesztes", alap + ["--qos", 0, "--vesztes", 0.05], ["--qos", 0])
            o["referencia"] = referencia_osszevetes("B_vesztes", 6, 40)
            eredmeny["B_vesztes"] = o
        if "C" in a.csak:
            o = eset("C_hibainjektalas",
                     ["--gepek", 6, "--mag", MAG, "--lepes-per-s", 50, "--qos", 1,
                      "--erzekelo-hiba", "M03:12:12.5", "--kieses", "M04:15:16"],
                     ["--qos", 1, "--watchdog-s", 0.1], beavatkozas=semahibas_uzenetek)
            o["referencia"] = referencia_osszevetes("C_hibainjektalas", 6, 40)
            esemenyek = list(csv.DictReader(open(GYOKER / "eredmenyek" / "adatut" / "C_hibainjektalas" / "esemenyek.csv",
                                                 encoding="utf-8")))
            o["esemenyek"] = [e for e in esemenyek if e["esemeny"] != "LEALLT"]
            eredmeny["C_hibainjektalas"] = o
        if "D" in a.csak:
            d = {}
            for qos in (0, 1):
                for lepes in (20, 200, 1000, 4000):
                    nev = f"D_q{qos}_{lepes * 5}"
                    o = eset(nev, ["--gepek", 5, "--mag", MAG, "--lepes-per-s", lepes, "--max-lepes", 800, "--qos", qos],
                             ["--qos", qos])
                    d[nev] = {"qos": qos, "uzenet_per_s": lepes * 5, "kesleltetes_ms": o["kesleltetes_ms"],
                              "fogadott": o["fogadott"], "elveszett": o["elveszett"]}
            eredmeny["D_terheles"] = d
    finally:
        broker.terminate()
        broker.wait(timeout=10)
    osszes_utvonal.write_text(json.dumps(eredmeny, indent=2, ensure_ascii=False), encoding="utf-8")
    for nev in ("A_alap", "B_vesztes", "C_hibainjektalas"):
        if nev in eredmeny:
            print(nev, "referencia egyezik:", eredmeny[nev]["referencia"]["egyezik"])


if __name__ == "__main__":
    main()
