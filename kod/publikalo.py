"""Publikáló: a szimulált gépflotta rezgésméréseit küldi MQTT-n (a peremeszköz szerepe).

Példa:
  python publikalo.py --gepek 6 --lepes-per-s 200 --qos 1
  python publikalo.py --qos 0 --vesztes 0.05                     # 5% mesterséges üzenetvesztés
  python publikalo.py --erzekelo-hiba M03:12:12.5 --kieses M04:15:15.3

Egy szimulációs lépés 10 perc üzemi időnek felel meg; a --lepes-per-s gyorsítja az időt.
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np
import paho.mqtt.client as mqtt

from pdm import adatfolyam as A
from pdm import konfig as K
from pdm import modell as M
from pdm import uzenet as U


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=K.BROKER_HOST)
    ap.add_argument("--port", type=int, default=K.BROKER_PORT)
    ap.add_argument("--gepek", type=int, default=6)
    ap.add_argument("--mag", type=int, default=2026)
    ap.add_argument("--napok", type=float, default=40.0)
    ap.add_argument("--lepes-per-s", type=float, default=200.0, help="szimulációs lépés / valós másodperc")
    ap.add_argument("--max-lepes", type=int, default=None, help="ennyi lépés után leáll (terheléses méréshez)")
    ap.add_argument("--qos", type=int, choices=[0, 1, 2], default=1)
    ap.add_argument("--vesztes", type=float, default=0.0, help="mesterséges üzenetvesztés valószínűsége")
    ap.add_argument("--erzekelo-hiba", action="append", default=[], help="GEP:KEZD_NAP:VEG_NAP – érvénytelen mérés")
    ap.add_argument("--kieses", action="append", default=[], help="GEP:KEZD_NAP:VEG_NAP – kommunikációs kiesés")
    ap.add_argument("--hullamforma", action="store_true", help="az RMS-t minden mintánál 1 s-os gyorsulásjelből számolja")
    ap.add_argument("--naplo", default=None, help="a küldési napló (CSV) mappája")
    a = ap.parse_args()

    erzekelo_hibak = [A.Ablak.ertelmez(s) for s in a.erzekelo_hiba]
    kiesesek = [A.Ablak.ertelmez(s) for s in a.kieses]
    flotta, sim = A.letrehoz(a.gepek, a.mag, a.napok)
    vesztes_rng = np.random.default_rng(a.mag + 99)   # külön folyam: a mérések nem változnak tőle
    hf_rng = np.random.default_rng(a.mag + 7)

    kliens = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"publikalo-{a.mag}")
    kliens.max_queued_messages_set(0)
    kliens.max_inflight_messages_set(1000)
    kliens.will_set(K.tema_allapot("publikalo"), json.dumps({"allapot": "OFFLINE"}), qos=1, retain=True)
    kliens.connect(a.host, a.port, keepalive=10)
    kliens.loop_start()
    kliens.publish(K.tema_allapot("publikalo"), json.dumps({"allapot": "ONLINE"}), qos=1, retain=True)
    for gep in flotta.azonositok:
        kliens.publish(K.tema_allapot(gep), json.dumps({"allapot": "UZEMEL", "t_sim_s": 0.0}), qos=1, retain=True)

    naplo_sorok = []
    statisztika = {"kuldott": 0, "vesztes": 0, "kieses": 0, "erzekelo_hiba": 0}
    utolso = int(min(np.max(sim.tf_idx), len(sim.t_nap) - 1))
    if a.max_lepes is not None:
        utolso = min(utolso, a.max_lepes - 1)
    periodus = 1.0 / a.lepes_per_s
    leallt = set()
    kezdet = time.perf_counter()
    for k in range(utolso + 1):
        cel = kezdet + k * periodus
        varakozas = cel - time.perf_counter()
        if varakozas > 0:
            time.sleep(varakozas)
        t_sim_s = k * K.MERESI_PERIODUS_S
        for i, gep in enumerate(flotta.azonositok):
            if gep in leallt:
                continue
            if k >= sim.tf_idx[i]:
                # a rezgésvédelem leállítja a gépet: ez a fizikai meghibásodás eseménye
                kliens.publish(K.tema_allapot(gep), json.dumps({"allapot": "LEALLT", "t_sim_s": t_sim_s,
                                                                "ok": "C/D zónahatár (7,1 mm/s)"}), qos=1, retain=True)
                leallt.add(gep)
                continue
            v = A.ertek(sim, flotta, k, i, erzekelo_hibak)
            if v is not None and a.hullamforma:
                v_hiba = float(sim.v_hiba[k, i])
                v_ok = float(np.sqrt(max(sim.v_valodi[k, i] ** 2 - v_hiba ** 2, 0.0)))
                v = round(M.v_rms_hullamformabol(M.hullamforma(v_ok, v_hiba, hf_rng)) * (1 + flotta.kal_hiba[i]), 4)
            sors = "kuldve"
            if any(ab.tartalmaz(gep, sim.t_nap[k]) for ab in kiesesek):
                sors = "kieses"
            elif vesztes_rng.random() < a.vesztes:
                sors = "vesztes"
            if v is None:
                statisztika["erzekelo_hiba"] += 1
            if sors == "kuldve":
                kliens.publish(K.tema_rezges(gep), U.rezges_uzenet(gep, k, t_sim_s, time.time_ns(), v), qos=a.qos)
                statisztika["kuldott"] += 1
            else:
                statisztika[sors] += 1
            if a.naplo:
                naplo_sorok.append((gep, k, t_sim_s, v, sors))
    eltelt = time.perf_counter() - kezdet

    time.sleep(0.5)
    kliens.publish(K.TEMA_VEZERLES, json.dumps({"parancs": "VEGE", "statisztika": statisztika}), qos=1).wait_for_publish(5)
    kliens.publish(K.tema_allapot("publikalo"), json.dumps({"allapot": "OFFLINE"}), qos=1, retain=True).wait_for_publish(5)
    kliens.loop_stop()
    kliens.disconnect()

    if a.naplo:
        Path(a.naplo).mkdir(parents=True, exist_ok=True)
        with open(Path(a.naplo) / "kuldott.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["gep", "seq", "t_sim_s", "v_rms", "sors"])
            w.writerows(naplo_sorok)
    print(json.dumps({"statisztika": statisztika, "lepesek": utolso + 1, "eltelt_s": round(eltelt, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
