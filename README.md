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

* **Endividamento como motor de incumprimento:** Clientes com **DTI acima de 50%** registam **20,3%** de inadimplência (>= 90 dias de atraso), mais do dobro dos clientes com **DTI abaixo de 30%** (**8,9%**).
* **Exposição e taxa global de default:** Carteira de **30.000 contratos** com exposição estimada de **62,5 mil milhões de AOA** e inadimplência observada de **12,1%**.
* **Gradiente acentuado por faixa de rendimento:** A taxa de *default* cai de **21,6%** nos clientes com renda mensal até **150.000 AOA** para **1,8%** na faixa acima de **1.500.000 AOA**.
* **Risco por linha de crédito:** O **Microcrédito** concentra **17,1%** de incumprimento, face a **5,7%** no **Crédito Habitação**.
* **Deteção de picos transacionais (z > 3):** O monitor estatístico com média móvel de 30 dias atingiu **100% de recall** nos picos operacionais injetados (incluindo um pico de **4.550 transações/dia no canal USSD**, z = 99,9) e nos eventos sazonais de Black Friday.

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
```

### Stack Tecnológica e Justificação

| Camada | Ferramenta | Justificação Técnica |
| :--- | :--- | :--- |
| **Geração & Scoring** | Python (`numpy`, `pandas`, `scikit-learn`) | Simulação estatística com correlações latentes de risco e modelação de PD/Scorecard reproduzível. |
| **Armazenamento OLAP** | DuckDB | Motor colunar *in-process* de alta performance para agregações analíticas sobre 3M+ registos sem sobrecarga de infraestrutura. |
| **Modelação & Qualidade** | dbt (`dbt-duckdb`) | Transformação modular em camadas (`staging` -> `marts`), documentação automática e **84 testes de integridade**. |
| **Visualização Executiva** | Power BI | Modelagem em estrela nativa, medidas DAX de risco/exposição e narrativa visual orientada a decisão. |

---

## Modelo Dimensional (Star Schema)

O projeto transforma os dados brutos num modelo estrela validado com testes `unique`, `not_null`, `relationships`, `accepted_values` e regras customizadas de negócio:

* **Tabelas Fato:**
  * `marts.fato_credito` (30.000 linhas): contratos de empréstimo, montante em AOA, DTI, dias de atraso, exposição, safra (*vintage*) e `flag_default`.
  * `marts.fato_transacoes` (3.015.138 linhas): histórico transacional com canal, direção (débito/crédito), período do dia e valor assinado em AOA.
  * `marts.score_credito` (30.000 linhas): `score_regras` (300–850), `pd_logistica`, `score_final_300_850` e `faixa_risco` (`Baixo`, `Médio`, `Alto`, `Muito Alto`).
* **Dimensões e Agregados:**
  * `marts.dim_cliente`, `marts.dim_conta`, `marts.dim_canal`, `marts.dim_data`, `marts.dim_faixa_renda` e `marts.agg_volume_canal_dia` (média móvel de 30 dias e *z-score* por canal).

![Lineage Graph dbt](docs/screenshots/04_dbt_lineage.png)

---

## Conformidade e Privacidade de Dados (LGPD / GDPR)

Para cumprir os requisitos não funcionais de proteção de dados sensíveis desde a ingestão:

1. **Dados 100% sintéticos:** Nenhum dado bancário real ou pessoal identificável foi utilizado.
2. **Pseudonimização por hash:** Os identificadores de cliente (`cliente_id`) são gerados como *hashes* determinísticos.
3. **Mascaramento de documentos:** Números de Bilhete de Identidade (BI) e IBAN são armazenados exclusivamente em formato mascarado (ex.: `****1234`).

---

## Estrutura do Repositório

    credit-risk-banking-analytics/
    ├── README.md
    ├── requirements.txt
    ├── docs/
    │   ├── data_dictionary.md
    │   ├── business_rules.md
    │   └── screenshots/
    ├── src/
    │   ├── generate_data.py
    │   ├── load_to_duckdb.py
    │   ├── credit_scoring.py
    │   └── export_for_powerbi.py
    ├── dbt_project/
    │   ├── models/
    │   │   ├── staging/
    │   │   └── marts/
    │   └── dbt_project.yml
    ├── powerbi/
    └── notebooks/

---

## Como Executar Localmente

    # 1. Clonar o repositório e ativar o ambiente virtual
    git clone [https://github.com/kloutruben/credit-risk-banking-analytics.git](https://github.com/kloutruben/credit-risk-banking-analytics.git)
    cd credit-risk-banking-analytics
    python3 -m venv .venv && source .venv/bin/activate
    python -m pip install -r requirements.txt

    # 2. Gerar os dados sintéticos (50k clientes e 3M+ transações) e carregar no DuckDB
    python src/generate_data.py
    python src/load_to_duckdb.py

    # 3. Construir o modelo estrela e executar os 84 testes de qualidade no dbt
    cd dbt_project && dbt build --profiles-dir . && cd ..

    # 4. Calcular o Credit Scoring (300-850) e gravar marts.score_credito
    python src/credit_scoring.py

    # 5. Exportar os marts para Parquet e CSV para consumo no Power BI
    python src/export_for_powerbi.py

---

## Decisões Técnicas, Limitações e Próximos Passos

* **Nota metodológica sobre o Scoring:** O modelo logístico atual utiliza variáveis de carteira (incluindo `dias_atraso_atual`) para classificação comportamental de risco ativo. Para decisões puras de *originação* (pré-concessão), deve-se restringir o treino apenas a variáveis cadastrais e transacionais anteriores ao contrato para evitar *target leakage*.
* **Simplificações do gerador:** Cada cliente possui no máximo um contrato ativo, e contratos recentes apresentam menor taxa observada de incumprimento por efeito de maturação de safra (*vintage*).
* **Implementações Futuras:**
  * Orquestração agendada do pipeline via **Apache Airflow**.
  * Disponibilização do motor de *Credit Scoring* em tempo real via **API REST** (FastAPI).
  * Deteção de fraude transacional em *streaming* com janelas deslizantes.

---

## Autor

**Ruben Kuyota** — Analista de Dados & Engenharia Analítica (SQL · Python · dbt · Power BI)
* GitHub: [https://github.com/kloutruben](https://github.com/kloutruben)
* LinkedIn: [https://www.linkedin.com/](https://www.linkedin.com/in/rubenkuyota/)

### Stack Tecnológica e Justificação

| Camada | Ferramenta | Justificação Técnica |
| :--- | :--- | :--- |
| **Geração & Scoring** | Python (`numpy`, `pandas`, `scikit-learn`) | Simulação estatística com correlações latentes de risco e modelação de PD/Scorecard reproduzível. |
| **Armazenamento OLAP** | DuckDB | Motor colunar *in-process* de alta performance para agregações analíticas sobre 3M+ registos sem sobrecarga de infraestrutura. |
| **Modelação & Qualidade** | dbt (`dbt-duckdb`) | Transformação modular em camadas (`staging` -> `marts`), documentação automática e **84 testes de integridade**. |
| **Visualização Executiva** | Power BI | Modelagem em estrela nativa, medidas DAX de risco/exposição e narrativa visual orientada a decisão. |

---

## Modelo Dimensional (Star Schema)

O projeto transforma os dados brutos num modelo estrela validado com testes `unique`, `not_null`, `relationships`, `accepted_values` e regras customizadas de negócio:

* **Tabelas Fato:**
  * `marts.fato_credito` (30.000 linhas): contratos de empréstimo, montante em AOA, DTI, dias de atraso, exposição, safra (*vintage*) e `flag_default`.
  * `marts.fato_transacoes` (3.015.138 linhas): histórico transacional com canal, direção (débito/crédito), período do dia e valor assinado em AOA.
  * `marts.score_credito` (30.000 linhas): `score_regras` (300–850), `pd_logistica`, `score_final_300_850` e `faixa_risco` (`Baixo`, `Médio`, `Alto`, `Muito Alto`).
* **Dimensões e Agregados:**
  * `marts.dim_cliente`, `marts.dim_conta`, `marts.dim_canal`, `marts.dim_data`, `marts.dim_faixa_renda` e `marts.agg_volume_canal_dia` (média móvel de 30 dias e *z-score* por canal).

![Lineage Graph dbt](docs/screenshots/04_dbt_lineage.png)

---

## Conformidade e Privacidade de Dados (LGPD / GDPR)

Para cumprir os requisitos não funcionais de proteção de dados sensíveis desde a ingestão:

1. **Dados 100% sintéticos:** Nenhum dado bancário real ou pessoal identificável foi utilizado.
2. **Pseudonimização por hash:** Os identificadores de cliente (`cliente_id`) são gerados como *hashes* determinísticos.
3. **Mascaramento de documentos:** Números de Bilhete de Identidade (BI) e IBAN são armazenados exclusivamente em formato mascarado (ex.: `****1234`).

---

## Estrutura do Repositório

    credit-risk-banking-analytics/
    ├── README.md
    ├── requirements.txt
    ├── docs/
    │   ├── data_dictionary.md
    │   ├── business_rules.md
    │   └── screenshots/
    ├── src/
    │   ├── generate_data.py
    │   ├── load_to_duckdb.py
    │   ├── credit_scoring.py
    │   └── export_for_powerbi.py
    ├── dbt_project/
    │   ├── models/
    │   │   ├── staging/
    │   │   └── marts/
    │   └── dbt_project.yml
    ├── powerbi/
    └── notebooks/

---

## Como Executar Localmente

    # 1. Clonar o repositório e ativar o ambiente virtual
    git clone [https://github.com/kloutruben/credit-risk-banking-analytics.git](https://github.com/kloutruben/credit-risk-banking-analytics.git)
    cd credit-risk-banking-analytics
    python3 -m venv .venv && source .venv/bin/activate
    python -m pip install -r requirements.txt

    # 2. Gerar os dados sintéticos (50k clientes e 3M+ transações) e carregar no DuckDB
    python src/generate_data.py
    python src/load_to_duckdb.py

    # 3. Construir o modelo estrela e executar os 84 testes de qualidade no dbt
    cd dbt_project && dbt build --profiles-dir . && cd ..

    # 4. Calcular o Credit Scoring (300-850) e gravar marts.score_credito
    python src/credit_scoring.py

    # 5. Exportar os marts para Parquet e CSV para consumo no Power BI
    python src/export_for_powerbi.py

---

## Decisões Técnicas, Limitações e Próximos Passos

* **Nota metodológica sobre o Scoring:** O modelo logístico atual utiliza variáveis de carteira (incluindo `dias_atraso_atual`) para classificação comportamental de risco ativo. Para decisões puras de *originação* (pré-concessão), deve-se restringir o treino apenas a variáveis cadastrais e transacionais anteriores ao contrato para evitar *target leakage*.
* **Simplificações do gerador:** Cada cliente possui no máximo um contrato ativo, e contratos recentes apresentam menor taxa observada de incumprimento por efeito de maturação de safra (*vintage*).
* **Implementações Futuras:**
  * Orquestração agendada do pipeline via **Apache Airflow**.
  * Disponibilização do motor de *Credit Scoring* em tempo real via **API REST** (FastAPI).
  * Deteção de fraude transacional em *streaming* com janelas deslizantes.

---

## Autor

**Ruben Kuyota** — Analista de Dados & Engenharia Analítica (SQL · Python · dbt · Power BI)
* GitHub: [https://github.com/kloutruben](https://github.com/kloutruben)
* LinkedIn: [https://www.linkedin.com/](https://www.linkedin.com/in/rubenkuyota/)
