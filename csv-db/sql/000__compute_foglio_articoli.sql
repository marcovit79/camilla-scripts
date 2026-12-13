=== Definisci vista foglio articoli del drive magazzino senza formule
CREATE OR REPLACE VIEW foglio_articoli_no_formule AS
  SELECT
    art_1.arcod AS codice_articolo,
    art_1.arann AS nd_column_flag,
    art_1.ardes || coalesce(art_1.aragg, '') AS descrizione_articolo,
    strftime(try_strptime(art_1.ardtc, '%d%m%Y'), '%Y-%m-%d') AS data_config_articolo,
    art_alias.codalias AS descrizione_breve_articolo,
    art_alias.descriz AS descrizione_breve_2_articolo,
    art_1.ARUM1 AS unit_misura_articolo,
    art_1.ARUM2 AS unit_misura_2_articolo,
    try_cast(
      replace(replace(art_1.ARKOEPTA, '.', ''), ',', '.')
      AS DECIMAL(12, 6)
    ) AS coeff_um1_to_um2_articolo,
    art_1.ARALT AS cod_barre_articolo,
    art_1.GRPMERCE AS codice_categoria,
    art_cat.Descrizione AS descrizione_categoria,
    art_1.NATURA AS codice_tipologia,
    nat.Descrizione AS descrizione_tipologia,
    art_1.ARFOR_1 AS codice_fornitore,
    (
      CASE
        WHEN art_1.ARFOR_1 = '60100001' THEN 'Prova 1'
        WHEN art_1.ARFOR_1 = '50100001' THEN 'Camilla'
        ELSE f.PCRIC
      END
    ) AS descrizione_fornitore,
    try_cast(
      replace(replace(art_1.ARCUP, '.', ''), ',', '.')
      AS DECIMAL(12, 6)
    ) AS costo_articolo,
    art_1.ARIVA AS iva_articolo_str,
    (
      CASE
        WHEN art_1.ARIVA IN ('F02,2', 'S74', 'Q01') THEN NULL
        ELSE try_cast(
          replace(replace(art_1.ARIVA, '.', ''), ',', '.')
          AS DECIMAL(12, 6)
        )
      END
    ) AS iva_articolo,
    try_cast(
      replace(replace(art_5.arprz_1, '.', ''), ',', '.')
      AS DECIMAL(12, 6)
    ) AS prezzo_articolo,
    art_1.ARLIS AS ricarico_rif_articolo
  FROM
    articles_1_anag art_1
    LEFT JOIN alias_articles art_alias
      ON art_1.arcod = art_alias.articolo
    LEFT JOIN suppliers f
      ON f.pccod = art_1.arfor_1
    LEFT JOIN articles_5_prices art_5
      ON art_5.arcod = art_1.arcod
    LEFT JOIN articles_natures nat
      ON art_1.NATURA = nat.Codice
    LEFT JOIN articles_categories art_cat
      ON art_1.GRPMERCE = art_cat.Codice
;

=== Definisci vista foglio articoli del drive magazzino con anche le formule
CREATE OR REPLACE VIEW foglio_articoli AS
  SELECT
    *,
    (
      prezzo_articolo / nullif(coeff_um1_to_um2_articolo, 0)
    ) AS prezzo_al_kg_o_lt,
    (
      (
        prezzo_articolo
        /
        nullif(
          costo_articolo * (1 + (iva_articolo / 100)),
          0
        )
      )
      - 1
    ) AS ricarico
  FROM
    foglio_articoli_no_formule
;
