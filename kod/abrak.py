"""A dolgozat ábráinak előállítása a mérési eredményekből (szürkeárnyalatban is olvasható jelölésekkel).

Futtatás:  python abrak.py   (előtte: monte_carlo.py, gazdasag.py, kiserletek.py)
Kimenet:   ../dolgozat/abrak/*.png
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyBboxPatch

from pdm import detektorok as D
from pdm import konfig as K
from pdm import modell as M

GY = Path(__file__).resolve().parent
ER = GY / "eredmenyek"
KI = GY.parent / "dolgozat" / "abrak"
MAG = 2026
MUNKAPONT = {"fix": 4.0, "iso_alap": 2.0, "ewma": 40.0}

# validált kategorikus paletta (1–3. hely) + jelölő + vonaltípus a szürkeárnyalatos olvashatóságért
STILUS = {
    "fix": dict(color="#2a78d6", marker="s", ls="-", nev="fix küszöb"),
    "iso_alap": dict(color="#eb6834", marker="^", ls="--", nev="ISO-alapérték + Δ"),
    "ewma": dict(color="#1baf7a", marker="o", ls="-.", nev="EWMA (λ = 0,01)"),
}
SZOVEG = "#0b0b0b"
MASODLAGOS = "#52514e"
RACS = "#d9d8d4"

plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 9,
    "axes.edgecolor": MASODLAGOS, "axes.labelcolor": SZOVEG, "xtick.color": MASODLAGOS, "ytick.color": MASODLAGOS,
    "axes.grid": True, "grid.color": RACS, "grid.linewidth": 0.6, "axes.spines.top": False, "axes.spines.right": False,
    "lines.linewidth": 1.6, "hatch.color": "#9c9b97", "legend.frameon": False, "savefig.dpi": 220, "axes.formatter.use_locale": False,
})
SZEL = 6.3  # hüvelyk, a szedéstükör szélessége


def tizedes(ax):
    """Magyar tizedesvessző a tengelyfeliratokon."""
    from matplotlib.ticker import FuncFormatter
    f = FuncFormatter(lambda x, _: f"{x:g}".replace(".", ","))
    ax.xaxis.set_major_formatter(f)
    ax.yaxis.set_major_formatter(f)


def ment(fig, nev):
    KI.mkdir(parents=True, exist_ok=True)
    fig.savefig(KI / nev, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  ->", nev)


# ------------------------------------------------------------------------------------------------
def doboz(ax, x, y, w, h, szoveg, osztaly, kitoltes="white", minta=None):
    p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=kitoltes, ec=SZOVEG, lw=1.0,
                       hatch=minta)
    ax.add_patch(p)
    hatter = dict(boxstyle="round,pad=0.12", fc="white", ec="none") if minta else None
    ax.text(x + w / 2, y + h / 2 + 0.07, szoveg, ha="center", va="center", fontsize=8.5, color=SZOVEG, bbox=hatter)
    ax.text(x + w / 2, y + 0.14, osztaly, ha="center", va="center", fontsize=7, color=MASODLAGOS, style="italic", bbox=hatter)


def nyil(ax, a, b, ls="-", szoveg=None, eltol=(0, 0.12), szin=SZOVEG):
    ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", color=szin, lw=1.1, ls=ls, shrinkA=2, shrinkB=2))
    if szoveg:
        ax.text((a[0] + b[0]) / 2 + eltol[0], (a[1] + b[1]) / 2 + eltol[1], szoveg, ha="center", fontsize=7, color=MASODLAGOS)


def abra_cps():
    fig, ax = plt.subplots(figsize=(SZEL, 3.9))
    ax.set_xlim(0, 12.6)
    ax.set_ylim(-0.2, 6.4)
    ax.axis("off")
    ax.add_patch(plt.Rectangle((0.15, 0.75), 12.3, 4.55, fill=False, ls="--", lw=1.2, ec=SZOVEG))
    ax.text(12.35, 5.05, "rendszerhatár", fontsize=8, color=SZOVEG, style="italic", ha="right")
    F = "#ecebe7"
    w, h, y = 1.85, 1.2, 3.1
    xs = [0.35, 2.85, 5.35, 7.85, 10.35]
    doboz(ax, xs[0], y, w, h, "motor +\n6205 csapágy", "fizikai", F)
    doboz(ax, xs[1], y, w, h, "gyorsulás-\nérzékelő", "jelátalakító", "#f6f6f4", "////")
    doboz(ax, xs[2], y, w, h, "peremeszköz\n(RMS + MQTT)", "logikai")
    doboz(ax, xs[3], y, w, h, "Mosquitto\nbróker", "logikai")
    doboz(ax, xs[4], y, w, h, "feliratkozó\n(detektorok)", "logikai")
    doboz(ax, xs[4], 1.0, w, h, "műszerfal,\nriasztás", "logikai")
    doboz(ax, 6.6, 1.0, 2.6, h, "karbantartó,\nműszakvezető", "emberi", "#f6f6f4", "....")
    doboz(ax, 2.85, 1.0, 2.6, h, "tervezett csere\n(szerelés)", "emberi → fizikai", F)
    for x, t in ((0.35, "terhelés, üzemi epizódok"), (3.2, "villamos hálózat")):
        ax.text(x + 1.25, 5.85, t, ha="center", va="center", fontsize=7.5, color=MASODLAGOS,
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=MASODLAGOS, lw=0.6, ls=":"))
    ax.text(7.9, 0.15, "ERP, alkatrész-beszerzés", ha="center", va="center", fontsize=7.5, color=MASODLAGOS,
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=MASODLAGOS, lw=0.6, ls=":"))
    nyil(ax, (1.0, 5.6), (1.0, 4.32), ls=":")
    nyil(ax, (2.9, 5.6), (1.95, 4.32), ls=":")
    nyil(ax, (7.9, 0.38), (7.9, 1.0), ls=":")
    cimkek = ["rezgés", "a(t)", "MQTT", "TCP"]
    for i in range(4):
        nyil(ax, (xs[i] + w, y + h / 2), (xs[i + 1], y + h / 2))
        ax.text(xs[i] + w + 0.325, y + h + 0.12, cimkek[i], ha="center", fontsize=7, color=MASODLAGOS)
    nyil(ax, (xs[4] + w / 2, y), (xs[4] + w / 2, 2.2), szoveg="riasztás", eltol=(0.5, -0.05))
    nyil(ax, (xs[4], 1.6), (9.2, 1.6), ls="--", szoveg="döntés", eltol=(0, 0.1))
    nyil(ax, (6.6, 1.6), (5.45, 1.6), ls="--", szoveg="munkalap", eltol=(0, 0.1))
    nyil(ax, (3.4, 2.2), (1.3, 3.1), ls=(0, (1, 1.5)), szoveg="beavatkozás", eltol=(-0.75, -0.25))
    ax.text(12.4, 5.85, "─  információ    – –  döntés    ···  beavatkozás / külső hatás", ha="right", fontsize=7.5,
            color=MASODLAGOS)
    ment(fig, "01_cps_rendszerhatar.png")


def abra_adatut():
    fig, ax = plt.subplots(figsize=(SZEL, 2.6))
    ax.set_xlim(0, 12.6)
    ax.set_ylim(0, 4.2)
    ax.axis("off")
    elemek = [(0.2, "szimulált\nrezgésjel", "modell.py"), (2.3, "publikáló", "publikalo.py"),
              (4.4, "közvetítő", "Mosquitto 2.1"), (6.5, "feliratkozó", "feliratkozo.py"),
              (8.6, "állapot-\nértelmezés", "3 detektor"), (10.7, "műszerfal /\nriasztás", "muszerfal.py")]
    for x, t, s in elemek:
        doboz(ax, x, 2.9, 1.65, 1.2, t, s)
    for i in range(5):
        nyil(ax, (elemek[i][0] + 1.65, 3.5), (elemek[i + 1][0], 3.5))
    sorok = [
        "sze/ipar40/csarnok1/{gép}/rezges/v_rms    QoS 1 · 10 percenként · JSON: v_rms [mm/s], U95, sáv, fs, seq, t_pub_ns",
        "sze/ipar40/csarnok1/{gép}/allapot         QoS 1 · retained · UZEMEL / LEALLT (rezgésvédelem)",
        "sze/ipar40/csarnok1/{gép}/riasztas/{det}  QoS 1 · retained · BE / KI, küszöb, érték",
        "sze/ipar40/csarnok1/{gép}/felugyelet      QoS 1 · retained · ADATKIESES (watchdog)",
        "sze/ipar40/csarnok1/publikalo/allapot     QoS 1 · retained · ONLINE / OFFLINE (Last Will)",
    ]
    for i, s in enumerate(sorok):
        ax.text(0.25, 2.35 - i * 0.42, s, fontsize=7.2, family="monospace", color=SZOVEG)
    ment(fig, "02_adatut_temak.png")


def abra_meresi_lanc():
    rng = np.random.default_rng(3)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(SZEL, 2.6))
    for v_hiba, c, ls, cimke in ((0.0, MASODLAGOS, "-", "egészséges (1,2 mm/s)"), (2.5, "#2a78d6", "-", "kopott csapágy (+2,5 mm/s a hibafrekvenciákon)")):
        a = M.hullamforma(1.2, v_hiba, rng, ablak_s=4.0)
        fr, V = M.sebessegspektrum(a)
        a1.plot(fr, V, color=c, lw=0.9, ls=ls, label=cimke)
    for f, t in ((K.F_FORGAS_HZ, "1×"), (2 * K.F_FORGAS_HZ, "2×"), (K.F_BPFO_HZ, "BPFO"), (2 * K.F_BPFO_HZ, "2·BPFO"), (3 * K.F_BPFO_HZ, "3·BPFO")):
        a1.annotate(t, (f, 0.02), xytext=(f, 2.75), ha="center", fontsize=7, color=MASODLAGOS,
                    arrowprops=dict(arrowstyle="-", color=RACS, lw=0.6))
    a1.set_xlim(0, 300)
    a1.set_ylim(0, 3.0)
    a1.set_xlabel("frekvencia [Hz]")
    a1.set_ylabel("rezgéssebesség [mm/s RMS]")
    a1.set_title("(a) fs = 2560 Hz", fontsize=9)
    a1.legend(fontsize=7, loc="upper right", bbox_to_anchor=(1.0, 0.85))
    a = M.hullamforma(1.2, 2.5, rng, fs=200.0, ablak_s=4.0)
    fr, V = M.sebessegspektrum(a, 200.0)
    a2.plot(fr, V, color="#eb6834", lw=0.9)
    f_al = 200 - 2 * K.F_BPFO_HZ
    a2.annotate(f"álcsúcs: 2·BPFO → {f_al:.1f} Hz".replace(".", ","), (f_al + 0.6, 2.95),
                xytext=(29, 2.45), fontsize=7, bbox=dict(fc="white", ec="none", pad=0.5), arrowprops=dict(arrowstyle="->", color=SZOVEG, lw=0.7))
    a2.annotate(f"3·BPFO → {265.2 - 200:.1f} Hz".replace(".", ","), (66.0, 2.95),
                xytext=(68, 2.15), fontsize=7, bbox=dict(fc="white", ec="none", pad=0.5), arrowprops=dict(arrowstyle="->", color=SZOVEG, lw=0.7))
    a2.annotate("BPFO (valódi)", (88.4, 1.84), xytext=(72, 1.45), fontsize=7, arrowprops=dict(arrowstyle="->", color=SZOVEG, lw=0.7))
    a2.set_xlim(0, 100)
    a2.set_ylim(0, 3.0)
    a2.set_xlabel("frekvencia [Hz]")
    a2.set_title("(b) fs = 200 Hz, élsimító szűrő nélkül", fontsize=9)
    for ax in (a1, a2):
        tizedes(ax)
    fig.tight_layout()
    ment(fig, "03_meresi_lanc_spektrum.png")


def flotta_es_sim():
    fl = M.flotta_generalas(400, MAG)
    return fl, M.szimulal(fl, 40.0, MAG)


def abra_pelda_futas(fl, sim):
    i = int(np.argmin(np.abs(fl.v_alap - 1.0) + 10 * (np.abs(fl.t_kezdet_nap - 14) > 3)))
    X = sim.v_meres[:, [i]]
    kim = {}
    dets = {"fix": D.FixKuszob(1, MUNKAPONT["fix"]), "iso_alap": D.IsoAlapKuszob(1, MUNKAPONT["iso_alap"]),
            "ewma": D.EwmaDetektor(1, MUNKAPONT["ewma"])}
    z = np.full(len(X), np.nan)
    for nev, det in dets.items():
        akt = np.zeros(len(X), bool)
        for k in range(len(X)):
            akt[k] = det.lepes(X[k])[0]
            if nev == "ewma":
                z[k] = det.z[0]
        kim[nev] = akt
    tf = sim.tf_idx[i]
    t = sim.t_nap[: tf + 1]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(SZEL, 2.8), gridspec_kw={"width_ratios": [1.5, 1]}, sharey=True)
    for ax in (a1, a2):
        ax.plot(t, X[: tf + 1, 0], color="#b5b4af", lw=0.5, label="mért RMS")
        ax.plot(t, z[: tf + 1], color=STILUS["ewma"]["color"], lw=1.6, label="EWMA z")
        ax.axhline(MUNKAPONT["fix"], color=STILUS["fix"]["color"], ls="-", lw=1.2, label="fix küszöb (4,0)")
        ax.axhline(dets["iso_alap"].kuszob_aktualis()[0], color=STILUS["iso_alap"]["color"], ls="--", lw=1.2,
                   label="alapérték + 2,0")
        ax.axhline(dets["ewma"].kuszob_aktualis()[0], color=STILUS["ewma"]["color"], ls="-.", lw=1.2, label="EWMA-küszöb (L = 40)")
        ax.axvline(fl.t_kezdet_nap[i], color=SZOVEG, ls=":", lw=0.9)
        ax.axvline(t[-1], color=SZOVEG, ls="-", lw=0.9)
        for nev, akt in kim.items():
            j = np.nonzero(akt[: tf + 1] & (sim.t_nap[: tf + 1] >= fl.t_kezdet_nap[i]))[0]
            if len(j):
                s = STILUS[nev]
                ax.plot(t[j[0]], X[j[0], 0], s["marker"], ms=8, mfc="white", mec=s["color"], mew=1.8, zorder=5)
        ax.set_xlabel("üzemi idő [nap]")
        tizedes(ax)
    a1.set_ylabel("rezgéssebesség [mm/s RMS]")
    a1.set_ylim(0, 7.6)
    a1.text(fl.t_kezdet_nap[i] - 0.3, 6.9, "kopás kezdete", ha="right", fontsize=7, color=MASODLAGOS)
    a1.text(t[-1] - 0.3, 7.25, "C/D határ: leállás", ha="right", fontsize=7, color=MASODLAGOS)
    a2.set_xlim(t[-1] - 5, t[-1] + 0.2)
    a1.legend(fontsize=6.8, loc="upper left", ncol=1)
    a1.set_title(f"(a) teljes futás – {fl.azonositok[i]}, alapszint {fl.v_alap[i]:.2f} mm/s".replace(".", ","), fontsize=9)
    a2.set_title("(b) az utolsó 5 nap; jelölő = első riasztás", fontsize=9)
    fig.tight_layout()
    ment(fig, "04_pelda_futas.png")
    elore = {n: float((t[-1] - t[np.nonzero(a[: tf + 1] & (sim.t_nap[: tf + 1] >= fl.t_kezdet_nap[i]))[0][0]]) * 24)
             for n, a in kim.items()}
    return {"gep": fl.azonositok[i], "v_alap": float(fl.v_alap[i]), "t0": float(fl.t_kezdet_nap[i]), "tf": float(t[-1]),
            "elorejelzes_h": elore}


def abra_gorbe():
    g = pd.read_csv(ER / f"mc_gorbe_{MAG}.csv")
    g2 = pd.read_csv(ER / f"mc_gorbe_{MAG + 1}.csv")
    fig, ax = plt.subplots(figsize=(SZEL, 3.4))
    for nev, s in STILUS.items():
        d = g[g.detektor == nev].sort_values("teves_per_gep_90nap")
        d2 = g2[g2.detektor == nev].sort_values("teves_per_gep_90nap")
        ax.plot(d.teves_per_gep_90nap, d.elorejelzes_median_h, color=s["color"], ls=s["ls"], marker=s["marker"], ms=5,
                mfc="white", label=f"{s['nev']} – medián")
        ax.plot(d.teves_per_gep_90nap, d.elorejelzes_p10_h, color=s["color"], ls=":", lw=1.1, label=f"{s['nev']} – 10. percentilis")
        ax.plot(d2.teves_per_gep_90nap, d2.elorejelzes_median_h, color=s["color"], ls="", marker=s["marker"], ms=3, alpha=0.6)
        mp = d[d.parameter == MUNKAPONT[nev]].iloc[0]
        ax.plot(mp.teves_per_gep_90nap, mp.elorejelzes_median_h, s["marker"], ms=11, mfc=s["color"], mec="white", mew=1.5, zorder=6)
    ax.axvline(0.2, color=SZOVEG, lw=0.9, ls="--")
    ax.text(0.25, 175, "követelmény:\n≤ 0,2 téves / 90 nap", fontsize=7.5, color=SZOVEG, va="top")
    ax.axhline(24, color=SZOVEG, lw=0.9, ls=(0, (6, 3)), label="R = 24 h tervezési idő")
    for nev, p, xt, yt in (("fix", 2.8, 1.7, 6), ("iso_alap", 0.7, 4.3, 115)):
        r = g[(g.detektor == nev) & (g.parameter == p)].iloc[0]
        ax.annotate(f"ISO-szokás: {'2,8 mm/s' if nev == 'fix' else 'alapérték + 0,7'}", (r.teves_per_gep_90nap, r.elorejelzes_median_h),
                    xytext=(xt, yt), fontsize=7, bbox=dict(fc="white", ec="none", pad=0.5),
                    arrowprops=dict(arrowstyle="->", color=SZOVEG, lw=0.6))
    ax.set_xlim(-0.1, 6)
    ax.set_ylim(0, 180)
    ax.set_xlabel("téves riasztás gépenként 90 nap alatt [db]")
    ax.set_ylabel("előrejelzési idő [h]")
    tizedes(ax)
    ax.legend(fontsize=7, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.18))
    ment(fig, "05_atvaltasi_gorbe.png")


def abra_eloszlas():
    gp = pd.read_csv(ER / f"mc_gepek_{MAG}.csv")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(SZEL, 2.7))
    for nev, s in STILUS.items():
        d = gp[(gp.detektor == nev) & (gp.parameter == MUNKAPONT[nev])]
        x = np.sort(d.elorejelzes_h.values)
        a1.step(x, np.arange(1, len(x) + 1) / len(x), where="post", color=s["color"], ls=s["ls"], label=s["nev"])
        a2.plot(d.v_alap, d.elorejelzes_h, s["marker"], ms=3.2, mfc="none", mec=s["color"], mew=0.8, alpha=0.8, label=s["nev"])
    for ax in (a1, a2):
        ax.axhline if False else None
    a1.axvline(24, color=SZOVEG, ls="--", lw=0.9)
    a1.text(26, 0.05, "R = 24 h", fontsize=7.5)
    a1.set_xlabel("előrejelzési idő [h]")
    a1.set_ylabel("gépek aránya (kumulatív)")
    a1.set_title("(a) eloszlás a munkapontokban", fontsize=9)
    a1.legend(fontsize=7, loc="lower right")
    a2.axhline(24, color=SZOVEG, ls="--", lw=0.9)
    a2.set_xlabel("a gép egészséges alapszintje [mm/s]")
    a2.set_ylabel("előrejelzési idő [h]")
    a2.set_title("(b) függés az alapszinttől", fontsize=9)
    for ax in (a1, a2):
        tizedes(ax)
    fig.tight_layout()
    ment(fig, "06_elorejelzes_eloszlas.png")


def abra_kesleltetes(o):
    d = pd.DataFrame(o["D_terheles"].values())
    fig, ax = plt.subplots(figsize=(SZEL, 2.8))
    for qos, szin, jel in ((0, "#2a78d6", "s"), (1, "#eb6834", "^")):
        r = d[d.qos == qos].sort_values("uzenet_per_s")
        for pc, ls in (("p50", "-"), ("p99", "--"), ("max", ":")):
            ax.plot(r.uzenet_per_s, [k[pc] for k in r.kesleltetes_ms], color=szin, ls=ls, marker=jel, ms=5, mfc="white",
                    label=f"QoS {qos} – {pc if pc != 'max' else 'maximum'}")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("üzenetráta [üzenet/s]")
    ax.set_ylabel("publikálás → fogadás késleltetés [ms]")
    ax.legend(fontsize=7, ncol=2)
    ment(fig, "07_kesleltetes_terheles.png")


def abra_hibainjektalas():
    m = ER / "adatut" / "C_hibainjektalas"
    f = pd.read_csv(m / "fogadott.csv")
    e = pd.read_csv(m / "esemenyek.csv")
    fig, axs = plt.subplots(1, 2, figsize=(SZEL, 2.6), sharey=True)
    for ax, gep, ablak, cim in ((axs[0], "M03", (12, 12.5), "(a) M03 – érzékelőhiba 12,0–12,5. nap"),
                                (axs[1], "M04", (15, 16), "(b) M04 – kommunikációs kiesés 15–16. nap")):
        d = f[f.gep == gep]
        t = d.t_sim_s / 86400
        ax.plot(t, d.v_rms, ".", ms=1.6, color=MASODLAGOS)
        ax.axvspan(*ablak, color="#eb6834", alpha=0.18, lw=0)
        for _, r in e[(e.gep == gep) & (e.esemeny != "LEALLT")].iterrows():
            ax.axvline(r.t_sim_s / 86400, color=SZOVEG, lw=0.7, ls="--")
            ax.text(r.t_sim_s / 86400, 3.6 - 0.45 * (["ERZEKELO_HIBA", "ERZEKELO_RENDBEN", "ADATKIESES", "HELYREALLT"].index(r.esemeny) % 2),
                    {"ERZEKELO_HIBA": "érzékelőhiba", "ERZEKELO_RENDBEN": "érzékelő rendben", "ADATKIESES": "adatkiesés",
                     "HELYREALLT": "helyreállt"}[r.esemeny], fontsize=6.5, rotation=0, ha="center",
                    bbox=dict(fc="white", ec="none", pad=0.5))
        ax.set_xlim(ablak[0] - 1.5, ablak[1] + 1.5)
        ax.set_ylim(0, 4)
        ax.set_xlabel("üzemi idő [nap]")
        ax.set_title(cim, fontsize=9)
        tizedes(ax)
    axs[0].set_ylabel("fogadott v RMS [mm/s]")
    fig.tight_layout()
    ment(fig, "08_hibainjektalas.png")


def abra_koltseg():
    gz = json.loads((ER / f"gazdasag_{MAG}.json").read_text(encoding="utf-8"))
    nevek = ["felügyelet\nnélkül"] + [STILUS[d]["nev"] for d in ("fix", "iso_alap", "ewma")]
    ertek = [gz["felugyelet_nelkul_ft"]] + [gz["alapeset"][d]["kovetelmeny_szerinti"]["koltseg_ft"] for d in ("fix", "iso_alap", "ewma")]
    szinek = ["#b5b4af"] + [STILUS[d]["color"] for d in ("fix", "iso_alap", "ewma")]
    minta = [None, "//", "\\\\", ".."]
    fig, ax = plt.subplots(figsize=(SZEL, 2.5))
    rud = ax.barh(nevek, [v / 1e6 for v in ertek], color=szinek, hatch=minta, edgecolor="white", height=0.6)
    for r, v in zip(rud, ertek):
        ax.text(r.get_width() + 0.04, r.get_y() + r.get_height() / 2, f"{v / 1e6:.2f} M Ft".replace(".", ","), va="center", fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("várható karbantartási költség [millió Ft / gép / év]")
    ax.set_xlim(0, 3.8)
    ax.grid(axis="y", visible=False)
    from matplotlib.ticker import FuncFormatter
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}".replace(".", ",")))
    ment(fig, "09_koltseg.png")


def main():
    eredmeny = {}
    abra_cps()
    abra_adatut()
    abra_meresi_lanc()
    fl, sim = flotta_es_sim()
    eredmeny["pelda_futas"] = abra_pelda_futas(fl, sim)
    abra_gorbe()
    abra_eloszlas()
    abra_koltseg()
    kis = ER / "adatut" / "kiserletek_osszegzes.json"
    if kis.exists():
        o = json.loads(kis.read_text(encoding="utf-8"))
        if "D_terheles" in o:
            abra_kesleltetes(o)
        if (ER / "adatut" / "C_hibainjektalas" / "fogadott.csv").exists():
            abra_hibainjektalas()
        mf = ER / "adatut" / "A_alap" / "muszerfal.png"
        if mf.exists():
            shutil.copy(mf, KI / "10_muszerfal.png")
            print("  -> 10_muszerfal.png")
    (ER / "abrak_adatok.json").write_text(json.dumps(eredmeny, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(eredmeny, ensure_ascii=False))


if __name__ == "__main__":
    main()
