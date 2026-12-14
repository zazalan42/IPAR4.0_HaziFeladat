# Csapágykopás korai előrejelzése – MQTT-alapú prediktív karbantartási adatút

Szalai Zalán (CVIS15) · Ipar 4.0 technológiák, házi feladat · Széchenyi István Egyetem

A projekt egy szimulált motorflotta rezgésjeléből MQTT-n keresztül riasztást állít elő. Három detektort hasonlít össze a téves riasztás és az előrejelzési idő közötti átváltás szerint:
- fix ISO-küszöb;
- gépenként tanult alapérték + Δ;
- EWMA-kártya.

## Követelmények

- **Python 3.11 vagy újabb.** A fejlesztés Python 3.14-gyel készült.
- **Eclipse Mosquitto 2.x.** Windows alatt: `winget install EclipseFoundation.Mosquitto`, Linux alatt: `apt install mosquitto`.
- **Python-függőségek:** `pip install -r requirements.txt`.

```
python -m venv .venv
.venv\Scripts\activate            # Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## Mappaszerkezet

| Útvonal | Tartalom |
|---|---|
| `pdm/konfig.py` | közös paraméterek (ISO-zónák, mintavétel, bizonytalanság, MQTT-témák) |
| `pdm/modell.py` | fizikai modell: flotta, kopás, terhelés, üzemi epizódok, mérési lánc, hullámforma, spektrum |
| `pdm/detektorok.py` | fix küszöb, ISO-alapérték + Δ, EWMA (vektorizált, NaN-tűrő) |
| `pdm/kiertekeles.py` | téves riasztás, előrejelzési idő, bootstrap-intervallum, költségmodell |
| `pdm/uzenet.py` | az MQTT-üzenet JSON-sémája és ellenőrzése |
| `pdm/adatfolyam.py` | a publikált adatfolyam és az offline referencia közös definíciója |
| `publikalo.py` | peremeszköz: a mérések publikálása, hibainjektálási kapcsolókkal |
| `feliratkozo.py` | feliratkozó: sémaellenőrzés, vesztés- és kiesésfigyelés, detektorok, riasztás, naplók |
| `muszerfal.py` | élő műszerfal vagy pillanatkép (PNG) |
| `monte_carlo.py` | a detektorok kiértékelése 400 gépen, paraméterrácson |
| `gazdasag.py` | munkapontok, várható éves költség, érzékenységvizsgálat |
| `kiserletek.py` | az A–D adatút-kísérletek saját Mosquitto-példánnyal (1884-es port) |
| `abrak.py` | a dolgozat összes ábrája (`../dolgozat/abrak/`) |
| `mosquitto/mosquitto.conf` | a bróker konfigurációja |
| `tests/` | 26 pytest-teszt (a `test_adatut.py` a 1883-as porton futó brókert igényli) |
| `eredmenyek/` | a dolgozatban közölt összes mérési eredmény (CSV, JSON, naplók) |

## A teljes eredménykészlet előállítása

```
python -m pytest                              # 26 teszt
python monte_carlo.py --gepek 400 --mag 2026  # ~15 s
python monte_carlo.py --gepek 400 --mag 2027
python gazdasag.py
python kiserletek.py                          # ~4 perc, saját brókert indít az 1884-es porton
python abrak.py
```

Minden véletlen elem rögzített magból származik, ezért a Monte Carlo-eredmények bitre azonosan újra előállnak. A késleltetési értékek a hardvertől függnek.

## Élő bemutató (három terminálban)

```
mosquitto -c mosquitto/mosquitto.conf -v
python feliratkozo.py --port 1884 --kimenet eredmenyek/adatut/bemutato
python muszerfal.py --port 1884
python publikalo.py --port 1884 --gepek 6 --lepes-per-s 50
```

Hibainjektálás a publikálóban:
- `--vesztes 0.05`: üzenetvesztés;
- `--erzekelo-hiba M03:12:12.5`: érvénytelen mérés;
- `--kieses M04:15:16`: kommunikációs kiesés.

A `--hullamforma` kapcsolóval minden RMS-érték 1 s-os, 2560 Hz-es gyorsulásjelből készül.

## Az MQTT-témák

| Téma | QoS | Megőrzött | Tartalom |
|---|---|---|---|
| `sze/ipar40/csarnok1/{gep}/rezges/v_rms` | 1 | nem | `v_rms` [mm/s], `U95`, sáv, `fs_hz`, `periodus_s`, `seq`, `t_pub_ns`, `allapot` |
| `sze/ipar40/csarnok1/{gep}/allapot` | 1 | igen | `UZEMEL` / `LEALLT` (rezgésvédelem, 7,1 mm/s) |
| `sze/ipar40/csarnok1/{gep}/riasztas/{detektor}` | 1 | igen | `BE` / `KI`, küszöb, érték |
| `sze/ipar40/csarnok1/{gep}/felugyelet` | 1 | igen | `ADATKIESES` (watchdog) |
| `sze/ipar40/csarnok1/publikalo/allapot` | 1 | igen | `ONLINE` / `OFFLINE` (Last Will) |

## Biztonsági megjegyzés

A bróker csak a `127.0.0.1` címen figyel, névtelen hozzáféréssel. Üzemi környezetben ehelyett a következők kellenek:
- TLS-titkosítás;
- hitelesítés;
- témaszintű ACL;
- IEC 62443 szerinti zóna–csatorna elválasztás.
