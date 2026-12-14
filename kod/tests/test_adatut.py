"""Integrációs teszt: a teljes adatút egy valódi Mosquitto-brókeren keresztül.

Ha a bróker nem érhető el a 127.0.0.1:1883-as porton, a teszt kimarad.
"""
import csv
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from pdm import adatfolyam as A

GYOKER = Path(__file__).resolve().parents[1]


def broker_fut(port=1883):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        return True
    except OSError:
        return False


@pytest.mark.skipif(not broker_fut(), reason="nincs elérhető MQTT-bróker a 1883-as porton")
def test_teljes_adatut_egyezik_az_offline_referenciaval(tmp_path):
    sub = subprocess.Popen([sys.executable, "-X", "utf8", "feliratkozo.py", "--kimenet", str(tmp_path), "--idokorlat", "120"],
                           cwd=GYOKER)
    time.sleep(1.5)
    pub = subprocess.run([sys.executable, "-X", "utf8", "publikalo.py", "--gepek", "2", "--mag", "77", "--lepes-per-s", "1000",
                          "--naplo", str(tmp_path)], cwd=GYOKER, capture_output=True, text=True, timeout=120)
    assert pub.returncode == 0, pub.stdout + pub.stderr
    sub.wait(timeout=60)

    o = json.loads((tmp_path / "osszegzes.json").read_text(encoding="utf-8"))
    kuldott = sum(1 for s in csv.DictReader(open(tmp_path / "kuldott.csv", encoding="utf-8")) if s["sors"] == "kuldve")
    assert o["fogadott"] == kuldott and o["elveszett"] == 0 and o["semahibak"] == 0

    flotta, sim = A.letrehoz(2, 77, 40.0)
    ref = {(e["gep"], e["detektor"], e["tipus"], e["seq"]) for e in A.referencia_esemenyek(flotta, sim, [])}
    kapott = {(s["gep"], s["detektor"], s["tipus"], int(s["seq"]))
              for s in csv.DictReader(open(tmp_path / "riasztasok.csv", encoding="utf-8"))}
    assert ref and ref == kapott
    # minden gép leállása megérkezett, és mindhárom detektor jelzett előtte
    for gep in flotta.azonositok:
        assert o["gepek"][gep]["t_leallas_s"] is not None
        assert all(v is not None and v > 0 for v in o["gepek"][gep]["elorejelzes_h"].values())
