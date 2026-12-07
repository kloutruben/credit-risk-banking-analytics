#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
load_to_duckdb.py
=================
Carrega os ficheiros gerados por generate_data.py para o armazém DuckDB
(data/warehouse.duckdb), no schema `raw`. É a camada "bronze": os dados
entram tal como vieram do core bancário, sem transformações.
A partir daqui, o dbt faz o resto (staging -> marts).

Uso:
    python src/load_to_duckdb.py
    python src/load_to_duckdb.py --raw data/raw --db data/warehouse.duckdb
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import duckdb

TABELAS = [
    "clientes",
    "contas",
    "emprestimos",
    "pagamentos_emprestimo",
    "transacoes",
    "validacao_anomalias",
]


def localizar_ficheiro(pasta: Path, tabela: str) -> tuple[Path, str] | None:
    """Devolve (caminho, leitor DuckDB) para o CSV ou Parquet da tabela."""
    csv = pasta / f"{tabela}.csv"
    parquet = pasta / f"{tabela}.parquet"
    if csv.exists():
        return csv, f"read_csv_auto('{csv.as_posix()}', header = true, sample_size = -1)"
    if parquet.exists():
        return parquet, f"read_parquet('{parquet.as_posix()}')"
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description="Carrega os dados brutos para o DuckDB")
    ap.add_argument("--raw", default="data/raw", help="pasta com os CSV/Parquet")
    ap.add_argument("--db", default="data/warehouse.duckdb", help="ficheiro DuckDB de destino")
    args = ap.parse_args()

    pasta = Path(args.raw)
    db = Path(args.db)
    db.parent.mkdir(parents=True, exist_ok=True)

    em_falta = [t for t in TABELAS if localizar_ficheiro(pasta, t) is None]
    if em_falta:
        sys.exit(f"✖ Ficheiros em falta em {pasta}: {', '.join(em_falta)}\n"
                 f"  Corre primeiro: python src/generate_data.py")

    t0 = time.time()
    con = duckdb.connect(str(db))
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")

    print(f"▶ A carregar para {db.resolve()} (schema raw)")
    for tabela in TABELAS:
        _, leitor = localizar_ficheiro(pasta, tabela)
        con.execute(f"CREATE OR REPLACE TABLE raw.{tabela} AS SELECT * FROM {leitor}")
        n = con.execute(f"SELECT COUNT(*) FROM raw.{tabela}").fetchone()[0]
        print(f"   ✔ raw.{tabela:<24} {n:>10,} linhas")

    con.close()
    print(f"\n✔ Concluído em {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
