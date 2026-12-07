# Regras de Negócio e Governação — `credit-risk-banking-analytics`

Este documento consolida as definições financeiras, estatísticas e de privacidade aplicadas ao longo do pipeline de risco de crédito e perfil transacional.

---

## 1. Definições de Risco de Crédito e Carteira

* **Inadimplência (*Default*):** Contrato com atraso igual ou superior a **90 dias** (`dias_atraso_atual >= 90`), marcado com `flag_default = 1`.
* **NPL (*Non-Performing Loans*):** Volume de exposição (`exposicao_aoa`) em contratos vencidos com atraso igual ou superior a 90 dias, expresso em AOA e em percentagem da exposição total da carteira.
* **Taxa de Endividamento (*Debt-to-Income* — DTI):** Razão entre as obrigações/prestações mensais de crédito e a renda mensal do cliente em AOA.
  * **Baixo DTI:** `< 30%`
  * **DTI Moderado:** `30%` a `50%`
  * **DTI Elevado:** `> 50%`
* **Safra (*Vintage*):** Agrupamento dos contratos por período de concessão para avaliar a maturação do risco ao longo do tempo. Contratos mais recentes tendem a apresentar menor *default* observado face à PD latente por terem menor tempo de exposição a eventos de atraso.

---

## 2. Metodologia de Credit Scoring (300–850)

O projeto utiliza uma abordagem dupla para equilibrar **interpretabilidade de negócio** e **poder discriminatório estatístico**:

1. **Scorecard Baseado em Regras (300–850):** Penaliza ou bonifica a pontuação inicial (`720` pontos) com base em faixas de DTI, dias de atraso atuais, renda mensal em AOA, antiguidade de relacionamento e proporção de levantamentos em dinheiro (`racio_levantamento`), truncando o resultado no intervalo `[300, 850]`.
2. **Modelo Estatístico de PD (Regressão Logística):** Pipeline com imputação de medianas, padronização (`StandardScaler`) e regressão logística estratificada (`train_test_split`), avaliado por **AUC-ROC**, **estatística KS (Kolmogorov-Smirnov)** e **matriz de confusão**.
3. **Faixas de Risco (`faixa_risco`):**
   * **Baixo:** `score_final_300_850 >= 700`
   * **Médio:** `600 <= score_final_300_850 < 700`
   * **Alto:** `500 <= score_final_300_850 < 600`
   * **Muito Alto:** `score_final_300_850 < 500`

> **Governança de Modelagem:** A inclusão de `dias_atraso_atual` favorece a separação em carteiras ativas monitorizadas, mas deve ser removida em modelos estritos de *originação* (pré-aprovação) para evitar *target leakage*.

---

## 3. Monitorização de Picos Transacionais por Canal

* Na tabela `marts.agg_volume_canal_dia`, calcula-se a média móvel e o desvio padrão numa janela histórica de **30 dias** por canal.
* Um dia-canal é sinalizado como pico/anomalia quando o *z-score* ultrapassa o limiar **`z > 3`**, exigindo histórico prévio suficiente (30 dias) para evitar falsos alarmes no início da série.
* Eventos sazonais esperados (como fim de mês/período salarial e Black Friday) são distinguidos no calendário (`marts.dim_data`) para separar sazonalidade previsível de picos operacionais ou anómalos.

---

## 4. Privacidade, Mascaramento e Conformidade (LGPD / GDPR)

* **Origem sintética:** Todo o conjunto de dados é gerado sinteticamente com semente reprodutível (`--seed`), sem uso de dados reais de clientes ou instituições.
* **Pseudonimização:** `cliente_id` é gerado por *hash* determinístico; nomes reais ou contactos pessoais não são armazenados.
* **Mascaramento:** Identificadores sensíveis como números de BI e IBAN são mascarados (ex.: `****1234`), preservando apenas o mínimo necessário para rastreabilidade analítica.
