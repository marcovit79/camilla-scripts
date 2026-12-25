=== Definisci vista di decodifica delle sigle documento Mexal
CREATE OR REPLACE VIEW mexal_document_types AS
  SELECT
    "Sigla",
    "Meaning",
    "Movement_in_journal",
    "Effect_on_stock"
  FROM (
    VALUES
      -- Warehouse-moving documents present in warehouse_journal_all
      ('CO', 'Corrispettivo (POS / cash register sale)', '+ Scarico', 'Decreases stock'),
      ('BF', 'Bolla Fornitore (supplier DDT / goods receipt)', '+ Carico', 'Increases stock'),
      ('SL', 'Scarico Lavorazione (processing / BOM component issue)', '+ Scarico', 'Decreases stock'),
      ('BC', 'Bolla di Consegna (customer DDT / delivery note)', '+ Scarico', 'Decreases stock'),
      ('CL', 'Carico Lavorazione (processing / BOM finished-goods receipt)', '+ Carico', 'Increases stock'),
      ('RC', 'Reso Cliente (customer return)', '- Scarico', 'Increases stock'),
      ('FT', 'Fattura (immediate sales invoice)', '+ Scarico', 'Decreases stock'),
      ('RF', 'Reso Fornitore (return to supplier)', '- Carico', 'Decreases stock'),
      ('FF', 'Fattura Fornitore (supplier invoice with stock load)', '+ Carico', 'Increases stock'),
      ('NF', 'Nota di Credito Fornitore (supplier credit note)', '- Carico', 'Decreases stock'),
      ('NC', 'Nota di Credito Cliente (customer credit note)', '- Scarico', 'Increases stock'),
      ('BS', 'Bolla di Scarico (internal / non-sales warehouse issue)', '+ Scarico', 'Decreases stock'),
      -- Other standard Mexal warehouse-moving documents
      ('IN', 'Inventario / Rettifica d''Inventario (opening inventory / stock adjustment)', 'Inventario', 'Sets / adjusts stock'),
      ('RI', 'Ricevuta Fiscale (fiscal receipt)', '+ Scarico', 'Decreases stock'),
      ('FC', 'Fattura Corrispettivi (invoice from receipts)', '+ Scarico', 'Decreases stock'),
      ('FS', 'Fattura IVA Sospesa (suspended-VAT sales invoice)', '+ Scarico', 'Decreases stock'),
      ('CR', 'Reso / Storno Corrispettivo (receipt return / reversal)', '- Scarico', 'Increases stock'),
      ('NS', 'Nota di Credito IVA Sospesa (suspended-VAT credit note)', '- Scarico', 'Increases stock'),
      -- Standard Mexal non-warehouse documents (orders / quotes)
      ('OC', 'Ordine Cliente (customer order)', 'None', 'No stock effect (updates commitments)'),
      ('OF', 'Ordine Fornitore (supplier order)', 'None', 'No stock effect (updates incoming orders)'),
      ('PR', 'Preventivo (sales quote)', 'None', 'No stock effect')
  ) AS t("Sigla", "Meaning", "Movement_in_journal", "Effect_on_stock")
;

=== Commenti vista e colonne: mexal_document_types
COMMENT ON VIEW mexal_document_types IS 'Tabella di decodifica delle sigle documento standard Mexal (join con warehouse_journal.Sigla_documento / warehouse_journal_all.Sigla_documento).';
COMMENT ON COLUMN mexal_document_types."Sigla" IS 'Sigla documento a due lettere Mexal (join con warehouse_journal.Sigla_documento).';
COMMENT ON COLUMN mexal_document_types."Meaning" IS 'Descrizione del tipo di documento Mexal.';
COMMENT ON COLUMN mexal_document_types."Movement_in_journal" IS 'Segno e tipo movimento atteso nel giornale di magazzino Mexal (-GIORMAG).';
COMMENT ON COLUMN mexal_document_types."Effect_on_stock" IS 'Effetto netto del documento sulla giacenza di magazzino.';
