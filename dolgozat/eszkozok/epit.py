"""A dolgozat .docx-ének összeállítása a kéziratsablon stílusaival.

Bemenet:  dolgozat/szoveg.txt (egyszerű jelölés, lásd lent), dolgozat/abrak/*.png, hazi_feladat_kezirat_sablon.docx
Kimenet:  dolgozat/CVIS15_Szalai_Zalan_esszé.docx

Jelölés:
  # Cím / ## Alcím / ### Al-alcím      számozott címsorok (Head1 új oldalon kezdődik)
  - elem                               felsorolás
  1. elem                              számozott lista (listánként újraindul)
  ![kulcs|fájl.png|szélesség_cm|felirat|alt szöveg]   ábra a felirattal (SEQ ábra)
  TABLA[kulcs|1,2,2|felirat]  +  | a | b | sorok     táblázat (az első sor fejléc)
  $$ képlet $$                         kiemelt képlet (automatikus sorszámmal)
  KOD:  ... ugyanazzal a behúzással ... (üres sorig)  programkód
  @ forrás                             irodalomjegyzék-tétel ([N] számozás)
  {abra:kulcs} {tabla:kulcs} {kepl:kulcs}  hivatkozás a sorszámra
  **félkövér**, *dőlt*, `kód`, x_{alsó}, x^{felső}
  [[CIMLAP]] [[TARTALOM]] [[OLDALTORES]] [[KIVONAT ...]]
"""
from __future__ import annotations

import re
import shutil
import struct
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

GY = Path(__file__).resolve().parents[1]
SABLON = GY.parent / "forrás" / "hazi_feladat_kezirat_sablon.docx"  # a tanszéki sablon, nincs a repóban
SZOVEG = GY / "szoveg.txt"
ABRAK = GY / "abrak"
KIMENET = GY / "CVIS15_Szalai_Zalan_esszé.docx"
MUNKA = GY / "eszkozok" / "_epites"

SZEDESTUKOR_DXA = 11906 - 2 * 1418  # A4, 2,5 cm-es margók


# ------------------------------------------------------------------------------------------------
# Inline formázás
# ------------------------------------------------------------------------------------------------
TOKEN = re.compile(r"(\*\*.+?\*\*|\*[^*\s][^*]*?\*|`[^`]+`|_\{[^}]*\}|\^\{[^}]*\})")


def futasok(szoveg: str, alap_rpr: str = "") -> str:
    ki = []
    for darab in TOKEN.split(szoveg):
        if not darab:
            continue
        rpr = alap_rpr
        t = darab
        if darab.startswith("**") and darab.endswith("**"):
            t, rpr = darab[2:-2], rpr + "<w:b/><w:bCs/>"
        elif darab.startswith("`") and darab.endswith("`"):
            t, rpr = darab[1:-1], rpr + '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/><w:sz w:val="21"/>'
        elif darab.startswith("_{"):
            t, rpr = darab[2:-1], rpr + '<w:vertAlign w:val="subscript"/>'
        elif darab.startswith("^{"):
            t, rpr = darab[2:-1], rpr + '<w:vertAlign w:val="superscript"/>'
        elif darab.startswith("*") and darab.endswith("*") and len(darab) > 2:
            t, rpr = darab[1:-1], rpr + "<w:i/><w:iCs/>"
        ki.append(f'<w:r>{"<w:rPr>" + rpr + "</w:rPr>" if rpr else ""}<w:t xml:space="preserve">{escape(t)}</w:t></w:r>')
    return "".join(ki)


def bekezdes(stilus: str, tartalom: str, ppr_extra: str = "") -> str:
    return f'<w:p><w:pPr><w:pStyle w:val="{stilus}"/>{ppr_extra}</w:pPr>{tartalom}</w:p>'


def mezo(utasitas: str, eredmeny: str = "", rpr: str = "") -> str:
    r = f"<w:rPr>{rpr}</w:rPr>" if rpr else ""
    return (f'<w:r>{r}<w:fldChar w:fldCharType="begin" w:dirty="true"/></w:r>'
            f'<w:r>{r}<w:instrText xml:space="preserve"> {escape(utasitas)} </w:instrText></w:r>'
            f'<w:r>{r}<w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r>{r}<w:t xml:space="preserve">{escape(eredmeny)}</w:t></w:r>'
            f'<w:r>{r}<w:fldChar w:fldCharType="end"/></w:r>')


OLDALTORES = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def png_meret(utvonal: Path):
    with open(utvonal, "rb") as f:
        fej = f.read(24)
    return struct.unpack(">II", fej[16:24])


# ------------------------------------------------------------------------------------------------
class Epito:
    def __init__(self):
        self.test = []
        self.kepek = []          # (rId, fájlnév)
        self.szamlalo = {"abra": 0, "tabla": 0, "kepl": 0}
        self.cimkek = {}
        self.uj_szamozasok = []  # újraindított számozott listák numId-i
        self.forrasok = 0
        self.elso_cim_utan = False
        self.docpr = 100

    # --- hivatkozások feloldása (első menet: címkék gyűjtése) ---
    def cimkek_gyujtese(self, sorok):
        n = {"abra": 0, "tabla": 0, "kepl": 0}
        for s in sorok:
            m = re.match(r"!\[([^|]+)\|", s)
            if m:
                n["abra"] += 1
                self.cimkek[("abra", m.group(1))] = n["abra"]
            m = re.match(r"TABLA\[([^|]+)\|", s)
            if m:
                n["tabla"] += 1
                self.cimkek[("tabla", m.group(1))] = n["tabla"]
            m = re.match(r"\$\$(.*)\$\$\s*\{([^}]+)\}", s.strip())
            if m:
                n["kepl"] += 1
                self.cimkek[("kepl", m.group(2))] = n["kepl"]

    def forrasok_sorrendje(self, sorok):
        """IEEE: a források sorszáma az első hivatkozás sorrendje."""
        self.forras_szam = {}
        for s in sorok:
            if s.startswith("@ "):
                continue
            for k in re.findall(r"\[@([\w]+)\]", s):
                self.forras_szam.setdefault(k, len(self.forras_szam) + 1)

    def hivatkozas(self, s: str) -> str:
        def szam(tipus, kulcs):
            if (tipus, kulcs) not in self.cimkek:
                raise SystemExit(f"ismeretlen hivatkozás: {tipus}:{kulcs}")
            return self.cimkek[(tipus, kulcs)]

        def nevelo(n):  # az 1., az 5., az 50–59. – minden más „a”
            return "az" if n in (1, 5) or 50 <= n <= 59 else "a"

        s = re.sub(r"\b([Aa]) \{(abra|tabla|kepl):([^}]+)\}",
                   lambda m: (nevelo(szam(m.group(2), m.group(3))).capitalize() if m.group(1) == "A"
                              else nevelo(szam(m.group(2), m.group(3)))) + " " + str(szam(m.group(2), m.group(3))), s)
        s = re.sub(r"\{(abra|tabla|kepl):([^}]+)\}", lambda m: str(szam(m.group(1), m.group(2))), s)

        def forras(m):
            if m.group(1) not in self.forras_szam:
                raise SystemExit(f"ismeretlen forrás: {m.group(1)}")
            return f"[{self.forras_szam[m.group(1)]}]"
        return re.sub(r"\[@([\w]+)\]", forras, s)

    # --- elemek ---
    def cim(self, szint: int, szoveg: str):
        self.test.append(bekezdes({1: "Head1", 2: "Head2", 3: "Head3"}[szint], futasok(szoveg)))
        self.elso_cim_utan = True

    def para(self, szoveg: str):
        st = "PostHeadPara" if self.elso_cim_utan else "Para"
        self.test.append(bekezdes(st, futasok(szoveg)))
        self.elso_cim_utan = False

    def lista(self, elemek, szamozott: bool):
        if szamozott:
            num = 200 + len(self.uj_szamozasok)
            self.uj_szamozasok.append(num)
        else:
            num = 15
        for e in elemek:
            self.test.append(bekezdes("Listaszerbekezds", futasok(e),
                                      f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num}"/></w:numPr>'
                                      '<w:spacing w:before="40" w:after="40"/>'))
        self.elso_cim_utan = False

    def abra(self, kulcs, fajl, szel_cm, felirat, alt):
        utv = ABRAK / fajl
        if not utv.exists():
            raise SystemExit(f"hiányzó ábra: {utv}")
        w, h = png_meret(utv)
        cx = int(float(szel_cm) * 360000)
        cy = int(cx * h / w)
        rid = f"rIdKep{len(self.kepek) + 1}"
        self.kepek.append((rid, fajl))
        self.docpr += 1
        rajz = (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
                f'<wp:docPr id="{self.docpr}" name="Ábra {self.docpr}" descr="{escape(alt, {chr(34): "&quot;"})}"/>'
                '<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
                '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                f'<pic:nvPicPr><pic:cNvPr id="{self.docpr}" name="{escape(fajl)}"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')
        self.test.append(bekezdes("Image", rajz, '<w:spacing w:before="120" w:after="60"/>'))
        self.szamlalo["abra"] += 1
        n = self.szamlalo["abra"]
        self.test.append(bekezdes("FigureCaption", mezo("SEQ ábra \\* ARABIC", str(n), "<w:b/>")
                                  + futasok(". ábra: ", "<w:b/>") + futasok(felirat)))
        self.elso_cim_utan = False

    def tabla(self, kulcs, aranyok, felirat, sorok):
        self.szamlalo["tabla"] += 1
        n = self.szamlalo["tabla"]
        self.test.append(bekezdes("TableCaption", mezo("SEQ táblázat \\* ARABIC", str(n), "<w:b/>")
                                  + futasok(". táblázat: ", "<w:b/>") + futasok(felirat)))
        a = [float(x) for x in aranyok.split(",")]
        szel = [int(SZEDESTUKOR_DXA * x / sum(a)) for x in a]
        szel[-1] = SZEDESTUKOR_DXA - sum(szel[:-1])
        racs = "".join(f'<w:gridCol w:w="{x}"/>' for x in szel)
        xml = [f'<w:tbl><w:tblPr><w:tblW w:w="{SZEDESTUKOR_DXA}" w:type="dxa"/><w:jc w:val="center"/>'
               '<w:tblBorders><w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
               '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
               '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="A6A6A6"/></w:tblBorders>'
               '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar>'
               f'<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="1" w:noVBand="1"/></w:tblPr><w:tblGrid>{racs}</w:tblGrid>']
        for i, sor in enumerate(sorok):
            cellak = [c.strip() for c in sor.strip().strip("|").split("|")]
            if len(cellak) != len(szel):
                raise SystemExit(f"táblázat oszlopszám-hiba ({felirat}): {sor}")
            trpr = '<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>' if i == 0 else '<w:trPr><w:cantSplit/></w:trPr>'
            xml.append(f"<w:tr>{trpr}")
            for c, w in zip(cellak, szel):
                arny = '<w:shd w:val="clear" w:color="auto" w:fill="EDEDED"/>' if i == 0 else ""
                rpr = "<w:b/>" if i == 0 else ""
                xml.append(f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{arny}</w:tcPr>'
                           f'<w:p><w:pPr><w:pStyle w:val="TableCell"/><w:jc w:val="left"/></w:pPr>{futasok(c, rpr)}</w:p></w:tc>')
            xml.append("</w:tr>")
        xml.append("</w:tbl>")
        self.test.append("".join(xml))
        self.test.append('<w:p><w:pPr><w:pStyle w:val="Para"/><w:spacing w:after="0"/><w:ind w:firstLine="0"/></w:pPr></w:p>')
        self.elso_cim_utan = False

    def keplet(self, kepl):
        self.szamlalo["kepl"] += 1
        n = self.szamlalo["kepl"]
        tab = (f'<w:tabs><w:tab w:val="center" w:pos="{SZEDESTUKOR_DXA // 2}"/><w:tab w:val="right" w:pos="{SZEDESTUKOR_DXA}"/></w:tabs>'
               '<w:jc w:val="left"/>')
        self.test.append(bekezdes("DisplayFormula", '<w:r><w:tab/></w:r>' + futasok(kepl.strip(), "<w:i/>")
                                  + f'<w:r><w:tab/><w:t>({n})</w:t></w:r>', tab))

    def kod(self, sorok):
        for s in sorok:
            self.test.append(bekezdes("ComputerCode", futasok(s.replace("`", "")) if False else
                                      f'<w:r><w:t xml:space="preserve">{escape(s)}</w:t></w:r>',
                                      '<w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:ind w:left="284"/>'))

    def forras(self, s):
        self.forrasok += 1
        self.test.append(bekezdes("Bibentry", futasok(s)))

    def cimlap(self):
        def kozep(t, meret, felkover=False, elotte=0, utana=0):
            rpr = f'<w:sz w:val="{meret}"/><w:szCs w:val="{meret}"/>' + ("<w:b/>" if felkover else "")
            return (f'<w:p><w:pPr><w:spacing w:before="{elotte}" w:after="{utana}"/><w:jc w:val="center"/></w:pPr>'
                    f'{futasok(t, rpr + "<w:rFonts w:ascii=\"Times New Roman\" w:hAnsi=\"Times New Roman\"/>")}</w:p>')
        c = [kozep("Széchenyi István Egyetem", 32, True, 400),
             kozep("Gépész-, Informatikai és Villamosmérnöki Kar", 26, False, 120),
             kozep("Informatika Tanszék", 26, False, 60),
             kozep("Ipar 4.0 technológiák", 28, True, 1300),
             kozep("Házi feladat – megajánlott jegy", 24, False, 60),
             kozep("Csapágykopás korai előrejelzése szimulált rezgésjelen", 40, True, 700),
             kozep("MQTT-alapú prediktív karbantartási adatút és a téves riasztás–előrejelzési idő átváltás mérése", 28, False, 240),
             kozep("Készítette: Szalai Zalán", 26, False, 1200),
             kozep("Neptun-kód: CVIS15", 24, False, 60),
             kozep("Mérnökinformatikus (BSc), nappali tagozat", 24, False, 60),
             kozep("szalai.zalan03@gmail.com", 24, False, 60),
             kozep("Oktató: Hajdu Csaba", 24, False, 300),
             kozep("Győr, 2026. december", 24, False, 600)]
        self.test.extend(c)
        self.test.append(OLDALTORES)

    def jegyzek(self, cim, utasitas, elso=False):
        self.test.append(bekezdes("ReferenceHead", futasok(cim), '<w:spacing w:before="0" w:after="200"/>'))
        self.test.append('<w:p><w:pPr><w:spacing w:after="0"/></w:pPr>' + mezo(utasitas, "(a mező frissítése szükséges)") + '</w:p>')

    # --- feldolgozás ---
    def feldolgoz(self, szoveg: str):
        sorok = szoveg.splitlines()
        self.cimkek_gyujtese(sorok)
        self.forrasok_sorrendje(sorok)
        # az irodalomjegyzék tételei az első hivatkozás sorrendjében
        tetelek = {}
        for s in sorok:
            m = re.match(r"@ (\w+) \| (.*)$", s.strip())
            if m:
                tetelek[m.group(1)] = m.group(2)
        hianyzo = set(tetelek) - set(self.forras_szam)
        if hianyzo:
            raise SystemExit(f"hivatkozás nélküli forrás: {sorted(hianyzo)}")
        self.rendezett_forrasok = [tetelek[k] for k in sorted(self.forras_szam, key=self.forras_szam.get)]
        i = 0
        buf = []

        def urit():
            if buf:
                self.para(self.hivatkozas(" ".join(x.strip() for x in buf)))
                buf.clear()

        while i < len(sorok):
            s = sorok[i]
            st = s.strip()
            if st.startswith("%"):            # megjegyzés
                i += 1
                continue
            if not st:
                urit()
                i += 1
                continue
            if st == "[[CIMLAP]]":
                urit(); self.cimlap(); i += 1; continue
            if st == "[[TARTALOM]]":
                urit()
                self.jegyzek("Tartalomjegyzék", 'TOC \\o "1-3" \\h \\z \\u')
                self.test.append('<w:p><w:pPr><w:spacing w:before="360"/></w:pPr></w:p>')
                self.jegyzek("Ábrajegyzék", 'TOC \\h \\z \\c "ábra"')
                self.test.append('<w:p><w:pPr><w:spacing w:before="360"/></w:pPr></w:p>')
                self.jegyzek("Táblázatjegyzék", 'TOC \\h \\z \\c "táblázat"')
                i += 1
                continue
            if st == "[[OLDALTORES]]":
                urit(); self.test.append(OLDALTORES); i += 1; continue
            m = re.match(r"\[\[(Titledocument|Alcm|Authors|Affiliation|Abstract|KeyWords|ReferenceHead|ReferenceHeadTOC) (.*)\]\]$", st)
            if m:
                urit()
                stl, t = m.group(1), self.hivatkozas(m.group(2))
                if stl == "ReferenceHeadTOC":
                    self.test.append(bekezdes("ReferenceHead", futasok(t), '<w:pageBreakBefore/><w:outlineLvl w:val="0"/>'))
                else:
                    self.test.append(bekezdes(stl, futasok(t), "<w:pageBreakBefore/>" if stl == "Titledocument" else ""))
                    if stl == "KeyWords":  # megszakítja a címblokk keepNext-láncát
                        self.test.append('<w:p><w:pPr><w:pStyle w:val="Para"/></w:pPr></w:p>')
                i += 1
                continue
            m = re.match(r"^(#{1,3}) (.*)$", st)
            if m:
                urit(); self.cim(len(m.group(1)), m.group(2)); i += 1; continue
            if st.startswith("- ") or re.match(r"^\d+\. ", st):
                urit()
                szamozott = not st.startswith("- ")
                elemek = []
                while i < len(sorok) and sorok[i].strip() and (sorok[i].strip().startswith("- ") if not szamozott
                                                                 else re.match(r"^\d+\. ", sorok[i].strip())):
                    e = re.sub(r"^(- |\d+\. )", "", sorok[i].strip())
                    i += 1
                    while i < len(sorok) and sorok[i].startswith("  ") and sorok[i].strip() and not sorok[i].strip().startswith("- "):
                        e += " " + sorok[i].strip()
                        i += 1
                    elemek.append(self.hivatkozas(e))
                self.lista(elemek, szamozott)
                continue
            m = re.match(r"!\[([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^\]]+)\]$", st)
            if m:
                urit(); self.abra(m.group(1), m.group(2), m.group(3), self.hivatkozas(m.group(4)), m.group(5)); i += 1; continue
            m = re.match(r"TABLA\[([^|]+)\|([^|]+)\|(.+)\]$", st)
            if m:
                urit()
                i += 1
                tsor = []
                while i < len(sorok) and sorok[i].strip().startswith("|"):
                    tsor.append(self.hivatkozas(sorok[i]))
                    i += 1
                self.tabla(m.group(1), m.group(2), self.hivatkozas(m.group(3)), tsor)
                continue
            m = re.match(r"\$\$(.*)\$\$\s*\{([^}]+)\}$", st)
            if m:
                urit(); self.keplet(m.group(1)); i += 1; continue
            if st == "KOD:":
                urit()
                i += 1
                ks = []
                while i < len(sorok) and sorok[i].strip():
                    ks.append(sorok[i].rstrip()[4:] if sorok[i].startswith("    ") else sorok[i].rstrip())
                    i += 1
                self.kod(ks)
                continue
            if st.startswith("@ "):
                urit()
                if self.forrasok == 0:
                    for t in self.rendezett_forrasok:
                        self.forras(t)
                i += 1
                continue
            buf.append(s)
            i += 1
        urit()


# ------------------------------------------------------------------------------------------------
STILUS_MERET = {  # stílus -> (betűméret félpontban, sorköz)
    "Para": (24, '<w:spacing w:after="60" w:line="276" w:lineRule="auto"/>'),
    "ParaContinue": (24, None), "PostHeadPara": (24, None),
    "Listaszerbekezds": (24, '<w:spacing w:before="40" w:after="40" w:line="276" w:lineRule="auto"/>'),
    "TableCell": (20, '<w:spacing w:before="20" w:after="20" w:line="240" w:lineRule="auto"/>'),
    "TableCaption": (22, '<w:spacing w:before="240" w:after="120" w:line="240" w:lineRule="auto"/>'),
    "FigureCaption": (22, '<w:spacing w:before="60" w:after="240" w:line="240" w:lineRule="auto"/>'),
    "Head1": (28, '<w:spacing w:before="0" w:after="240" w:line="240" w:lineRule="auto"/>'),
    "Head2": (26, '<w:spacing w:before="360" w:after="120" w:line="240" w:lineRule="auto"/>'),
    "Head3": (24, '<w:spacing w:before="240" w:after="120" w:line="240" w:lineRule="auto"/>'),
    "Titledocument": (36, None), "Alcm": (28, None), "Authors": (24, None), "Affiliation": (24, None),
    "Abstract": (24, '<w:spacing w:before="240" w:after="0" w:line="300" w:lineRule="auto"/>'),
    "KeyWords": (24, None),
    "Bibentry": (22, '<w:spacing w:after="80" w:line="260" w:lineRule="auto"/>'),
    "ComputerCode": (19, None), "DisplayFormula": (24, None), "ReferenceHead": (28, None),
}


def stilusok_atirasa(s: str) -> str:
    s = re.sub(r"Linux (Libertine|Biolinum)( O)?", "Times New Roman", s)
    s = s.replace("InconsolataN", "Courier New")
    for sid, (meret, sorkoz) in STILUS_MERET.items():
        m = re.search(rf'<w:style [^>]*w:styleId="{sid}".*?</w:style>', s, re.S)
        if not m:
            continue
        blokk = m.group(0)
        uj = re.sub(r'<w:sz w:val="\d+"/>', f'<w:sz w:val="{meret}"/>', blokk)
        uj = re.sub(r'<w:szCs w:val="\d+"/>', f'<w:szCs w:val="{meret}"/>', uj)
        if '<w:sz w:val=' not in uj:
            uj = uj.replace("</w:rPr></w:style>", f'<w:sz w:val="{meret}"/><w:szCs w:val="{meret}"/></w:rPr></w:style>')
            if "<w:rPr>" not in uj:
                uj = uj.replace("</w:style>", f'<w:rPr><w:sz w:val="{meret}"/><w:szCs w:val="{meret}"/></w:rPr></w:style>')
        if sorkoz:
            uj = re.sub(r"<w:spacing [^>]*/>", sorkoz, uj, count=1) if "<w:spacing " in uj else uj.replace("<w:pPr>", "<w:pPr>" + sorkoz, 1)
        if sid == "Head1":
            uj = uj.replace("<w:keepNext/>", "<w:keepNext/><w:pageBreakBefore/>") if "<w:keepNext/>" in uj else \
                uj.replace("<w:pPr>", "<w:pPr><w:keepNext/><w:pageBreakBefore/>", 1)
        if sid == "TableCell":
            uj = uj.replace("<w:pPr>", '<w:pPr><w:ind w:firstLine="0"/>', 1)
        if sid == "Para":
            uj = uj.replace('<w:ind w:firstLine="240"/>', '<w:ind w:firstLine="340"/>')
        s = s.replace(blokk, uj)
    # alapértelmezett nyelv: magyar; jegyzékstílusok Times New Roman 12 pt-tal
    s = s.replace('<w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/>', '<w:lang w:val="hu-HU" w:eastAsia="en-US" w:bidi="ar-SA"/>')
    jegyzek = ""
    for sid, nev, beh in (("toc1", "toc 1", 0), ("toc2", "toc 2", 280), ("toc3", "toc 3", 560), ("tablazatjegyzek", "table of figures", 0)):
        jegyzek += (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{nev}"/><w:basedOn w:val="Norml"/><w:next w:val="Norml"/>'
                    f'<w:uiPriority w:val="39"/><w:unhideWhenUsed/><w:pPr><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{SZEDESTUKOR_DXA}"/></w:tabs>'
                    f'<w:spacing w:after="60" w:line="276" w:lineRule="auto"/><w:ind w:left="{beh}"/></w:pPr>'
                    '<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/><w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr></w:style>')
    return s.replace("</w:styles>", jegyzek + "</w:styles>")


def osszeallit():
    ep = Epito()
    ep.feldolgoz(SZOVEG.read_text(encoding="utf-8"))
    if MUNKA.exists():
        shutil.rmtree(MUNKA)
    with zipfile.ZipFile(SABLON) as z:
        z.extractall(MUNKA)
    w = MUNKA / "word"
    for f in (w / "media").glob("*"):
        f.unlink()
    for nev, _ in []:
        pass
    for i, (rid, fajl) in enumerate(ep.kepek):
        shutil.copy(ABRAK / fajl, w / "media" / f"abra{i + 1}.png")

    eredeti = (w / "document.xml").read_text(encoding="utf-8")
    fej = eredeti[: eredeti.index("<w:body>")]
    sect = ('<w:sectPr><w:footerReference w:type="default" r:id="rId23"/><w:footerReference w:type="first" r:id="rId24"/>'
            '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1418" w:right="1418" w:bottom="1418" w:left="1418" '
            'w:header="709" w:footer="709" w:gutter="0"/><w:cols w:space="708"/><w:titlePg/><w:docGrid w:linePitch="360"/></w:sectPr>')
    (w / "document.xml").write_text(fej + "<w:body>" + "".join(ep.test) + sect + "</w:body></w:document>", encoding="utf-8")

    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    for rid, tip, cel in (("rId1", "numbering", "numbering.xml"), ("rId2", "styles", "styles.xml"), ("rId3", "settings", "settings.xml"),
                          ("rId4", "webSettings", "webSettings.xml"), ("rId5", "footnotes", "footnotes.xml"),
                          ("rId6", "endnotes", "endnotes.xml"), ("rId23", "footer", "footer1.xml"), ("rId24", "footer", "footer2.xml"),
                          ("rId25", "fontTable", "fontTable.xml"), ("rId26", "theme", "theme/theme1.xml")):
        rels.append(f'<Relationship Id="{rid}" Type="{R}{tip}" Target="{cel}"/>')
    for i, (rid, _) in enumerate(ep.kepek):
        rels.append(f'<Relationship Id="{rid}" Type="{R}image" Target="media/abra{i + 1}.png"/>')
    rels.append("</Relationships>")
    (w / "_rels" / "document.xml.rels").write_text("".join(rels), encoding="utf-8")

    st = (w / "styles.xml").read_text(encoding="utf-8")
    (w / "styles.xml").write_text(stilusok_atirasa(st), encoding="utf-8")

    num = (w / "numbering.xml").read_text(encoding="utf-8")
    uj = "".join(f'<w:num w:numId="{n}"><w:abstractNumId w:val="3"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>'
                 for n in ep.uj_szamozasok)
    (w / "numbering.xml").write_text(num.replace("</w:numbering>", uj + "</w:numbering>"), encoding="utf-8")

    # lábléc: oldalszám középen, Times New Roman
    lab = (w / "footer1.xml").read_text(encoding="utf-8")
    (w / "footer1.xml").write_text(re.sub(r"Linux (Libertine|Biolinum)( O)?", "Times New Roman", lab), encoding="utf-8")

    core = (MUNKA / "docProps" / "core.xml").read_text(encoding="utf-8")
    core = re.sub(r"<dc:title>.*?</dc:title>|<dc:title/>", "<dc:title>Csapágykopás korai előrejelzése szimulált rezgésjelen</dc:title>", core)
    core = re.sub(r"<dc:creator>.*?</dc:creator>|<dc:creator/>", "<dc:creator>Szalai Zalán</dc:creator>", core)
    core = re.sub(r"<cp:lastModifiedBy>.*?</cp:lastModifiedBy>|<cp:lastModifiedBy/>", "<cp:lastModifiedBy>Szalai Zalán</cp:lastModifiedBy>", core)
    (MUNKA / "docProps" / "core.xml").write_text(core, encoding="utf-8")

    fajlok = sorted((p for p in MUNKA.rglob("*") if p.is_file()), key=lambda p: (p.name != "[Content_Types].xml", str(p)))
    with zipfile.ZipFile(KIMENET, "w", zipfile.ZIP_DEFLATED) as z:
        for p in fajlok:
            z.write(p, p.relative_to(MUNKA).as_posix())
    shutil.rmtree(MUNKA)
    print(f"kész: {KIMENET.name}  ábrák: {ep.szamlalo['abra']}  táblázatok: {ep.szamlalo['tabla']}  "
          f"képletek: {ep.szamlalo['kepl']}  források: {ep.forrasok}")


if __name__ == "__main__":
    osszeallit()
