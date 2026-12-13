#!/usr/bin/env python3
"""Crea il file Excel "Articoli" partendo dal file modello e dai 4 CSV.

Il modello (es. Articoli_copia.xlsx) contiene le schede:
    Articoli (con le formule), Categorie, articoli_1, articoli_5, alias, fornitori
Lo script lo copia e sostituisce SOLO i dati delle schede articoli_1, articoli_5, alias e
fornitori con quelli dei CSV (con i formati: testo, data gg/mm/aaaa, ora hh:mm, numero).
La scheda Categorie non viene toccata. Le formule della scheda Articoli restano.
Nella scheda alias la colonna A "Codice" (formula =E...) viene ricreata per tutte le righe.
Gli articoli con _ARCOD = 1 non compaiono nella scheda Articoli (vedi ESCLUDI_ARCOD).

Uso (da Terminale, senza >>>):
    python3 CreateArticles.py <modello.xlsx> <articoli_1> <articoli_5> <alias> <fornitori>
(trascina nel Terminale, uno dopo l'altro: lo script, il modello e i 4 file CSV)
Oppure trascina lo script e la cartella che contiene modello e CSV.

Risultato: "Articoli_<YYYY-MM-DD_HH-MM>.xlsx", nella cartella dei file CSV. Il modello non viene modificato.
"""
import datetime as dt
import re
import sys
from copy import copy
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties


class CreateArticles:
  NOME_USCITA = "Articoli.xlsx"
  FORMATO_DATA = "dd/mm/yyyy"
  FORMATO_ORA = "hh:mm"
  SENZA_NOME = "_SENZA_NOME_"   # nome interno delle colonne senza intestazione (non viene scritto)

  # Scheda Articoli: True = ricrea le formule regolari riga per riga (riga N -> articoli_1 riga N).
  #                  False = tiene le formule del modello cosi' come sono (consigliato se le hai
  #                          sistemate a mano), aggiungendone o togliendone in fondo se servono.
  RIGENERA_FORMULE_ARTICOLI = True

  # Articoli con questi valori in _ARCOD NON compaiono nella scheda Articoli
  # (restano invece nelle schede articoli_1 e articoli_5). Funziona con RIGENERA_FORMULE_ARTICOLI = True.
  ESCLUDI_ARCOD = ["1"]

  # ===================== FORMATI PER OGNI SCHEDA =====================
  # posizione: (riga delle intestazioni, colonna di partenza) nella scheda del modello
  CONFIG = {
    "articles_1": {
      "nome_foglio": "articoli_1",
      "riga_intestazioni": 1, "col_inizio": 1,
      "prima_testo": False, "numeri_auto": True,
      "formati": {
        "_arcod": "testo", "_aralt": "testo", "_ardtc": "data", "_ardta": "data",
        "_arric": "testo", "_arcos": "testo", "_arfor(1)": "testo",
      },
    },
    "articles_5": {
      "nome_foglio": "articoli_5",
      "riga_intestazioni": 1, "col_inizio": 1,
      "prima_testo": True, "numeri_auto": True,
      "formati": {"_arcod": "testo"},
    },
    "alias": {
      "nome_foglio": "alias",
      "riga_intestazioni": 1, "col_inizio": 2,      # la colonna A e' la formula "Codice"
      "prima_testo": False, "numeri_auto": False,
      "formati": {
        "codalias": "testo", "progr": "testo", "descriz": "testo", "articolo": "testo",
        "note1": "testo", "note2": "testo", "datcreaz": "data", "datagg": "data",
        "colli": "numero", "qta": "numero", "umis": "testo",
      },
    },
    "suppliers": {
      "nome_foglio": "fornitori",
      "riga_intestazioni": 2, "col_inizio": 1,      # la riga 1 del modello resta com'e'
      "prima_testo": False, "numeri_auto": True,
      "formati": {
        "_pcdcr": "data", "_pcdum": "data", "_pccap": "testo", "_pccfi": "testo",
        "_pctel": "testo", "_pcfax": "testo", "_pcabi": "testo", "_pccab": "testo",
        "dataultcons": "data", "_pcccb": "testo", "datainvio": "data", "orainvio": "ora",
        "_pccod": "testo", "_pcnpi": "testo",   # testo anche nel modello (serve alle formule)
      },
    },
  }
  ORDINE = ["articles_1", "articles_5", "alias", "suppliers"]
  # ===================================================================

  def __init__(self, logger=None):
    self.logger = logger

  def _log(self, msg: str) -> None:
    if self.logger:
      self.logger.info(msg)
    else:
      print(msg)

  @staticmethod
  def norm(s):
    return re.sub(r"\s+", " ", str(s)).strip().lower()

  @classmethod
  def riconosci(cls, path):
    """'fornitori_copia' -> 'fornitori'; None se il nome non e' uno dei 4."""
    stem = cls.norm(path.stem if path.suffix.lower() in (".csv", ".txt") else path.name)
    for chiave in sorted(cls.CONFIG, key=len, reverse=True):
      if re.search(rf"(^|[^a-z0-9]){re.escape(chiave)}_.*", stem) and \
          not re.search(rf"{re.escape(chiave)}\d", stem):
        return chiave
    return None

  @classmethod
  def leggi_csv(cls, path):
    enc = "utf-8-sig"
    campione = ""
    for candidate in ("utf-8-sig", "cp1252", "latin-1"):
      try:
        with open(path, encoding=candidate, newline="") as f:
          campione = f.read(50000)
        enc = candidate
        break
      except UnicodeDecodeError:
        continue
    # separatore = carattere piu' frequente nella riga delle intestazioni
    # (nomi come _ARQTA(1,1) contengono virgole: niente rilevamento automatico)
    prima = campione.splitlines()[0] if campione else ""
    sep = max(";,\t|", key=prima.count)
    if prima.count(sep) == 0:
      sep = ";"
    df = pd.read_csv(path, sep=sep, encoding=enc, dtype=str, keep_default_na=False)

    # colonne senza intestazione (es. un ';' finale in ogni riga): se sono vuote si scartano,
    # se contengono dati restano, con l'intestazione lasciata vuota
    tieni, nomi = [], []
    for j, c in enumerate(df.columns):
      if re.match(r"^Unnamed: \d+", str(c)):
        if (df.iloc[:, j].str.strip() == "").all():
          continue
        c = f"{cls.SENZA_NOME}{j + 1}"
      tieni.append(j)
      nomi.append(c)
    df = df.iloc[:, tieni]
    df.columns = nomi
    return df

  @staticmethod
  def vuoto(v):
    s = v.strip()
    return s == "" or set(s) <= {"0", "/", "-", "."}

  @classmethod
  def converti_date(cls, serie):
    """Legge date ggmmaaaa (25122026), gg/mm/aaaa o aaaa-mm-gg. Vuoti e 00000000 restano vuoti."""
    def una(v):
      v = v.strip()
      if cls.vuoto(v):
        return pd.NaT
      if v.isdigit():
        if len(v) == 7:               # zero iniziale perso: 1012027 -> 01012027
          v = "0" + v
        if len(v) == 8:
          return pd.to_datetime(v, format="%d%m%Y", errors="coerce")
        if len(v) == 6:
          return pd.to_datetime(v, format="%d%m%y", errors="coerce")
        return pd.NaT
      return pd.to_datetime(v, dayfirst=True, errors="coerce", format="mixed")
    return serie.map(una).astype("datetime64[ns]")

  @classmethod
  def leggi_ora(cls, v):
    """Legge ore come 1530, 153045, 15:30, 15.30. Restituisce datetime.time o None."""
    s = v.strip()
    if cls.vuoto(s):
      return None
    m = re.match(r"^(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?$", s)
    if m:
      h, mi, se = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    elif s.isdigit() and len(s) in (3, 4, 5, 6):
      s = s.zfill(4) if len(s) <= 4 else s.zfill(6)
      h, mi = int(s[:2]), int(s[2:4])
      se = int(s[4:6]) if len(s) == 6 else 0
    else:
      return None
    try:
      return dt.time(h, mi, se)
    except ValueError:
      return None

  @staticmethod
  def a_numero(v):
    """'12,5' -> 12.5 ; '1.234,50' -> 1234.5 ; non valido -> None"""
    s = v.strip().replace(" ", "")
    if re.match(r"^[+-]?\d{1,3}(\.\d{3})+(,\d+)?$", s):
      s = s.replace(".", "").replace(",", ".")
    else:
      s = s.replace(",", ".")
    try:
      f = float(s)
    except ValueError:
      return None
    return int(f) if f.is_integer() and not re.search(r"[.,]", v) else f

  @staticmethod
  def solo_numeri(serie):
    vals = [v.strip() for v in serie if v.strip() != ""]
    if not vals:
      return False
    for v in vals:
      if re.match(r"^[+-]?0\d", v):          # zeri iniziali: e' un codice, resta testo
        return False
      if not re.match(r"^[+-]?\d+([.,]\d+)?$", v):
        return False
    return True

  @classmethod
  def trova_foglio(cls, wb, chiave):
    nome = cls.CONFIG[chiave]["nome_foglio"] if chiave in cls.CONFIG else chiave
    for ws in wb.worksheets:
      if cls.norm(ws.title) == cls.norm(nome):
        return ws
    raise KeyError(f"nel modello manca la scheda '{nome}'")

  def scrivi_dati(self, ws, df, tipo):
    """Sostituisce i dati della scheda con quelli del CSV. Restituisce il numero di avvisi."""
    cfg = self.CONFIG[tipo]
    colonne = list(df.columns)
    r_int, c0 = cfg["riga_intestazioni"], cfg["col_inizio"]

    # controllo: le intestazioni del CSV devono coincidere con quelle del modello
    modello = [ws.cell(r_int, c0 + j).value for j in range(len(colonne))]
    intest = [None if str(c).startswith(self.SENZA_NOME) else c for c in colonne]   # intestazioni da scrivere
    for c in colonne:
      if str(c).startswith(self.SENZA_NOME):
        self._log(f"   ATTENZIONE: la colonna {c[len(self.SENZA_NOME):]} del CSV non ha intestazione ma contiene dati")
    diverse = [(m, c) for m, c in zip(modello, intest) if self.norm(m or "") != self.norm(c or "")]
    if diverse:
      self._log(
        f"   ATTENZIONE: {len(diverse)} intestazioni del CSV non coincidono con il modello "
        f"(es. modello '{diverse[0][0]}' / CSV '{diverse[0][1]}'): controlla le formule"
      )

    # tipo di ogni colonna
    fmt = cfg["formati"]
    tipi = []
    for j, c in enumerate(colonne):
      t = fmt.get(self.norm(c))
      if t is None and j == 0 and cfg["prima_testo"]:
        t = "testo"
      if t is None:
        t = "numero" if cfg["numeri_auto"] and len(df) and self.solo_numeri(df[c]) else "altro"
      tipi.append(t)
    date_conv = {j: self.converti_date(df[c]) for j, (c, t) in enumerate(zip(colonne, tipi)) if t == "data"}

    # svuota i vecchi dati (tutto sotto la riga delle intestazioni)
    if ws.max_row > r_int:
      ws.delete_rows(r_int + 1, ws.max_row - r_int)

    for j, c in enumerate(intest):                       # intestazioni dal CSV
      ws.cell(r_int, c0 + j).value = c

    avvisi = 0
    for i, riga in enumerate(df.itertuples(index=False, name=None)):
      r = r_int + 1 + i
      for j, v in enumerate(riga):
        t = tipi[j]
        col = c0 + j
        if t == "testo":
          if v != "":
            cella = ws.cell(r, col, v)
            cella.number_format = "@"
        elif t == "data":
          d = date_conv[j].iloc[i]
          if pd.notna(d):
            cella = ws.cell(r, col, d.to_pydatetime())
            cella.number_format = self.FORMATO_DATA
          elif not self.vuoto(v):
            avvisi += 1
            ws.cell(r, col, v)
        elif t == "ora":
          o = self.leggi_ora(v)
          if o is not None:
            cella = ws.cell(r, col, o)
            cella.number_format = self.FORMATO_ORA
          elif not self.vuoto(v):
            avvisi += 1
            ws.cell(r, col, v)
        elif t == "numero":
          if v.strip() != "":
            n = self.a_numero(v)
            if n is None:
              avvisi += 1
              ws.cell(r, col, v)
            else:
              ws.cell(r, col, n)
        else:
          if v != "":
            ws.cell(r, col, v)

    # filtro automatico: lo estende a tutte le righe dati
    if ws.auto_filter.ref:
      ws.auto_filter.ref = (
        f"{get_column_letter(1)}{r_int}:"
        f"{get_column_letter(c0 + len(colonne) - 1)}{r_int + len(df)}"
      )
    return avvisi

  @staticmethod
  def riempi_codice_alias(ws, n_righe):
    """Colonna A 'Codice' della scheda alias: =E2, =E3, ... una formula per ogni riga dati."""
    for r in range(2, 2 + n_righe):
      cella = ws.cell(r, 1, f"=E{r}")
      cella.number_format = "@"

  @staticmethod
  def formula_per_riga(formula, k, r):
    """Prende la formula della riga 2 del modello e la riscrive per la riga r della scheda Articoli,
    che legge la riga k di articoli_1/articoli_5. I riferimenti a quelle schede usano la riga k,
    quelli alle altre celle della stessa riga (A, L, P, T...) usano la riga r."""
    if not isinstance(formula, str) or not formula.startswith("="):
      return formula

    def sostituisci(m):
      riga = k if m.group(1) else r
      return f"{m.group(1) or ''}{m.group(2)}{riga}"
    return re.sub(
      r"(?<![A-Za-z0-9_])((?:articoli_1|articoli_5)!)?(\$?[A-Z]{1,3}\$?)2(?!\d)",
      sostituisci,
      formula,
    )

  def sistema_articoli(self, ws, ultima_riga_articoli_1, righe_incluse):
    """Adatta le righe di formule della scheda Articoli agli articoli di articoli_1.
    righe_incluse = numeri di riga di articoli_1 da mostrare nella scheda Articoli."""
    ncol = 23
    # riga di articoli_1 a cui punta ogni riga (dalla formula in colonna A)
    def punta(r):
      m = re.match(r"^=articoli_1!B(\d+)$", str(ws.cell(r, 1).value or ""))
      return int(m.group(1)) if m else None

    ks = {r: punta(r) for r in range(2, ws.max_row + 1)}
    righe = [r for r, k in ks.items() if k is not None]
    if not righe:
      self._log("   ATTENZIONE: nella scheda Articoli non trovo le formule =articoli_1!B..., non la modifico")
      return

    if self.RIGENERA_FORMULE_ARTICOLI:
      modello = {c: ws.cell(2, c).value for c in range(1, ncol + 1)}
      stile = {c: copy(ws.cell(2, c)._style) for c in range(1, ncol + 1)}
      fine = len(righe_incluse) + 1
      for i, k in enumerate(righe_incluse):
        r = i + 2
        for c in range(1, ncol + 1):
          cella = ws.cell(r, c)
          cella.value = self.formula_per_riga(modello[c], k, r)
          cella._style = copy(stile[c])
      for r in range(fine + 1, max(righe) + 1):
        for c in range(1, ncol + 1):
          ws.cell(r, c).value = None
      ultima_formula = max(fine, 2)
      self._log(f"   formule ricreate regolari: righe 2-{fine} ({len(righe_incluse)} articoli)")
    else:
      # righe che puntano oltre l'ultimo articolo: svuotate
      svuotate = 0
      for r in righe:
        if ks[r] > ultima_riga_articoli_1:
          for c in range(1, ncol + 1):
            ws.cell(r, c).value = None
          svuotate += 1
      # articoli in piu' rispetto alle formule: righe aggiunte in fondo copiando l'ultima
      aggiunte = 0
      r_ultima = righe[-1]
      k_max = max(ks[r] for r in righe)
      while k_max < ultima_riga_articoli_1:
        r_ultima += 1
        k_max += 1
        for c in range(1, ncol + 1):
          origine = ws.cell(r_ultima - 1, c)
          nuova = ws.cell(r_ultima, c)
          if origine.value is not None:
            nuova.value = Translator(origine.value, origin=origine.coordinate) \
              .translate_formula(nuova.coordinate)
          nuova._style = copy(origine._style)
        aggiunte += 1
      ultima_formula = max([r_ultima if aggiunte else 0] + [r for r in righe if ks[r] <= ultima_riga_articoli_1])
      if svuotate or aggiunte:
        self._log(f"   formule: {aggiunte} righe aggiunte in fondo, {svuotate} righe svuotate")

    if ws.max_row > ultima_formula:                       # toglie le righe vuote in fondo
      ws.delete_rows(ultima_formula + 1, ws.max_row - ultima_formula)
    if ws.auto_filter.ref:
      ws.auto_filter.ref = f"A1:{get_column_letter(ncol)}{ultima_formula}"

  @classmethod
  def raccogli(cls, argomenti):
    csvs = {}
    candidati = []
    for a in argomenti:
      p = Path(a).expanduser()
      elementi = sorted(p.iterdir()) if p.is_dir() else [p]
      for x in elementi:
        if not x.is_file() or x.name.startswith((".", "~")):
          continue
        if x.suffix.lower() in (".xlsx", ".xlsm"):
          if cls.norm(x.name) != cls.norm(cls.NOME_USCITA) and not re.match(
            r"^articoli_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}\.xlsx$", cls.norm(x.name)
          ):
            candidati.append(x)
        else:
          tipo = cls.riconosci(x)
          if tipo:
            csvs[tipo] = x
    return candidati, csvs

  def main(self, argomenti=None, modello_path=None):
    if argomenti is None:
      argomenti = sys.argv[1:]
    elif isinstance(argomenti, (str, Path)):
      argomenti = [argomenti]

    if not argomenti:
      raise ValueError("Trascina nel Terminale, dopo lo script, il file modello e i 4 file CSV.")

    candidati, csvs = self.raccogli(argomenti)

    if not csvs:
      raise FileNotFoundError("Non trovo i file CSV (articles_1, articles_5, alias, suppliers).")

    if modello_path is not None:
      modello = Path(modello_path).expanduser()
      if not modello.is_file():
        raise FileNotFoundError(f"File modello non trovato: {modello}")
    else:
      if len(candidati) != 1:
        if not candidati:
          raise FileNotFoundError("Manca il file modello (es. Articoli_copia.xlsx): trascinalo insieme ai CSV.")
        raise ValueError(
          "Ci sono piu' file .xlsx: trascina solo il modello (Articoli_copia.xlsx) insieme ai CSV:\n  "
          + "\n  ".join(str(c) for c in candidati)
        )
      modello = candidati[0]

    cartella = next(iter(csvs.values())).parent

    ts_str = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
    articoli_file = f"Articoli_{ts_str}.xlsx"
    uscita = cartella / articoli_file
    if uscita.resolve() == modello.resolve():
      uscita = cartella / "Articoli_nuovo.xlsx"

    self._log(f"Modello: {modello.name}")
    wb = load_workbook(modello)

    avvisi_tot, n_articoli, n_esclusi, incluse = 0, None, 0, []
    for tipo in self.ORDINE:
      if tipo not in csvs:
        self._log(f"{tipo}: file CSV non fornito, scheda lasciata com'e' nel modello")
        continue
      df = self.leggi_csv(csvs[tipo])
      ws = self.trova_foglio(wb, tipo)
      self._log(f"{tipo}: {csvs[tipo].name} -> {len(df)} righe, {len(df.columns)} colonne")
      avvisi = self.scrivi_dati(ws, df, tipo)
      if avvisi:
        self._log(f"   ATTENZIONE: {avvisi} valori non riconosciuti (date, ore o numeri), lasciati come testo")
      avvisi_tot += avvisi
      if tipo == "alias":
        self.riempi_codice_alias(ws, len(df))
      if tipo == "articles_1":
        n_articoli = len(df)
        col_cod = next((c for c in df.columns if self.norm(c) == "_arcod"), None)
        escludi = {str(x).strip() for x in self.ESCLUDI_ARCOD}
        if col_cod is not None and escludi:
          incluse = [i + 2 for i, v in enumerate(df[col_cod]) if v.strip() not in escludi]
        else:
          incluse = list(range(2, len(df) + 2))
        n_esclusi = len(df) - len(incluse)

    if n_articoli is not None:
      self._log("Articoli: aggiorno le formule")
      if n_esclusi:
        if self.RIGENERA_FORMULE_ARTICOLI:
          self._log(f"   esclusi dalla scheda Articoli: {n_esclusi} articoli con _ARCOD = {', '.join(self.ESCLUDI_ARCOD)}")
        else:
          self._log(
            "   ATTENZIONE: l'esclusione degli articoli funziona solo con "
            "RIGENERA_FORMULE_ARTICOLI = True: nessun articolo escluso"
          )
      self.sistema_articoli(self.trova_foglio(wb, "Articoli"), n_articoli + 1, incluse)

    wb.calculation = CalcProperties(fullCalcOnLoad=True)   # Excel ricalcola le formule all'apertura
    wb.save(uscita)
    self._log(f"\nFatto. File creato:\n{uscita}")
    return uscita


if __name__ == "__main__":
  try:
    CreateArticles().main()
  except (ValueError, FileNotFoundError) as exc:
    sys.exit(str(exc))
