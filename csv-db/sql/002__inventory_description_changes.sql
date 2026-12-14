=== Definisci vista variazioni descrizione articolo dallo storico inventario
CREATE OR REPLACE VIEW inventory_description_changes AS
  WITH daily_snapshot AS (
    SELECT
      "Codice_articolo" AS codice_articolo,
      CAST("reference_date" AS DATE) AS reference_date,
      TRIM(COALESCE("Descrizione_articolo", '')) AS descrizione_articolo
    FROM inventory_all
    WHERE "Codice_articolo" IS NOT NULL
    QUALIFY ROW_NUMBER() OVER (
      PARTITION BY "Codice_articolo", "reference_date"
      ORDER BY "export_ts" DESC, "file_name" DESC, "row_number" ASC
    ) = 1
  ),
  with_prev AS (
    SELECT
      codice_articolo,
      reference_date,
      LAG(reference_date) OVER (
        PARTITION BY codice_articolo
        ORDER BY reference_date
      ) AS prev_reference_date,
      descrizione_articolo,
      LAG(descrizione_articolo) OVER (
        PARTITION BY codice_articolo
        ORDER BY reference_date
      ) AS prev_descrizione_articolo
    FROM daily_snapshot
  )
  SELECT
    codice_articolo,
    prev_reference_date,
    reference_date AS change_day,
    prev_descrizione_articolo AS old_description,
    descrizione_articolo AS new_description
  FROM with_prev
  WHERE prev_reference_date IS NOT NULL
    AND descrizione_articolo <> prev_descrizione_articolo
  ORDER BY codice_articolo, change_day
;

=== Commenti vista e colonne: inventory_description_changes
COMMENT ON VIEW inventory_description_changes IS 'Storico delle variazioni di descrizione articolo rilevate dagli snapshot giornalieri di inventory_all (prima e dopo ogni modifica).';
COMMENT ON COLUMN inventory_description_changes."codice_articolo" IS 'Codice articolo / SKU Mexal (join con articles_1_anag.ARCOD).';
COMMENT ON COLUMN inventory_description_changes."prev_reference_date" IS 'Data di riferimento dello snapshot precedente in cui era presente la vecchia descrizione (DATE).';
COMMENT ON COLUMN inventory_description_changes."change_day" IS 'Data di riferimento dello snapshot in cui la descrizione risulta modificata (DATE).';
COMMENT ON COLUMN inventory_description_changes."old_description" IS 'Descrizione articolo prima della variazione.';
COMMENT ON COLUMN inventory_description_changes."new_description" IS 'Descrizione articolo dopo la variazione.';
