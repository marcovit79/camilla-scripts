# Camilla Scripts

Data processing and analytics tools for transforming and validating **Mexal** ERP exports using **Apache Spark SQL**.

The repository provides an interactive **RStudio / `sparklyr`** environment (`rProject/`) for executing parameterized Spark SQL pipelines, debugging, and data exploration.

---

## Project Structure

```text
camilla-scripts/
├── rProject/                   # Interactive RStudio environment
│   ├── rProject.Rproj          # RStudio project file
│   ├── sparkUtils.R            # Helper functions for SQL parsing, substitution, and execution
│   ├── executeSqlFile.R        # Interactive script to run the SQL pipeline via sparklyr
│   ├── sql/                    # Parameterized Spark SQL scripts
│   │   ├── compute_foglio_articoli.sql
│   │   └── check_foglio_articoli.sql
│   └── mexal_exports/          # Input CSV files exported from Mexal / Google Drive (git-ignored)
└── LICENSE                     # GNU General Public License v3.0
```

---

## SQL File Format

SQL scripts in `rProject/sql/` use a custom multi-statement format:
- **Statement Delimiters**: Individual SQL statements are separated by lines starting with `===` (e.g., `=== Read alias`), which act as section headers/comments.
- **Variable Placeholders**: Dynamic values and file paths use `${VAR_NAME}` syntax (e.g., `LOCATION 'file://${ALIAS_CSV_PATH}'`), which are substituted prior to execution.

### Current SQL Pipelines
- **`compute_foglio_articoli.sql`**: Loads raw Mexal CSV exports (`alias.csv`, `articoli_1.csv`, `articoli_5.csv`, `fornitori.csv` with `ISO-8859-1` encoding and `;` delimiter) into external Spark tables and creates the `foglio_articoli` temporary view with computed fields (unit conversions, VAT, price per kg/lt, and markup/ricarico).
- **`check_foglio_articoli.sql`**: Loads a reference Google Drive export (`foglio_articoli_da_drive_*.csv`) and creates the `foglio_articoli_diffs` temporary view comparing the computed `foglio_articoli` view against the Drive sheet to highlight mismatches or missing records.

---

## Usage

### Interactive Execution in R (`rProject`)

#### Prerequisites
- **R** and **RStudio**
- R packages: `sparklyr`, `dplyr`, `DBI`
- A local Spark installation managed via `sparklyr` (e.g., `sparklyr::spark_install()`)
- Input CSV files placed in `rProject/mexal_exports/`:
  - `alias.csv`
  - `articoli_1.csv`
  - `articoli_5.csv`
  - `fornitori.csv`
  - `foglio_articoli_da_drive_2026_03_01.csv` (for validation)

#### Running Interactively
1. Open `rProject/rProject.Rproj` in RStudio.
2. Ensure the `rProject/mexal_exports/` directory contains the required CSV files.
3. Run `executeSqlFile.R` to connect to a local Spark instance, execute the SQL scripts, and query the resulting views (`foglio_articoli`, `foglio_articoli_diffs`) directly into R data frames.

---

## License

This project is licensed under the **GNU General Public License v3.0** — see the [LICENSE](LICENSE) file for details.
