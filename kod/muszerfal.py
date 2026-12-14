"""Műszerfal: élő megjelenítés a gépek rezgéséről, a zónahatárokról, a riasztásokról és a felügyeleti állapotról.

Élő mód:       python muszerfal.py
Pillanatkép:   python muszerfal.py --mentes muszerfal.png --idokorlat 60   (ablak nélkül, a VEGE üzenetig vagy az időkorlátig gyűjt)
"""
from __future__ import annotations

import argparse
import json
import threading
from collections import defaultdict

import matplotlib

from pdm import konfig as K

JELOLOK = {"fix": ("s", "fix küszöb"), "iso_alap": ("^", "ISO-alapérték + 25%"), "ewma": ("o", "EWMA")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=K.BROKER_HOST)
    ap.add_argument("--port", type=int, default=K.BROKER_PORT)
    ap.add_argument("--mentes", default=None, help="PNG-fájl; megadása esetén nincs ablak")
    ap.add_argument("--idokorlat", type=float, default=600.0)
    ap.add_argument("--gepek", type=int, default=6, help="ennyi panel jelenik meg")
    a = ap.parse_args()
    if a.mentes:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import paho.mqtt.client as mqtt

    zar = threading.Lock()
    adat = defaultdict(lambda: ([], []))
    riasztas = defaultdict(list)
    allapot = defaultdict(lambda: "–")
    vege = threading.Event()

    def on_connect(c, u, f, rc, p):
        c.subscribe([(f"{K.TEMA_GYOKER}/+/rezges/v_rms", 1), (f"{K.TEMA_GYOKER}/+/riasztas/+", 1),
                     (f"{K.TEMA_GYOKER}/+/allapot", 1), (f"{K.TEMA_GYOKER}/+/felugyelet", 1), (K.TEMA_VEZERLES, 1)])

    def on_message(c, u, m):
        if m.topic == K.TEMA_VEZERLES:
            vege.set()
            return
        if m.retain:
            return
        try:
            d = json.loads(m.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        gep = m.topic[len(K.TEMA_GYOKER) + 1:].split("/")[0]
        with zar:
            if "/rezges/" in m.topic:
                if d.get("v_rms") is not None:
                    adat[gep][0].append(d["t_sim_s"] / 86400.0)
                    adat[gep][1].append(d["v_rms"])
                allapot[gep] = "érzékelőhiba" if d.get("allapot") == "ERZEKELO_HIBA" else "üzemel"
            elif "/riasztas/" in m.topic and d.get("tipus") == "BE":
                riasztas[gep].append((d["detektor"], d["t_sim_s"] / 86400.0, d["v_rms"]))
            elif m.topic.endswith("/allapot") and d.get("allapot") == "LEALLT":
                allapot[gep] = "LEÁLLT (C/D)"
            elif m.topic.endswith("/felugyelet"):
                allapot[gep] = "ADATKIESÉS"

    kliens = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="muszerfal")
    kliens.on_connect = on_connect
    kliens.on_message = on_message
    kliens.connect(a.host, a.port, keepalive=10)
    kliens.loop_start()

    sorok = (a.gepek + 2) // 3
    fig, tengelyek = plt.subplots(sorok, 3, figsize=(12, 3.0 * sorok), sharey=True, squeeze=False)
    tengelyek = tengelyek.ravel()

    def rajzol():
        with zar:
            gepek = sorted(adat)[: a.gepek]
            for ax in tengelyek:
                ax.clear()
            for ax, gep in zip(tengelyek, gepek):
                t, v = adat[gep]
                ax.plot(t, v, color="0.35", lw=0.6)
                for h, st in ((K.ZONA_BC, "--"), (K.ZONA_CD, "-")):
                    ax.axhline(h, color="0.1", ls=st, lw=0.8)
                for det, tr, vr in riasztas[gep]:
                    jel, _ = JELOLOK[det]
                    ax.plot(tr, vr, jel, mfc="white", mec="black", ms=7)
                ax.set_title(f"{gep} – {allapot[gep]}", fontsize=9)
                ax.set_ylim(0, 8)
                ax.grid(alpha=0.3)
            for ax in tengelyek[-3:]:
                ax.set_xlabel("üzemi idő [nap]")
            for ax in tengelyek[::3]:
                ax.set_ylabel("v RMS [mm/s]")
        kezelok = [plt.Line2D([], [], ls="", marker=JELOLOK[d][0], mfc="white", mec="black", label=JELOLOK[d][1])
                   for d in JELOLOK] + [plt.Line2D([], [], color="0.1", ls="--", label="B/C határ 2,8 mm/s"),
                                         plt.Line2D([], [], color="0.1", ls="-", label="C/D határ 7,1 mm/s")]
        fig.legend(handles=kezelok, loc="lower center", ncol=5, fontsize=8, frameon=False)
        fig.tight_layout(rect=(0, 0.06, 1, 1))

    if a.mentes:
        vege.wait(timeout=a.idokorlat)
        rajzol()
        fig.savefig(a.mentes, dpi=200)
    else:
        plt.ion()
        while not vege.is_set() and plt.fignum_exists(fig.number):
            rajzol()
            plt.pause(1.0)
        rajzol()
        plt.ioff()
        plt.show()
    kliens.loop_stop()
    kliens.disconnect()


if __name__ == "__main__":
    main()
