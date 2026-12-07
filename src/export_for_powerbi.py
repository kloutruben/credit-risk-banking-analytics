"""
Exporta marts.score_credito e todas as tabelas do schema 'marts' do DuckDB
para formatos Parquet e CSV visando consumo no Power BI.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Exporta tabelas do schema marts (incluindo marts.score_credito) para Parquet e CSV."
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=Path("data/warehouse.duckdb"),
        help="Caminho para o ficheiro warehouse.duckdb (padrão: data/warehouse.duckdb).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/powerbi"),
        help="Pasta de destino para subpastas parquet/ e csv/ (padrão: data/powerbi).",
    )
    parser.add_argument(
        "--formats",
        nargs="+",
        choices=["parquet", "csv"],
        default=["parquet", "csv"],
        help="Formatos a exportar (padrão: parquet csv).",
    )
    return parser.parse_args()


def sql_escape_path(path: Path) -> str:
    """Escapa aspas simples para uso seguro em comandos COPY do DuckDB."""
    return str(path.resolve()).replace("'", "''")


def list_marts_objects(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Lista tabelas e vistas existentes no schema marts, priorizando marts.score_credito."""
    rows = con.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'marts'
        ORDER BY
            CASE WHEN table_name = 'score_credito' THEN 0 ELSE 1 END,
            table_name
        """
    ).fetchall()
    return [r[0] for r in rows]


def export_object(
    con: duckdb.DuckDBPyConnection,
    table_name: str,
    parquet_dir: Path | None,
    csv_dir: Path | None,
) -> dict[str, int]:
    """Exporta uma tabela/vista de marts para Parquet e/ou CSV e devolve contagem de linhas."""
    full_name = f"marts.{table_name}"
    row_count = int(con.execute(f"SELECT COUNT(*) FROM {full_name}").fetchone()[0])

    if parquet_dir is not None:
        out_parquet = parquet_dir / f"{table_name}.parquet"
        con.execute(
            f"COPY (SELECT * FROM {full_name}) TO '{sql_escape_path(out_parquet)}' (FORMAT PARQUET, COMPRESSION ZSTD);"
        )

    if csv_dir is not None:
        out_csv = csv_dir / f"{table_name}.csv"
        con.execute(
            f"COPY (SELECT * FROM {full_name}) TO '{sql_escape_path(out_csv)}' (FORMAT CSV, HEADER TRUE);"
        )

    return {"rows": row_count}


def main() -> None:
    args = parse_args()
    if not args.db_path.exists():
        raise FileNotFoundError(
            f"Base de dados não encontrada em '{args.db_path}'. "
            "Corre primeiro 'python src/load_to_duckdb.py', 'dbt build --profiles-dir .' e 'python src/credit_scoring.py'."
        )

    use_parquet = "parquet" in args.formats
    use_csv = "csv" in args.formats

    parquet_dir = args.output_dir / "parquet" if use_parquet else None
    csv_dir = args.output_dir / "csv" if use_csv else None

    if parquet_dir is not None:
        parquet_dir.mkdir(parents=True, exist_ok=True)
    if csv_dir is not None:
        csv_dir.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(args.db_path), read_only=True)
    try:
        objects = list_marts_objects(con)
        if not objects:
            raise RuntimeError("Nenhuma tabela ou vista encontrada no schema 'marts'.")

        print(f"A exportar {len(objects)} objectos de 'marts' a partir de '{args.db_path}'...")
        for obj in objects:
            stats = export_object(con, obj, parquet_dir, csv_dir)
            print(f"  ✔ marts.{obj:<26} -> {stats['rows']:>10,} linhas")

        print(f"\nConcluído. Ficheiros gravados em '{args.output_dir.resolve()}'.")
    finally:
        con.close()


if __name__ == "__main__":
    main()