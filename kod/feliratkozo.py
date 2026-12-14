"""Feliratkozó: állapotértelmezés, anomáliadetektálás és riasztás (a felügyeleti oldal).

Feladatai:
  * sémaellenőrzés (szám jelentés nélkül nem kerül feldolgozásra),
  * üzenetvesztés felismerése a sorszámokból, kiesés felismerése őrzőidőzítővel (watchdog),
  * érzékelőhiba elkülönítése a riasztástól,
  * három detektor párhuzamos futtatása, a riasztás publikálása (retained, QoS 1),
  * késleltetésmérés (publikálás -> fogadás, fogadás -> riasztás), naplók és összegzés.

Példa:  python feliratkozo.py --kimenet eredmenyek/adatut/proba
A publikáló VEGE üzenetére (vagy --idokorlat után) leáll és kiírja az összegzést.
"""
from __future__ import annotations

import argparse
import csv
import json
import threading
import time
from pathlib import Path

import numpy as np
import paho.mqtt.client as mqtt

from pdm import adatfolyam as A
from pdm import konfig as K
from pdm import uzenet as U


class GepAllapot:
    def __init__(self, gep: str, parameterek: dict):
        self.gep = gep
        self.detektorok = A.detektor_keszlet(parameterek)
        self.riaszt = {nev: False for nev in self.detektorok}
        self.utolso_seq = None
        self.utolso_fogadas = time.monotonic()
        self.allapot = "UZEMEL"
        self.fogadott = 0
        self.elveszett = 0
        self.ervenytelen_ertek = 0
        self.t_leallas_s = None


class Feliratkozo:
    def __init__(self, a):
        self.a = a
        self.zar = threading.Lock()
        self.gepek: dict[str, GepAllapot] = {}
        self.sorok = []         # fogadott mérések
        self.riasztasok = []    # riasztási események
        self.esemenyek = []     # felügyeleti események (kiesés, helyreállás, érzékelőhiba, leállás)
        self.semahibak = 0
        self.kesleltetes_ms = []
        self.feldolgozas_ms = []
        self.vege = threading.Event()
        self.parameterek = {"fix": a.fix, "iso_alap": a.iso_delta, "ewma": a.ewma_L}
        self.kliens = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="feliratkozo")
        self.kliens.on_connect = self.on_connect
        self.kliens.on_message = self.on_message

    # --- MQTT ---------------------------------------------------------------------------------
    def on_connect(self, kliens, userdata, flags, reason_code, properties):
        kliens.subscribe([(f"{K.TEMA_GYOKER}/+/rezges/v_rms", self.a.qos),
                          (f"{K.TEMA_GYOKER}/+/allapot", 1),
                          (K.TEMA_VEZERLES, 1)])

    def gep(self, nev: str) -> GepAllapot:
        if nev not in self.gepek:
            self.gepek[nev] = GepAllapot(nev, self.parameterek)
        return self.gepek[nev]

    def on_message(self, kliens, userdata, uzenet):
        t_recv = time.time_ns()
        if uzenet.topic == K.TEMA_VEZERLES:
            self.vege.set()
            return
        if uzenet.topic.endswith("/allapot"):
            self.allapot_uzenet(uzenet)
            return
        try:
            adat = U.olvas(uzenet.payload)
        except ValueError as e:
            with self.zar:
                self.semahibak += 1
                self.esemenyek.append({"gep": "?", "esemeny": "SEMAHIBA", "t_sim_s": None, "reszlet": str(e)})
            return
        with self.zar:
            self.meres(adat, t_recv)

    def allapot_uzenet(self, uzenet):
        gep = uzenet.topic.split("/")[-2]
        if gep == "publikalo":
            return
        try:
            adat = json.loads(uzenet.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        if uzenet.retain:          # egy korábbi futás megőrzött üzenete – nem erre a futásra vonatkozik
            return
        if adat.get("allapot") == "LEALLT":
            with self.zar:
                g = self.gep(gep)
                g.allapot = "LEALLT"
                g.t_leallas_s = adat.get("t_sim_s")
                self.esemenyek.append({"gep": gep, "esemeny": "LEALLT", "t_sim_s": g.t_leallas_s, "reszlet": adat.get("ok")})

    # --- Feldolgozás ---------------------------------------------------------------------------
    def meres(self, adat: dict, t_recv: int):
        g = self.gep(adat["gep"])
        seq = adat["seq"]
        if g.allapot == "ADATKIESES":
            self.esemenyek.append({"gep": g.gep, "esemeny": "HELYREALLT", "t_sim_s": adat["t_sim_s"],
                                   "reszlet": f"kimaradt minták: {seq - g.utolso_seq - 1 if g.utolso_seq is not None else 0}"})
            g.allapot = "UZEMEL"
        if g.utolso_seq is not None and seq > g.utolso_seq + 1:
            g.elveszett += seq - g.utolso_seq - 1
        g.utolso_seq = seq if g.utolso_seq is None else max(g.utolso_seq, seq)
        g.utolso_fogadas = time.monotonic()
        g.fogadott += 1
        kesl = (t_recv - adat["t_pub_ns"]) / 1e6
        self.kesleltetes_ms.append(kesl)

        if adat["allapot"] == "ERZEKELO_HIBA":
            g.ervenytelen_ertek += 1
            if g.allapot != "ERZEKELO_HIBA":
                self.esemenyek.append({"gep": g.gep, "esemeny": "ERZEKELO_HIBA", "t_sim_s": adat["t_sim_s"], "reszlet": ""})
            g.allapot = "ERZEKELO_HIBA"
            x = np.array([np.nan])
        else:
            if g.allapot == "ERZEKELO_HIBA":
                self.esemenyek.append({"gep": g.gep, "esemeny": "ERZEKELO_RENDBEN", "t_sim_s": adat["t_sim_s"], "reszlet": ""})
                g.allapot = "UZEMEL"
            x = np.array([adat["v_rms"]])

        allapotok = {}
        for nev, det in g.detektorok.items():
            aktiv = bool(det.lepes(x)[0])
            allapotok[nev] = aktiv
            if aktiv != g.riaszt[nev]:
                g.riaszt[nev] = aktiv
                kuszob = float(det.kuszob_aktualis()[0])
                riasztas = {"gep": g.gep, "detektor": nev, "tipus": "BE" if aktiv else "KI", "seq": seq,
                            "t_sim_s": adat["t_sim_s"], "v_rms": adat["v_rms"], "egyseg": "mm/s",
                            "kuszob": round(kuszob, 4)}
                self.kliens.publish(K.tema_riasztas(g.gep) + f"/{nev}", json.dumps(riasztas), qos=1, retain=True)
                t_ki = time.time_ns()
                self.feldolgozas_ms.append((t_ki - t_recv) / 1e6)
                riasztas["kesleltetes_ms"] = round((t_ki - adat["t_pub_ns"]) / 1e6, 3)
                self.riasztasok.append(riasztas)
        self.sorok.append((g.gep, seq, adat["t_sim_s"], adat["v_rms"], adat["U95"], adat["t_pub_ns"], t_recv,
                           int(allapotok["fix"]), int(allapotok["iso_alap"]), int(allapotok["ewma"])))

    def orzo(self):
        """Watchdog: ha egy gépről a vártnál tovább nem jön adat, ADATKIESES állapotba teszi."""
        while not self.vege.is_set():
            most = time.monotonic()
            with self.zar:
                for g in self.gepek.values():
                    if g.allapot in ("UZEMEL", "ERZEKELO_HIBA") and most - g.utolso_fogadas > self.a.watchdog_s:
                        g.allapot = "ADATKIESES"
                        t_sim = (g.utolso_seq or 0) * K.MERESI_PERIODUS_S
                        self.esemenyek.append({"gep": g.gep, "esemeny": "ADATKIESES", "t_sim_s": t_sim,
                                               "reszlet": f"{self.a.watchdog_s} s óta nincs adat"})
                        self.kliens.publish(f"{K.TEMA_GYOKER}/{g.gep}/felugyelet",
                                            json.dumps({"allapot": "ADATKIESES", "utolso_seq": g.utolso_seq}),
                                            qos=1, retain=True)
            time.sleep(0.02)

    # --- Futtatás -------------------------------------------------------------------------------
    def fut(self):
        self.kliens.connect(self.a.host, self.a.port, keepalive=10)
        self.kliens.loop_start()
        szal = threading.Thread(target=self.orzo, daemon=True)
        szal.start()
        self.vege.wait(timeout=self.a.idokorlat)
        time.sleep(0.3)
        self.kliens.loop_stop()
        self.kliens.disconnect()
        self.ment()

    def ment(self):
        ki = Path(self.a.kimenet)
        ki.mkdir(parents=True, exist_ok=True)
        with open(ki / "fogadott.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["gep", "seq", "t_sim_s", "v_rms", "U95", "t_pub_ns", "t_recv_ns", "fix", "iso_alap", "ewma"])
            w.writerows(self.sorok)
        for nev, lista in (("riasztasok", self.riasztasok), ("esemenyek", self.esemenyek)):
            with open(ki / f"{nev}.csv", "w", newline="", encoding="utf-8") as f:
                if lista:
                    w = csv.DictWriter(f, fieldnames=list(lista[0].keys()))
                    w.writeheader()
                    w.writerows(lista)
        kesl = np.array(self.kesleltetes_ms) if self.kesleltetes_ms else np.array([np.nan])
        feld = np.array(self.feldolgozas_ms) if self.feldolgozas_ms else np.array([np.nan])
        gepek = {}
        for g in self.gepek.values():
            elore = {}
            for nev in A.DETEKTOR_NEVEK:
                # üzemi (ground truth nélküli) definíció: a leállásig tartó riasztás kezdete
                be = [r for r in self.riasztasok if r["gep"] == g.gep and r["detektor"] == nev]
                if g.t_leallas_s is not None and be and be[-1]["tipus"] == "BE":
                    elore[nev] = round((g.t_leallas_s - be[-1]["t_sim_s"]) / 3600.0, 2)
                else:
                    elore[nev] = None
            gepek[g.gep] = {"fogadott": g.fogadott, "elveszett": g.elveszett, "ervenytelen_ertek": g.ervenytelen_ertek,
                            "t_leallas_s": g.t_leallas_s, "elorejelzes_h": elore,
                            "teves_riasztas": {nev: sum(1 for r in self.riasztasok if r["gep"] == g.gep and r["detektor"] == nev
                                                        and r["tipus"] == "BE") - (1 if elore[nev] is not None else 0)
                                               for nev in A.DETEKTOR_NEVEK}}
        osszegzes = {
            "parameterek": self.parameterek, "qos": self.a.qos, "semahibak": self.semahibak,
            "fogadott": int(sum(g.fogadott for g in self.gepek.values())),
            "elveszett": int(sum(g.elveszett for g in self.gepek.values())),
            "kesleltetes_ms": {"p50": float(np.nanpercentile(kesl, 50)), "p95": float(np.nanpercentile(kesl, 95)),
                               "p99": float(np.nanpercentile(kesl, 99)), "max": float(np.nanmax(kesl)),
                               "atlag": float(np.nanmean(kesl))},
            "feldolgozas_ms": {"p50": float(np.nanpercentile(feld, 50)), "p99": float(np.nanpercentile(feld, 99)),
                               "max": float(np.nanmax(feld))},
            "gepek": gepek,
        }
        (ki / "osszegzes.json").write_text(json.dumps(osszegzes, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: osszegzes[k] for k in ("fogadott", "elveszett", "semahibak", "kesleltetes_ms")}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=K.BROKER_HOST)
    ap.add_argument("--port", type=int, default=K.BROKER_PORT)
    ap.add_argument("--qos", type=int, choices=[0, 1, 2], default=1)
    ap.add_argument("--fix", type=float, default=K.ZONA_BC, help="fix küszöb [mm/s]")
    ap.add_argument("--iso-delta", type=float, default=K.ISO_ALAP_DELTA, help="ISO-alapú küszöb többlete [mm/s]")
    ap.add_argument("--ewma-L", type=float, default=40.0, help="EWMA küszöbszorzó [-]")
    ap.add_argument("--watchdog-s", type=float, default=0.5, help="kiesésjelzés ennyi valós másodperc csend után")
    ap.add_argument("--idokorlat", type=float, default=3600.0)
    ap.add_argument("--kimenet", default="eredmenyek/adatut/proba")
    Feliratkozo(ap.parse_args()).fut()


if __name__ == "__main__":
    main()
