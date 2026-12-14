# IPAR 4.0 Házi Feladat

**Csapágykopás korai előrejelzése szimulált rezgésjelen: MQTT-alapú prediktív karbantartási adatút és a téves riasztás–előrejelzési idő átváltás mérése**

Szalai Zalán · Mérnökinformatikus (BSc), nappali tagozat · Széchenyi István Egyetem, Ipar 4.0 technológiák 2026/27-1

## A projekt

Egy kisméretű kiberfizikai rendszert terveztem meg, valósítottam meg és értékeltem ki: villamos motorok csapágykopásának korai jelzését rezgésméréssel. A jel egy szimulált motorflottából érkezik, a feldolgozás és a riasztás MQTT-alapú publish/subscribe adatúton keresztül történik.

A dolgozat azt méri, mennyivel korábban jelez egy gépenként tanuló, adaptív detektor (EWMA), mint a szokásos fix ISO-küszöb, és mekkora ennek az ára téves riasztásokban. Gépenként legfeljebb évi 1 téves riasztás mellett:

| Detektor | Medián előrejelzési idő | A 24 órás tervezési időt teljesítő gépek aránya |
|---|---|---|
| fix küszöb | 23–24 óra | 46–49% |
| gépenkénti alapérték + Δ | 30 óra | 65–71% |
| **EWMA (λ = 0,01)** | **58–61 óra** | **95%** |

Két független, egyenként 400 gépes Monte Carlo-flotta alapján.

## Tartalom

| Útvonal | Leírás |
|---|---|
| [`dolgozat/CVIS15_Szalai_Zalan_esszé.docx`](dolgozat/) | a dolgozat (22 nettó oldal) |
| [`dolgozat/abrak/`](dolgozat/abrak/) | a dolgozat ábrái |
| `dolgozat/szoveg.txt`, `dolgozat/eszkozok/` | a dolgozat forrásszövege és az építőszkriptek |
| [`kod/`](kod/) | a teljes forráskód, tesztek, Mosquitto-konfiguráció – lásd [`kod/README.md`](kod/README.md) |
| [`kod/eredmenyek/`](kod/eredmenyek/) | minden mérési eredmény (Monte Carlo, adatút-kísérletek, gazdasági számítás) |
| `TemavalasztoAdatlap_SzalaiZalan_CVIS15.docx`, `SzalaiZalan_CVIS15_témaválasztás.pdf` | a témaválasztó adatlap |
| [`TERV.md`](TERV.md) | a munkaterv és a kikötések |

## Gyors kezdés

```
cd kod
python -m venv .venv
.venv\Scripts\activate          # Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest                # 26 teszt (az integrációs teszthez Mosquitto kell a 1883-as porton)
python monte_carlo.py --mag 2026
python kiserletek.py            # adatút-kísérletek saját Mosquitto-példánnyal
```

A részletes leírás, az MQTT-témák és az élő bemutató menete a [`kod/README.md`](kod/README.md) fájlban található.
