"""A rendszer közös paraméterei. Minden mennyiség mellett szerepel a mértékegység."""

# --- ISO 10816-1, II. gépcsoport (közepes, 15–75 kW-os gépek) zónahatárai, rezgéssebesség RMS [mm/s]
ZONA_AB = 1.12   # A/B határ: újonnan üzembe helyezett gépek felső határa
ZONA_BC = 2.8    # B/C határ: korlátlan, hosszú idejű üzemre már nem megfelelő
ZONA_CD = 7.1    # C/D határ: károsodást okozhat -> ezt tekintem funkcionális meghibásodásnak

# --- A mért gép
FORDULATSZAM_RPM = 1480.0
F_FORGAS_HZ = FORDULATSZAM_RPM / 60.0          # 24,67 Hz
BPFO_SZORZO = 3.585                            # 6205-ös golyóscsapágy külső gyűrű hibafrekvencia-szorzója
F_BPFO_HZ = BPFO_SZORZO * F_FORGAS_HZ          # ~88,4 Hz

# --- Mérési lánc (peremeszköz)
FS_HZ = 2560.0             # gyorsulásjel mintavételi frekvenciája [Hz]
ABLAK_S = 1.0              # egy RMS-érték számítási ablaka [s]
SAV_ALSO_HZ = 10.0         # rezgéssebesség-sáv alsó határa [Hz] (ISO 10816)
SAV_FELSO_HZ = 1000.0      # rezgéssebesség-sáv felső határa [Hz]
MERESI_PERIODUS_S = 600.0  # két publikált RMS-érték között eltelt üzemi idő [s] (10 perc)
MINTA_NAPONTA = int(round(86400 / MERESI_PERIODUS_S))  # 144 minta/nap

# --- Mérési bizonytalanság (1 szigma, relatív vagy abszolút)
KALIBRACIOS_SZORAS = 0.03  # érzékenységi (kalibrációs) hiba érzékelőnként, rendszeres [-]
ISMETELHETOSEG = 0.02      # mintánkénti véletlen relatív szórás [-]
ZAJ_PADLO_MM_S = 0.02      # elektronikai zajpadló [mm/s]

# --- Kopásmodell
HIBA_KEZDO_AMPLITUDO = 0.05   # a hibakomponens skálája a kopás kezdetén [mm/s]

# --- Detektorok alapértelmezett beállításai
TANULASI_NAPOK = 3.0          # üzembe helyezési tanulóidő [nap]
TARTAS_MINTA = 3              # ennyi egymást követő túllépés kell a riasztáshoz [minta]
EWMA_LAMBDA = 0.01            # EWMA simítási tényező [-] (~100 minta = ~17 óra emlékezet)
ISO_ALAP_DELTA = 0.25 * ZONA_BC  # ISO 10816-3 szerinti ALARM: alapérték + a B zóna felső határának 25%-a

# --- MQTT
BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
TEMA_GYOKER = "sze/ipar40/csarnok1"


def tema_rezges(gep: str) -> str:
    return f"{TEMA_GYOKER}/{gep}/rezges/v_rms"


def tema_riasztas(gep: str) -> str:
    return f"{TEMA_GYOKER}/{gep}/riasztas"


def tema_allapot(gep: str) -> str:
    return f"{TEMA_GYOKER}/{gep}/allapot"


TEMA_VEZERLES = f"{TEMA_GYOKER}/vezerles"
