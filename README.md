# Análise de Risco de Crédito e Perfil Transacional (Contexto Bancário Angolano)

Pipeline analítico *end-to-end* para mitigação de inadimplência (*default*), segmentação por *Credit Scoring* e monitorização de anomalias transacionais sobre **3 milhões de transações** em Kwanzas (AOA).

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-OLAP-FFF000?style=flat-square&logo=duckdb&logoColor=black)
![dbt](https://img.shields.io/badge/dbt-Star_Schema-FF694B?style=flat-square&logo=dbt&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-Scoring-F7931E?style=flat-square&logo=scikitlearn&logoColor=white)
![Power BI](https://img.shields.io/badge/Power_BI-Dashboard-F2C811?style=flat-square&logo=powerbi&logoColor=black)

---

## Visão Geral do Dashboard

> **Nota:** Após exportar as capturas de ecrã do Power BI em alta resolução, guarda-as em `docs/screenshots/` com os nomes abaixo.

![Visão Executiva — Risco de Crédito](docs/screenshots/01_visao_executiva.png)

| Matriz de Risco de Crédito | Perfil Transacional e Anomalias por Canal |
| :---: | :---: |
| ![Risco de Crédito](docs/screenshots/02_risco_credito.png) | ![Perfil Transacional](docs/screenshots/03_perfil_transacional.png) |

---

## Problema de Negócio

Instituições financeiras enfrentam perdas relevantes quando a concessão de crédito e a gestão de cobrança avaliam contratos de forma isolada, sem cruzar a **taxa de endividamento (DTI)**, as **faixas de rendimento** e o **comportamento transacional** dos clientes (como intensidade de levantamentos em numerário e canais utilizados).

Este projeto resolve essa lacuna através de um *data warehouse* dimensional, modelos de *credit scoring* e painéis executivos adaptados à realidade bancária de Angola (**Multicaixa Express**, **TPA/POS**, **USSD**, **Transferência Interbancária** e **Balcão**, com valores em **AOA**).

---

## Principais Insights da Carteira

* **Endividamento como motor de incumprimento:** Clientes com **DTI acima de 50%** registam **20,3%** de inadimplência ($\ge 90$ dias de atraso), mais do dobro dos clientes com **DTI abaixo de 30%** (**8,9%**).
* **Exposição e taxa global de default:** Carteira de **30.000 contratos** com exposição estimada de **62,5 mil milhões de AOA** e inadimplência observada de **12,1%**.
* **Gradiente acentuado por faixa de rendimento:** A taxa de *default* cai de **21,6%** nos clientes com renda mensal até **150.000 AOA** para **1,8%** na faixa acima de **1.500.000 AOA**.
* **Risco por linha de crédito:** O **Microcrédito** concentra **17,1%** de incumprimento, face a **5,7%** no **Crédito Habitação**.
* **Deteção de picos transacionais ($z > 3$):** O monitor estatístico com média móvel de 30 dias atingiu **100% de recall** nos picos operacionais injetados (incluindo um pico de **4.550 transações/dia no canal USSD**, $z = 99,9$) e nos eventos sazonais de Black Friday.

---

## Arquitetura da Solução

```mermaid
flowchart LR
    A[Gerador Sintético Python<br/>50k Clientes · 3M+ Transações AOA] --> B[(data/raw/*.csv)]
    B --> C[load_to_duckdb.py<br/>Camada Raw]
    C --> D[dbt Core + dbt-duckdb<br/>Staging → Star Schema + 84 Testes]
    D --> E[(warehouse.duckdb<br/>Schema marts)]
    E --> F[credit_scoring.py<br/>Scorecard 300-850 + Regressão Logística]
    F --> E
    E --> G[export_for_powerbi.py<br/>Parquet & CSV]
    G --> H[Power BI Dashboard<br/>3 Páginas Analíticas]

