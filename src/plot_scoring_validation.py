"""
Gera gráficos de validação do modelo de Credit Scoring (Curva ROC, Estatística KS
e Matriz de Confusão) a partir dos marts no DuckDB e guarda em docs/screenshots/.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import ConfusionMatrixDisplay, confusion_matrix, roc_auc_score, roc_curve
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera gráficos ROC, KS e Matriz de Confusão do modelo de Credit Scoring."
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
        default=Path("docs/screenshots"),
        help="Pasta de destino para as imagens PNG (padrão: docs/screenshots).",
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
    col_set = set(cols)
    for cand in candidates:
        if cand in col_set:
            return f"{alias}.{cand}"
    return default_sql


def load_scoring_dataset(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Carrega variáveis de crédito, cliente e perfil transacional para validação."""
    tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'marts'"
        ).fetchall()
    }
    fc_cols = get_table_columns(con, "marts", "fato_credito")
    dc_cols = get_table_columns(con, "marts", "dim_cliente")
    ft_cols = get_table_columns(con, "marts", "fato_transacoes")
    dco_cols = get_table_columns(con, "marts", "dim_conta") if "dim_conta" in tables else []

    e_emp_id = col_expr("fc", fc_cols, ["emprestimo_id", "credito_id", "contrato_id"], "ROW_NUMBER() OVER ()")
    e_cli_id = col_expr("fc", fc_cols, ["cliente_id"], "NULL")
    e_dti = col_expr("fc", fc_cols, ["dti_taxa_endividamento", "dti", "taxa_endividamento"], "0.0")
    e_atraso = col_expr("fc", fc_cols, ["dias_atraso_atual", "dias_atraso", "dias_atraso_max"], "0.0")
    e_exp = col_expr("fc", fc_cols, ["exposicao_aoa", "saldo_devedor_aoa", "exposicao"], "0.0")
    e_default = col_expr("fc", fc_cols, ["flag_default", "is_default", "default_flag"], "0")

    e_renda = col_expr("dc", dc_cols, ["renda_mensal_aoa", "renda_mensal", "renda_aoa"], "150000.0")
    e_antig = col_expr("dc", dc_cols, ["antiguidade_meses", "meses_relacionamento"], "12.0")

    e_valor_tx = col_expr("t", ft_cols, ["valor_aoa", "valor_assinado_aoa", "valor"], "0.0")
    e_tipo_tx = col_expr("t", ft_cols, ["tipo_transacao", "tipo", "direcao"], "''")
    e_canal_tx = col_expr("t", ft_cols, ["canal_nome", "canal", "canal_id"], "''")

    has_dim_conta = "dim_conta" in tables and "cliente_id" in set(dco_cols) and "conta_id" in set(dco_cols)
    has_conta_ft = "conta_id" in set(ft_cols)

    if has_dim_conta and has_conta_ft:
        tx_cte = f"""
        tx_cliente AS (
            SELECT
                dco.cliente_id AS cliente_id,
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
            JOIN marts.dim_conta dco ON t.conta_id = dco.conta_id
            GROUP BY dco.cliente_id
        ),
        """
        tx_join = "LEFT JOIN tx_cliente tx ON fc.cliente_id = tx.cliente_id"
        tx_cols = """
            COALESCE(CAST(tx.volume_transacionado_aoa AS DOUBLE), 0.0) AS volume_transacionado_aoa,
            COALESCE(CAST(tx.volume_levantamentos_aoa AS DOUBLE), 0.0) AS volume_levantamentos_aoa,
        """
    else:
        tx_cte = ""
        tx_join = ""
        tx_cols = """
            0.0 AS volume_transacionado_aoa,
            0.0 AS volume_levantamentos_aoa,
        """

    query = f"""
    WITH {tx_cte}
    base AS (
        SELECT
            {e_emp_id} AS emprestimo_id,
            {e_cli_id} AS cliente_id,
            COALESCE(CAST({e_dti} AS DOUBLE), 0.0) AS dti,
            COALESCE(CAST({e_atraso} AS DOUBLE), 0.0) AS dias_atraso_atual,
            COALESCE(CAST({e_exp} AS DOUBLE), 0.0) AS exposicao_aoa,
            COALESCE(CAST({e_renda} AS DOUBLE), 150000.0) AS renda_mensal_aoa,
            COALESCE(CAST({e_antig} AS DOUBLE), 12.0) AS antiguidade_meses,
            {tx_cols}
            CAST({e_default} AS INTEGER) AS flag_default
        FROM marts.fato_credito fc
        LEFT JOIN marts.dim_cliente dc ON fc.cliente_id = dc.cliente_id
        {tx_join}
    )
    SELECT * FROM base
    """
    df = con.execute(query).df()
    df["racio_levantamento"] = np.where(
        df["volume_transacionado_aoa"] > 0,
        np.clip(df["volume_levantamentos_aoa"] / df["volume_transacionado_aoa"], 0.0, 1.0),
        0.0,
    )
    df["utilizacao_renda"] = np.where(
        df["renda_mensal_aoa"] > 0,
        np.clip(df["exposicao_aoa"] / (df["renda_mensal_aoa"] * 12.0), 0.0, 5.0),
        2.0,
    )
    df["log_renda_aoa"] = np.log1p(np.maximum(df["renda_mensal_aoa"], 0.0))
    df["log_exposicao_aoa"] = np.log1p(np.maximum(df["exposicao_aoa"], 0.0))
    return df


def plot_roc_curve(y_test: np.ndarray, pd_test: np.ndarray, auc_val: float, out_path: Path) -> None:
    fpr, tpr, _ = roc_curve(y_test, pd_test)
    fig, ax = plt.subplots(figsize=(7, 5.5), dpi=180)
    ax.plot(fpr, tpr, color="#1B365D", linewidth=2.4, label=f"Regressão Logística (AUC = {auc_val:.4f})")
    ax.plot([0, 1], [0, 1], color="#8A99AD", linestyle="--", linewidth=1.2, label="Classificador Aleatório (AUC = 0.5000)")
    ax.fill_between(fpr, tpr, fpr, color="#1B365D", alpha=0.08)
    ax.set_title("Curva ROC — Capacidade de Discriminação de Default", fontsize=12, fontweight="bold", pad=12)
    ax.set_xlabel("Taxa de Falsos Positivos (1 - Especificidade)")
    ax.set_ylabel("Taxa de Verdadeiros Positivos (Sensibilidade)")
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.02)
    ax.grid(alpha=0.25)
    ax.legend(loc="lower right", frameon=True)
    plt.tight_layout()
    plt.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_ks_curve(y_test: np.ndarray, pd_test: np.ndarray, out_path: Path) -> float:
    df_eval = pd.DataFrame({"y": y_test, "pd": pd_test}).sort_values("pd", ascending=False).reset_index(drop=True)
    n_bad = max(int((df_eval["y"] == 1).sum()), 1)
    n_good = max(int((df_eval["y"] == 0).sum()), 1)

    cum_bad = (df_eval["y"] == 1).cumsum() / n_bad
    cum_good = (df_eval["y"] == 0).cumsum() / n_good
    pop_pct = np.linspace(1.0 / len(df_eval), 1.0, len(df_eval))

    diffs = np.abs(cum_bad.values - cum_good.values)
    idx_max = int(np.argmax(diffs))
    ks_val = float(diffs[idx_max])
    x_max = float(pop_pct[idx_max])

    fig, ax = plt.subplots(figsize=(7.5, 5.5), dpi=180)
    ax.plot(pop_pct, cum_bad.values, color="#C0392B", linewidth=2.2, label="Inadimplentes Acumulados (Default = 1)")
    ax.plot(pop_pct, cum_good.values, color="#1B365D", linewidth=2.2, label="Adimplentes Acumulados (Default = 0)")
    ax.vlines(
        x_max,
        min(cum_bad.iloc[idx_max], cum_good.iloc[idx_max]),
        max(cum_bad.iloc[idx_max], cum_good.iloc[idx_max]),
        color="#2E86C1",
        linestyle="--",
        linewidth=1.8,
        label=f"KS Máximo = {ks_val:.4f} (no percentil {x_max*100:.1f}%)",
    )
    ax.set_title("Estatística Kolmogorov-Smirnov (KS) — Separação de Classes", fontsize=12, fontweight="bold", pad=12)
    ax.set_xlabel("Proporção da Carteira Ordenada por Risco (Maior PD -> Menor PD)")
    ax.set_ylabel("Distribuição Acumulada")
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.02)
    ax.grid(alpha=0.25)
    ax.legend(loc="lower right", frameon=True)
    plt.tight_layout()
    plt.savefig(out_path, dpi=180)
    plt.close(fig)
    return ks_val


def plot_confusion_matrix(y_test: np.ndarray, pd_test: np.ndarray, out_path: Path, threshold: float = 0.50) -> None:
    pred_test = (pd_test >= threshold).astype(int)
    cm = confusion_matrix(y_test, pred_test)

    fig, ax = plt.subplots(figsize=(6.2, 5.2), dpi=180)
    disp = ConfusionMatrixDisplay(confusion_matrix=cm, display_labels=["Adimplente (0)", "Default (1)"])
    disp.plot(ax=ax, cmap="Blues", colorbar=True, values_format=",d")
    ax.set_title(f"Matriz de Confusão (Limiar PD >= {threshold:.2f})", fontsize=12, fontweight="bold", pad=12)
    ax.set_xlabel("Classe Prevista pelo Modelo")
    ax.set_ylabel("Classe Real (Observada)")
    plt.tight_layout()
    plt.savefig(out_path, dpi=180)
    plt.close(fig)


def main() -> None:
    args = parse_args()
    if not args.db_path.exists():
        raise FileNotFoundError(f"Base de dados não encontrada em '{args.db_path}'.")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(args.db_path), read_only=True)
    try:
        df = load_scoring_dataset(con)
    finally:
        con.close()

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
        X, y, test_size=0.25, random_state=args.seed, stratify=y
    )

    pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(max_iter=1000, random_state=args.seed)),
        ]
    )
    pipe.fit(X_train, y_train)
    pd_test = pipe.predict_proba(X_test)[:, 1]
    auc_val = float(roc_auc_score(y_test, pd_test))

    roc_file = args.output_dir / "scoring_roc_curve.png"
    ks_file = args.output_dir / "scoring_ks_curve.png"
    cm_file = args.output_dir / "scoring_confusion_matrix.png"

    plot_roc_curve(y_test, pd_test, auc_val, roc_file)
    ks_val = plot_ks_curve(y_test, pd_test, ks_file)
    plot_confusion_matrix(y_test, pd_test, cm_file, threshold=0.50)

    print(f"AUC-ROC : {auc_val:.4f} -> {roc_file}")
    print(f"KS      : {ks_val:.4f} -> {ks_file}")
    print(f"Matriz  : {cm_file}")


if __name__ == "__main__":
    main()