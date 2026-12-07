# Dicionário de Dados — `credit-risk-banking-analytics`

Este documento descreve os objetos analíticos expostos no *schema* `marts` do *data warehouse* (`data/warehouse.duckdb`), originados a partir das tabelas *staging* construídas no `dbt` e enriquecidos pela camada de *credit scoring* em Python.

---

## Tabelas Fato e Scoring

### `marts.fato_credito`
Granularidade: **um registo por contrato de crédito** (30.000 linhas).

| Coluna | Tipo | Descrição |
| :--- | :--- | :--- |
| `emprestimo_id` | VARCHAR / INT | Identificador único do contrato de crédito. |
| `cliente_id` | VARCHAR | Identificador pseudonimizado (*hash*) do cliente. |
| `conta_id` | VARCHAR | Identificador da conta bancária associada ao contrato. |
| `data_concessao` / `safra_concessao` | DATE / VARCHAR | Data de concessão e safra (*vintage*) do contrato para análise de coorte. |
| `montante_emprestimo` | DOUBLE | Valor principal concedido, em Kwanzas (AOA). |
| `prazo_meses` | INTEGER | Prazo contratual em meses. |
| `taxa_juro_anual` | DOUBLE | Taxa de juro anual aplicada ao contrato. |
| `dti_taxa_endividamento` | DOUBLE | Rácio entre prestações mensais e renda mensal do cliente (`0` a `1`+). |
| `dias_atraso_atual` | INTEGER | Dias de atraso registados no estado atual do contrato. |
| `exposicao_aoa` | DOUBLE | Exposição financeira estimada / saldo devedor atual, em AOA. |
| `flag_default` | BOOLEAN / INT | Indicador de incumprimento severo (`1` para atraso >= 90 dias, `0` caso contrário). |

### `marts.fato_transacoes`
Granularidade: **uma linha por transação bancária** (3.015.138 linhas).

| Coluna | Tipo | Descrição |
| :--- | :--- | :--- |
| `transacao_id` | VARCHAR / INT | Identificador único da transação. |
| `conta_id` | VARCHAR | Identificador da conta de origem/destino. |
| `canal_id` / `canal_nome` | VARCHAR | Canal bancário (ex.: `Multicaixa Express`, `TPA (POS)`, `USSD`, `Transferência`, `Balcão`). |
| `data_transacao` | DATE / TIMESTAMP | Data e instante da movimentação. |
| `tipo_transacao` / `direcao` | VARCHAR | Natureza da operação (débito, crédito, levantamento, transferência, pagamento). |
| `valor_aoa` | DOUBLE | Valor absoluto da transação em Kwanzas (AOA). |
| `valor_assinado_aoa` | DOUBLE | Valor com sinal conforme direção da operação (débito negativo / crédito positivo), em AOA. |
| `periodo_dia` | VARCHAR | Período do dia em que ocorreu a operação (ex.: madrugada, manhã, tarde, noite). |

### `marts.score_credito`
Granularidade: **um registo por contrato de crédito** (30.000 linhas), gerado por `src/credit_scoring.py`.

| Coluna | Tipo | Descrição |
| :--- | :--- | :--- |
| `emprestimo_id` | VARCHAR / INT | Chave de ligação a `marts.fato_credito`. |
| `cliente_id` | VARCHAR | Identificador pseudonimizado (*hash*) do cliente. |
| `dti` | DOUBLE | Taxa de endividamento utilizada no cálculo do score. |
| `dias_atraso_atual` | DOUBLE | Dias de atraso atuais do contrato. |
| `racio_levantamento` | DOUBLE | Proporção do volume transacionado associada a levantamentos / canais de numerário (`0` a `1`). |
| `score_regras` | INTEGER | Pontuação baseada em regras de negócio na escala `300` a `850`. |
| `pd_logistica` | DOUBLE | Probabilidade estimada de *default* (`0` a `1`) obtida via Regressão Logística. |
| `score_logistica` | INTEGER | Conversão da probabilidade logística para a escala `300` a `850` (maior score = menor risco). |
| `score_final_300_850` | INTEGER | Score consolidado (`300` a `850`) combinando regras e modelo estatístico. |
| `faixa_risco` | VARCHAR | Segmentação qualitativa: `Baixo`, `Médio`, `Alto` ou `Muito Alto`. |
| `flag_default` | INTEGER | Indicador real de *default* (`0` ou `1`) para validação e análise de carteira. |

---

## Dimensões e Tabelas Agregadas

* **`marts.dim_cliente`** (50.000 linhas): perfil demográfico/cadastral mascarado, renda mensal em AOA, faixa de renda e antiguidade de relacionamento em meses.
* **`marts.dim_conta`** (81.164 linhas): contas associadas aos clientes, tipo de conta e IBAN mascarado.
* **`marts.dim_canal`**: catálogo de canais bancários em contexto angolano (`Multicaixa Express`, `TPA (POS)`, `USSD`, `Transferência`, `Balcão`).
* **`marts.dim_data`** (1.096 linhas): calendário com ano, mês, trimestre, flags de fim de mês/período salarial e Black Friday.
* **`marts.dim_faixa_renda`**: faixas de rendimento mensal em AOA (ex.: até `150.000 AOA` até acima de `1.500.000 AOA`).
* **`marts.agg_volume_canal_dia`** (6.390 linhas): série diária por canal com contagem/volume, média móvel de 30 dias, desvio padrão móvel, *z-score* e flag de pico (`z > 3`).
