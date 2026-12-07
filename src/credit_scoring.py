"""
Fase 4: Credit Scoring (Scorecard 300-850 + Regressão Logística com AUC e KS)
Lê os marts do DuckDB, adapta-se aos nomes de colunas reais do schema marts,
calcula scorecard (300-850) e PD (Regressão Logística) e grava marts.score_credito.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, roc_auc_score, roc_curve
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera scorecard (300-850) e modelo de PD (Regressão Logística) no DuckDB."
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=Path("data/warehouse.duckdb"),
        help="Caminho para o ficheiro warehouse.duckdb (padrão: data/warehouse.duckdb).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Semente aleatória para reprodutibilidade (padrão: 42).",
    )
    return parser.parse_args()


def get_table_columns(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> list[str]:
    rows = con.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = ? AND table_name = ?
        ORDER BY ordinal_position
        """,
        [schema, table],
    ).fetchall()
    return [r[0] for r in rows]


def col_expr(alias: str, cols: list[str], candidates: list[str], default_sql: str) -> str:
    """Retorna '<alias>.<coluna>' se existir, ou '<default_sql>' literal caso contrário."""
    col_set = set(cols)
    for cand in candidates:
        if cand in col_set:
            return f"{alias}.{cand}"
    return default_sql


def load_features(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Extrai features de crédito, cliente e comportamento transacional usando colunas reais."""
    tables = {
        row[0]
        for row in con.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'marts'
            """
        ).fetchall()
    }

    required = {"fato_credito", "dim_cliente", "fato_transacoes"}
    missing = required - tables
    if missing:
        raise RuntimeError(
            f"Tabelas em falta no schema marts: {sorted(missing)}. "
            "Corre primeiro 'python src/load_to_duckdb.py' e 'dbt build --profiles-dir .'."
        )

    fc_cols = get_table_columns(con, "marts", "fato_credito")
    dc_cols = get_table_columns(con, "marts", "dim_cliente")
    ft_cols = get_table_columns(con, "marts", "fato_transacoes")
    dco_cols = get_table_columns(con, "marts", "dim_conta") if "dim_conta" in tables else []

    e_emp_id = col_expr("fc", fc_cols, ["emprestimo_id", "credito_id", "contrato_id"], "ROW_NUMBER() OVER ()")
    e_cli_id = col_expr("fc", fc_cols, ["cliente_id"], "NULL")
    e_conta_fc = col_expr("fc", fc_cols, ["conta_id"], "NULL")
    e_safra = col_expr("fc", fc_cols, ["safra_concessao", "safra", "data_concessao"], "NULL")
    e_dti = col_expr("fc", fc_cols, ["dti_taxa_endividamento", "dti", "taxa_endividamento"], "0.0")
    e_atraso = col_expr("fc", fc_cols, ["dias_atraso_atual", "dias_atraso", "dias_atraso_max"], "0.0")
    e_exp = col_expr("fc", fc_cols, ["exposicao_aoa", "saldo_devedor_aoa", "exposicao"], "0.0")
    e_montante = col_expr("fc", fc_cols, ["montante_emprestimo", "valor_emprestimo_aoa", "montante_aoa"], "0.0")
    e_prazo = col_expr("fc", fc_cols, ["prazo_meses", "prazo"], "12.0")
    e_taxa = col_expr("fc", fc_cols, ["taxa_juro_anual", "taxa_juro"], "0.0")
    e_default = col_expr("fc", fc_cols, ["flag_default", "is_default", "default_flag"], "0")

    e_renda = col_expr("dc", dc_cols, ["renda_mensal_aoa", "renda_mensal", "renda_aoa"], "150000.0")
    e_antig = col_expr("dc", dc_cols, ["antiguidade_meses", "meses_relacionamento"], "12.0")
    e_idade = col_expr("dc", dc_cols, ["idade"], "30.0")

    e_valor_tx = col_expr("t", ft_cols, ["valor_aoa", "valor_assinado_aoa", "valor"], "0.0")
    e_tipo_tx = col_expr("t", ft_cols, ["tipo_transacao", "tipo", "direcao"], "''")
    e_canal_tx = col_expr("t", ft_cols, ["canal_nome", "canal", "canal_id"], "''")
    has_conta_ft = "conta_id" in set(ft_cols)
    has_cli_ft = "cliente_id" in set(ft_cols)

    has_dim_conta = "dim_conta" in tables and "cliente_id" in set(dco_cols) and "conta_id" in set(dco_cols)
    if has_dim_conta and has_conta_ft:
        tx_cte = f"""
        tx_cliente AS (
            SELECT
                dco.cliente_id AS cliente_id,
                COUNT(*) AS qtd_transacoes,
                COALESCE(SUM(ABS(CAST({e_valor_tx} AS DOUBLE))), 0.0) AS volume_transacionado_aoa,
                COALESCE(
                    SUM(
                        CASE
                            WHEN UPPER(COALESCE(CAST({e_tipo_tx} AS VARCHAR), '')) LIKE '%LEVANT%'
                              OR UPPER(COALESCE(CAST({e_tipo_tx} AS VARCHAR), '')) LIKE '%SAQUE%'
                              OR UPPER(COALESCE(CAST({e_tipo_tx} AS VARCHAR), '')) LIKE '%CASH%'
                              OR UPPER(COALESCE(CAST({e_canal_tx} AS VARCHAR), '')) LIKE '%ATM%'
                              OR UPPER(COALESCE(CAST({e_canal_tx} AS VARCHAR), '')) LIKE '%EXPRESS%'
                              OR UPPER(COALESCE(CAST({e_canal_tx} AS VARCHAR), '')) LIKE '%BALC%'
                            THEN ABS(CAST({e_valor_tx} AS DOUBLE))
                            ELSE 0.0
                        END
                    ),
                    0.0
                ) AS volume_levantamentos_aoa
            FROM marts.fato_transacoes t
            JOIN marts.dim_conta dco
                ON t.conta_id = dco.conta_id
            GROUP BY dco.cliente_id
        ),
        """
        tx_join_sql = "LEFT JOIN tx_cliente tx ON fc.cliente_id = tx.cliente_id"
        tx_select_sql = """
            COALESCE(CAST(tx.qtd_transacoes AS DOUBLE), 0.0) AS qtd_transacoes,
            COALESCE(CAST(tx.volume_transacionado_aoa AS DOUBLE), 0.0) AS volume_transacionado_aoa,
            COALESCE(CAST(tx.volume_levantamentos_aoa AS DOUBLE), 0.0) AS volume_levantamentos_aoa,
        """
    elif has_cli_ft:
        tx_cte = f"""
        tx_cliente AS (
            SELECT
                t.cliente_id AS cliente_id,
                COUNT(*) AS qtd_transacoes,
                COALESCE(SUM(ABS(CAST({e_valor_tx} AS DOUBLE))), 0.0) AS volume_transacionado_aoa,
                COALESCE(
                    SUM(
                        CASE
                            WHEN UPPER(COALESCE(CAST({e_tipo_tx} AS VARCHAR), '')) LIKE '%LEVANT%'
                              OR UPPER(COALESCE(CAST({e_tipo_tx} AS VARCHAR), '')) LIKE '%SAQUE%'
                              OR UPPER(COALESCE(CAST({e_tipo_tx} AS VARCHAR), '')) LIKE '%CASH%'
                              OR UPPER(COALESCE(CAST({e_canal_tx} AS VARCHAR), '')) LIKE '%ATM%'
                              OR UPPER(COALESCE(CAST({e_canal_tx} AS VARCHAR), '')) LIKE '%EXPRESS%'
                              OR UPPER(COALESCE(CAST({e_canal_tx} AS VARCHAR), '')) LIKE '%BALC%'
                            THEN ABS(CAST({e_valor_tx} AS DOUBLE))
                            ELSE 0.0
                        END
                    ),
                    0.0
                ) AS volume_levantamentos_aoa
            FROM marts.fato_transacoes t
            GROUP BY t.cliente_id
        ),
        """
        tx_join_sql = "LEFT JOIN tx_cliente tx ON fc.cliente_id = tx.cliente_id"
        tx_select_sql = """
            COALESCE(CAST(tx.qtd_transacoes AS DOUBLE), 0.0) AS qtd_transacoes,
            COALESCE(CAST(tx.volume_transacionado_aoa AS DOUBLE), 0.0) AS volume_transacionado_aoa,
            COALESCE(CAST(tx.volume_levantamentos_aoa AS DOUBLE), 0.0) AS volume_levantamentos_aoa,
        """
    else:
        tx_cte = ""
        tx_join_sql = ""
        tx_select_sql = """
            0.0 AS qtd_transacoes,
            0.0 AS volume_transacionado_aoa,
            0.0 AS volume_levantamentos_aoa,
        """

    query = f"""
    WITH {tx_cte}
    base AS (
        SELECT
            {e_emp_id} AS emprestimo_id,
            {e_cli_id} AS cliente_id,
            {e_conta_fc} AS conta_id,
            {e_safra} AS safra_concessao,
            COALESCE(CAST({e_dti} AS DOUBLE), 0.0) AS dti,
            COALESCE(CAST({e_atraso} AS DOUBLE), 0.0) AS dias_atraso_atual,
            COALESCE(CAST({e_exp} AS DOUBLE), 0.0) AS exposicao_aoa,
            COALESCE(CAST({e_montante} AS DOUBLE), 0.0) AS montante_emprestimo,
            COALESCE(CAST({e_prazo} AS DOUBLE), 12.0) AS prazo_meses,
            COALESCE(CAST({e_taxa} AS DOUBLE), 0.0) AS taxa_juro_anual,
            COALESCE(CAST({e_renda} AS DOUBLE), 150000.0) AS renda_mensal_aoa,
            COALESCE(CAST({e_antig} AS DOUBLE), 12.0) AS antiguidade_meses,
            COALESCE(CAST({e_idade} AS DOUBLE), 30.0) AS idade,
            {tx_select_sql}
            CAST({e_default} AS INTEGER) AS flag_default
        FROM marts.fato_credito fc
        LEFT JOIN marts.dim_cliente dc
            ON fc.cliente_id = dc.cliente_id
        {tx_join_sql}
    )
    SELECT * FROM base
    """
    return con.execute(query).df()


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Cria indicadores derivados (ex.: rácio de levantamentos e utilização)."""
    out = df.copy()
    out["racio_levantamento"] = np.where(
        out["volume_transacionado_aoa"] > 0,
        np.clip(out["volume_levantamentos_aoa"] / out["volume_transacionado_aoa"], 0.0, 1.0),
        0.0,
    )
    out["utilizacao_renda"] = np.where(
        out["renda_mensal_aoa"] > 0,
        np.clip(out["exposicao_aoa"] / (out["renda_mensal_aoa"] * 12.0), 0.0, 5.0),
        2.0,
    )
    out["log_renda_aoa"] = np.log1p(np.maximum(out["renda_mensal_aoa"], 0.0))
    out["log_exposicao_aoa"] = np.log1p(np.maximum(out["exposicao_aoa"], 0.0))
    return out


def compute_rule_scorecard(df: pd.DataFrame) -> pd.Series:
    """Scorecard baseado em regras (escala 300 a 850; quanto maior o score, menor o risco)."""
    score = np.full(len(df), 720.0, dtype=float)

    dti = df["dti"].clip(0.0, 2.0)
    score -= np.where(dti > 0.50, 110.0, np.where(dti >= 0.30, 55.0, -15.0))

    atraso = df["dias_atraso_atual"].clip(0.0, 365.0)
    score -= np.where(
        atraso >= 90,
        190.0,
        np.where(atraso >= 30, 110.0, np.where(atraso > 0, 50.0, -10.0)),
    )

    renda = df["renda_mensal_aoa"]
    score -= np.where(
        renda <= 150_000,
        65.0,
        np.where(renda < 500_000, 20.0, np.where(renda >= 1_500_000, -25.0, 0.0)),
    )

    antig = df["antiguidade_meses"]
    score += np.where(antig >= 36, 25.0, np.where(antig >= 12, 10.0, -25.0))

    lev = df["racio_levantamento"]
    score -= np.where(lev >= 0.60, 40.0, np.where(lev >= 0.35, 15.0, 0.0))

    return pd.Series(np.clip(np.rint(score), 300, 850).astype(int), index=df.index)


def compute_ks_statistic(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Calcula a estatística Kolmogorov-Smirnov (KS) para modelos de crédito."""
    fpr, tpr, _ = roc_curve(y_true, y_score)
    return float(np.max(np.abs(tpr - fpr)))


def fit_logistic_pd(df: pd.DataFrame, seed: int) -> tuple[pd.Series, dict]:
    """Treina regressão logística para PD e devolve probabilidades + métricas."""
    feature_cols = [
        "dti",
        "dias_atraso_atual",
        "log_renda_aoa",
        "log_exposicao_aoa",
        "antiguidade_meses",
        "racio_levantamento",
        "utilizacao_renda",
    ]
    X = df[feature_cols]
    y = df["flag_default"].astype(int).values

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=seed, stratify=y
    )

    pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(max_iter=1000, random_state=seed)),
        ]
    )

    pipeline.fit(X_train, y_train)
    pd_test = pipeline.predict_proba(X_test)[:, 1]
    pred_test = (pd_test >= 0.50).astype(int)

    auc = float(roc_auc_score(y_test, pd_test))
    ks = compute_ks_statistic(y_test, pd_test)
    cm = confusion_matrix(y_test, pred_test)

    pd_all = pd.Series(pipeline.predict_proba(X)[:, 1], index=df.index)
    metrics = {
        "auc": auc,
        "ks": ks,
        "confusion_matrix": cm,
        "test_size": len(y_test),
    }
    return pd_all, metrics


def score_to_300_850_from_pd(pd_series: pd.Series) -> pd.Series:
    """Converte probabilidade de default (0 a 1) para escala 300-850."""
    clipped_pd = np.clip(pd_series.values, 1e-6, 1.0 - 1e-6)
    score = 300.0 + (1.0 - clipped_pd) * (850.0 - 300.0)
    return pd.Series(np.clip(np.rint(score), 300, 850).astype(int), index=pd_series.index)


def assign_risk_band(score_series: pd.Series) -> pd.Series:
    """Segmenta o score (300-850) em 4 faixas de risco."""
    conditions = [
        score_series >= 700,
        score_series >= 600,
        score_series >= 500,
    ]
    choices = ["Baixo", "Médio", "Alto"]
    return pd.Series(
        np.select(conditions, choices, default="Muito Alto"),
        index=score_series.index,
    )


def main() -> None:
    args = parse_args()
    if not args.db_path.exists():
        raise FileNotFoundError(
            f"Base de dados não encontrada em '{args.db_path}'. "
            "Corre primeiro 'python src/load_to_duckdb.py' e 'dbt build --profiles-dir .'."
        )

    con = duckdb.connect(str(args.db_path))
    try:
        raw_df = load_features(con)
        feat_df = build_features(raw_df)

        feat_df["score_regras"] = compute_rule_scorecard(feat_df)
        pd_log, metrics = fit_logistic_pd(feat_df, seed=args.seed)

        feat_df["pd_logistica"] = np.round(pd_log, 6)
        feat_df["score_logistica"] = score_to_300_850_from_pd(pd_log)
        feat_df["score_final_300_850"] = np.rint(
            0.5 * feat_df["score_regras"] + 0.5 * feat_df["score_logistica"]
        ).astype(int)
        feat_df["faixa_risco"] = assign_risk_band(feat_df["score_final_300_850"])

        output_cols = [
            "emprestimo_id",
            "cliente_id",
            "dti",
            "dias_atraso_atual",
            "racio_levantamento",
            "score_regras",
            "pd_logistica",
            "score_logistica",
            "score_final_300_850",
            "faixa_risco",
            "flag_default",
        ]
        score_table = feat_df[output_cols].copy()

        con.execute("CREATE SCHEMA IF NOT EXISTS marts;")
        con.register("score_df_view", score_table)
        con.execute("CREATE OR REPLACE TABLE marts.score_credito AS SELECT * FROM score_df_view;")

        print("=== Métricas do Modelo (Regressão Logística - Conjunto de Teste) ===")
        print(f"AUC-ROC : {metrics['auc']:.4f}")
        print(f"KS      : {metrics['ks']:.4f}")
        print("Matriz de Confusão (linhas = real, colunas = previsto [>=0.50]):")
        print(metrics["confusion_matrix"])

        print("\n=== Taxa de Default Real por Faixa de Risco (Score Final 300-850) ===")
        order = ["Baixo", "Médio", "Alto", "Muito Alto"]
        summary = (
            score_table.groupby("faixa_risco", observed=False)
            .agg(
                contratos=("emprestimo_id", "count"),
                score_medio=("score_final_300_850", "mean"),
                pd_media=("pd_logistica", "mean"),
                taxa_default_real=("flag_default", "mean"),
            )
            .reindex(order)
        )
        summary["score_medio"] = summary["score_medio"].round(1)
        summary["pd_media"] = (summary["pd_media"] * 100).round(2)
        summary["taxa_default_real"] = (summary["taxa_default_real"] * 100).round(2)
        summary.rename(
            columns={
                "pd_media": "pd_media_%",
                "taxa_default_real": "default_real_%",
            },
            inplace=True,
        )
        print(summary.to_string())
        print(f"\n✔ Tabela 'marts.score_credito' gravada em '{args.db_path}' ({len(score_table)} linhas).")
    finally:
        con.close()


if __name__ == "__main__":
    main()