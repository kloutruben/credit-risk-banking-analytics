#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generate_data.py
================
Gerador de dados bancários SINTÉTICOS com contexto angolano, para o projecto
"Análise de Risco de Crédito e Perfil Transacional".

Gera 5 tabelas de origem (como se viessem do core bancário) + 1 ficheiro de
validação com as anomalias injectadas:

    clientes.csv               dados cadastrais (pseudonimizados e mascarados)
    contas.csv                 contas dos clientes
    emprestimos.csv            carteira de crédito (1 linha por contrato)
    pagamentos_emprestimo.csv  prestações, com datas e dias de atraso
    transacoes.csv             movimentos por canal (Multicaixa Express, TPA, ...)
    validacao_anomalias.csv    gabarito das anomalias (só para validar o detector)

Princípios de realismo
----------------------
* Cada cliente tem um factor de risco latente (não exportado). Esse factor,
  juntamente com DTI, atrasos prévios, renda, idade, produto e comportamento
  transaccional (proporção de levantamentos), determina a probabilidade de
  incumprimento (PD). O incumprimento observado resulta dessa PD.
* O comportamento transaccional reflecte o perfil do cliente: quem levanta
  mais dinheiro vivo tende a ser mais arriscado. O analista tem de o descobrir.
* Sazonalidade: picos no fim do mês (salários), quinzena, Black Friday e Dezembro.
* Anomalias propositadas: valores atípicos nocturnos e picos de volume por canal.
* Privacidade: cliente_id é um hash (pseudónimo), o BI e o IBAN saem mascarados.
  Não existem nomes nem dados pessoais reais.

Execução
--------
    pip install numpy pandas
    python src/generate_data.py                       # tamanho completo (~3M transacções)
    python src/generate_data.py --transacoes 200000   # versão rápida para testes
    python src/generate_data.py --formato parquet     # requer: pip install pyarrow

Reprodutível: a mesma --seed gera exactamente os mesmos dados.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- #
# Configuração global
# --------------------------------------------------------------------------- #
DATA_INICIO = pd.Timestamp("2024-01-01")        # início da janela de dados
DATA_REFERENCIA = pd.Timestamp("2026-11-30")    # "hoje" para a carteira
ULTIMA_CONCESSAO = pd.Timestamp("2026-05-31")   # garante maturação mínima
RENDA_MEDIANA_AOA = 300_000                     # renda mensal mediana (AOA)

PROVINCIAS = ["Luanda", "Benguela", "Huíla", "Huambo", "Cabinda", "Cuanza Sul",
              "Malanje", "Bié", "Uíge", "Namibe", "Outras"]
PESO_PROVINCIAS = [0.42, 0.10, 0.08, 0.08, 0.05, 0.05, 0.05, 0.04, 0.04, 0.03, 0.06]

# situação profissional: (nome, factor de renda, sigma log-renda, peso)
SITUACOES = [
    ("Função Pública", 1.00, 0.50, 0.30),
    ("Setor Privado", 1.20, 0.60, 0.38),
    ("Empresário / Conta Própria", 1.40, 0.85, 0.17),
    ("Estudante", 0.35, 0.45, 0.07),
    ("Reformado", 0.60, 0.45, 0.08),
]

PRODUTOS = ["Crédito Pessoal", "Cartão de Crédito", "Crédito Automóvel",
            "Crédito Habitação", "Microcrédito"]
PESO_PRODUTO = [0.45, 0.25, 0.12, 0.06, 0.12]
PRAZOS = [[12, 24, 36, 48, 60], [12], [36, 48, 60, 72], [120, 180, 240, 300], [6, 9, 12]]
TAXA_BASE = np.array([26.0, 36.0, 22.0, 17.0, 38.0])   # % ao ano
PREMIO_PD = np.array([0.0, 0.5, 0.1, -0.5, 0.6])       # ajuste no logit por produto

TIPOS = ["Levantamento", "Compra", "Transferência Enviada",
         "Transferência Recebida", "Pagamento de Serviços", "Depósito"]
CANAIS = ["ATM Multicaixa", "TPA (POS)", "Multicaixa Express",
          "USSD", "Internet Banking", "Balcão"]
# Distribuição de canais por tipo de transacção: (índices de canal, probabilidades)
CANAL_POR_TIPO = {
    0: ([0, 5], [0.85, 0.15]),
    1: ([1, 2], [0.88, 0.12]),
    2: ([2, 4, 3, 5], [0.55, 0.20, 0.15, 0.10]),
    3: ([2, 4, 3, 5], [0.55, 0.20, 0.15, 0.10]),
    4: ([2, 0, 3], [0.60, 0.25, 0.15]),
    5: ([5, 0], [0.60, 0.40]),
}
# Para tipos que não sejam levantamento: partilha do restante (soma = 1)
PARTILHA_RESTO = np.array([0.34, 0.18, 0.17, 0.17, 0.14])   # Compra, TEnv, TRec, PagServ, Depósito
FACTOR_VALOR = np.array([0.06, 0.02, 0.08, 0.08, 0.02, 0.15])  # fracção da renda
SIGMA_VALOR = np.array([0.6, 0.9, 1.0, 1.0, 0.6, 0.9])


# --------------------------------------------------------------------------- #
# Utilitários
# --------------------------------------------------------------------------- #
def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def calibrar_intercepto(z: np.ndarray, alvo: float) -> float:
    """Encontra o intercepto b0 tal que a média de sigmoid(z + b0) == alvo."""
    lo, hi = -25.0, 15.0
    for _ in range(100):
        meio = (lo + hi) / 2
        if sigmoid(z + meio).mean() < alvo:
            lo = meio
        else:
            hi = meio
    return (lo + hi) / 2


def pseudonimizar(n: int, sal: str) -> np.ndarray:
    """cliente_id = hash SHA-256 truncado (pseudonimização)."""
    return np.array([hashlib.sha256(f"{sal}:{i}".encode()).hexdigest()[:16]
                     for i in range(n)])


def gravar(df: pd.DataFrame, nome: str, pasta: Path, formato: str) -> None:
    if formato == "csv":
        caminho = pasta / f"{nome}.csv"
        df.to_csv(caminho, index=False, date_format="%Y-%m-%d")
    else:
        caminho = pasta / f"{nome}.parquet"
        df.to_parquet(caminho, index=False)
    print(f"   ✔ {caminho.name:<28} {len(df):>10,} linhas")


# --------------------------------------------------------------------------- #
# 1. Clientes
# --------------------------------------------------------------------------- #
def gerar_clientes(rng: np.random.Generator, n: int, sal: str):
    cliente_id = pseudonimizar(n, sal)

    idade = np.clip(rng.normal(37, 11, n), 18, 75).round().astype(int)
    genero = rng.choice(["F", "M"], n, p=[0.48, 0.52])
    estado_civil = rng.choice(["Solteiro", "Casado", "União de facto", "Divorciado"],
                              n, p=[0.45, 0.30, 0.17, 0.08])
    provincia = rng.choice(PROVINCIAS, n, p=PESO_PROVINCIAS)

    nomes = [s[0] for s in SITUACOES]
    factores = np.array([s[1] for s in SITUACOES])
    sigmas = np.array([s[2] for s in SITUACOES])
    pesos = np.array([s[3] for s in SITUACOES])
    s_idx = rng.choice(len(SITUACOES), n, p=pesos)
    situacao = np.array(nomes)[s_idx]

    renda = rng.lognormal(np.log(RENDA_MEDIANA_AOA * factores[s_idx]), sigmas[s_idx])
    renda = np.clip(np.round(renda / 500) * 500, 40_000, 8_000_000)

    # factor de risco latente (negativamente correlacionado com a renda)
    log_renda = np.log(renda)
    z_renda = (log_renda - log_renda.mean()) / log_renda.std()
    u = -0.30 * z_renda + np.sqrt(1 - 0.30 ** 2) * rng.standard_normal(n)

    # proporção de levantamentos em dinheiro (comportamento transaccional)
    w = np.clip(sigmoid(-1.5 + 0.55 * u + rng.normal(0, 0.5, n)), 0.03, 0.80)

    # datas
    dias_vida = idade * 365.25 + rng.integers(0, 365, n)
    data_nascimento = (DATA_REFERENCIA - pd.to_timedelta(dias_vida, unit="D")).normalize()
    inicio_rel = (DATA_INICIO - pd.to_timedelta(rng.integers(30, 365 * 10, n), unit="D"))

    # BI mascarado: ocultam-se os 10 primeiros caracteres
    letras = rng.integers(0, 26, n)
    digitos = rng.integers(0, 1000, n)
    bi_mascarado = [f"**********{chr(65 + l)}{d:03d}" for l, d in zip(letras, digitos)]

    clientes = pd.DataFrame({
        "cliente_id": cliente_id,
        "documento_mascarado": bi_mascarado,
        "data_nascimento": data_nascimento,
        "genero": genero,
        "estado_civil": estado_civil,
        "provincia": provincia,
        "situacao_profissional": situacao,
        "renda_mensal_aoa": renda,
        "data_inicio_relacionamento": inicio_rel.normalize(),
    })
    ocultos = {"renda": renda, "u": u, "w": w, "idade": idade}
    return clientes, ocultos


# --------------------------------------------------------------------------- #
# 2. Contas
# --------------------------------------------------------------------------- #
def gerar_contas(rng: np.random.Generator, clientes: pd.DataFrame):
    n = len(clientes)
    n_contas = rng.choice([1, 2, 3], n, p=[0.50, 0.38, 0.12])
    cliente_idx = np.repeat(np.arange(n), n_contas)
    m = len(cliente_idx)
    acc_start = np.cumsum(n_contas) - n_contas
    pos = np.arange(m) - acc_start[cliente_idx]

    tipo = np.where(pos == 0, "Conta à Ordem",
                    np.where(rng.random(m) < 0.6, "Conta Poupança", "Conta Salário"))

    inicio_rel = clientes["data_inicio_relacionamento"].to_numpy()[cliente_idx]
    offset = np.where(pos == 0, 0, rng.integers(0, 600, m))
    abertura = pd.to_datetime(inicio_rel) + pd.to_timedelta(offset, unit="D")
    abertura = pd.DatetimeIndex(np.minimum(abertura.values,
                                           (DATA_INICIO - pd.Timedelta(days=1)).to_datetime64()))

    conta_id = np.char.add("C", np.char.zfill((np.arange(m) + 1).astype(str), 7))
    iban_fim = rng.integers(0, 10_000, m)
    iban_mascarado = [f"AO06 **** **** **** {x:04d}" for x in iban_fim]

    contas = pd.DataFrame({
        "conta_id": conta_id,
        "cliente_id": clientes["cliente_id"].to_numpy()[cliente_idx],
        "tipo_conta": tipo,
        "iban_mascarado": iban_mascarado,
        "moeda": "AOA",
        "data_abertura": abertura.normalize(),
    })
    return contas, n_contas, acc_start


# --------------------------------------------------------------------------- #
# 3. Empréstimos
# --------------------------------------------------------------------------- #
def gerar_emprestimos(rng, clientes, ocultos, contas, acc_start, n_emp, pd_alvo):
    n = len(clientes)
    n_emp = min(n_emp, n)
    renda_all, u_all, w_all, idade_all = (ocultos[k] for k in ("renda", "u", "w", "idade"))

    # Quem pede crédito: estudantes/reformados/jovens e rendas muito baixas pedem menos
    peso_sel = np.ones(n)
    sit = clientes["situacao_profissional"].to_numpy()
    peso_sel[sit == "Estudante"] *= 0.15
    peso_sel[sit == "Reformado"] *= 0.5
    peso_sel[idade_all < 22] *= 0.4
    peso_sel[renda_all < 80_000] *= 0.5
    sel = rng.choice(n, n_emp, replace=False, p=peso_sel / peso_sel.sum())

    renda, u, w, idade = renda_all[sel], u_all[sel], w_all[sel], idade_all[sel]

    # Produto (depende da renda)
    P = np.tile(np.array(PESO_PRODUTO, dtype=float), (n_emp, 1))
    baixa = renda < 150_000
    P[baixa, 2] *= 0.1
    P[baixa, 3] = 0.0
    alta = renda > 600_000
    P[alta, 3] *= 3.0
    P[alta, 2] *= 1.5
    P /= P.sum(axis=1, keepdims=True)
    prod = np.minimum((rng.random(n_emp)[:, None] > np.cumsum(P, axis=1)).sum(axis=1), 4)

    prazo = np.zeros(n_emp, dtype=int)
    for p, opcoes in enumerate(PRAZOS):
        mk = prod == p
        prazo[mk] = rng.choice(opcoes, mk.sum())

    # Taxa de endividamento alvo (DTI) e atrasos prévios (bureau interno)
    dti = np.clip(0.05 + 0.80 * rng.beta(2.2, 4.5, n_emp), 0.05, 0.72)
    atrasos_previos = np.minimum(rng.poisson(0.25 * np.exp(0.8 * u)), 6)

    # Probabilidade de incumprimento (oculta) — logit calibrado para pd_alvo
    z = (3.2 * (dti - 0.30)
         + 0.50 * atrasos_previos
         - 0.55 * (np.log(renda) - np.log(RENDA_MEDIANA_AOA))
         + 2.6 * (w - 0.22)
         + 0.30 * u
         + 0.30 * (idade < 25) - 0.20 * (idade >= 55)
         + PREMIO_PD[prod]
         + rng.normal(0, 0.35, n_emp))
    b0 = calibrar_intercepto(z, pd_alvo)
    pd_latente = sigmoid(z + b0)

    # Preço baseado no risco
    taxa = np.clip(TAXA_BASE[prod] + 8.0 * (pd_latente - pd_latente.mean())
                   + rng.normal(0, 1.2, n_emp), 12.0, 48.0)

    # Prestação = DTI * renda; montante via fórmula da anuidade
    r = taxa / 1200.0
    factor = r / (1 - (1 + r) ** (-prazo))
    prestacao = dti * renda
    montante = np.maximum(np.round(prestacao / factor / 10_000) * 10_000, 20_000)
    prestacao = np.round(montante * factor, 0)

    # Datas e conta de débito (conta principal do cliente)
    dias_max = (ULTIMA_CONCESSAO - DATA_INICIO).days
    data_conc = (DATA_INICIO + pd.to_timedelta(rng.integers(0, dias_max + 1, n_emp), unit="D"))
    conta_id = contas["conta_id"].to_numpy()[acc_start[sel]]

    emp = pd.DataFrame({
        "emprestimo_id": np.char.add("L", np.char.zfill((np.arange(n_emp) + 1).astype(str), 6)),
        "cliente_id": clientes["cliente_id"].to_numpy()[sel],
        "conta_id": conta_id,
        "produto": np.array(PRODUTOS)[prod],
        "montante_aoa": montante,
        "prazo_meses": prazo,
        "taxa_juro_anual_pct": taxa.round(2),
        "prestacao_mensal_aoa": prestacao,
        "data_concessao": data_conc.normalize(),
        "n_atrasos_previos_12m": atrasos_previos,
    })
    internos = {"pd": pd_latente, "renda": renda}
    return emp, internos


# --------------------------------------------------------------------------- #
# 4. Pagamentos de empréstimos
# --------------------------------------------------------------------------- #
def gerar_pagamentos(rng, emp: pd.DataFrame, internos):
    n = len(emp)
    pd_l = internos["pd"]
    prazo = emp["prazo_meses"].to_numpy()
    prest = emp["prestacao_mensal_aoa"].to_numpy()
    conc = emp["data_concessao"]

    dia_venc = np.minimum(conc.dt.day.to_numpy(), 28)
    meses = ((DATA_REFERENCIA.year - conc.dt.year.to_numpy()) * 12
             + (DATA_REFERENCIA.month - conc.dt.month.to_numpy()))
    meses = meses - (DATA_REFERENCIA.day < dia_venc).astype(int)
    n_inst = np.minimum(prazo, np.maximum(meses, 0))

    # Quem entra em incumprimento (latente) e a partir de que prestação
    entra_default = rng.random(n) < pd_l
    k_def = np.minimum(2 + rng.poisson(5, n), prazo)

    total = int(n_inst.sum())
    loan_idx = np.repeat(np.arange(n), n_inst)
    inicio = np.cumsum(n_inst) - n_inst
    num = np.arange(total) - np.repeat(inicio, n_inst) + 1

    m0 = conc.dt.year.to_numpy() * 12 + conc.dt.month.to_numpy() - 1
    due_m = m0[loan_idx] + num
    venc = pd.to_datetime(pd.DataFrame({
        "year": due_m // 12, "month": due_m % 12 + 1, "day": dia_venc[loan_idx]}))

    dflt = entra_default[loan_idx]
    pdl = pd_l[loan_idx]
    nao_paga_default = dflt & (num >= k_def[loan_idx])

    p_late = np.clip(0.04 + 0.6 * pdl, 0.0, 0.85)
    p_late = np.where(dflt, np.minimum(p_late * 2.5, 0.90), p_late)
    atrasou = rng.random(total) < p_late
    escala = np.where(dflt, 15.0, 8.0)
    atraso = np.where(atrasou, 1 + rng.exponential(escala), 0.0).astype(int)
    atraso = np.minimum(atraso, np.where(dflt, 75, 59))

    data_pag_prev = venc + pd.to_timedelta(atraso, unit="D")
    nao_paga = nao_paga_default | (data_pag_prev > DATA_REFERENCIA).to_numpy()
    dias_em_aberto = np.maximum((DATA_REFERENCIA - venc).dt.days.to_numpy(), 0)
    dias_atraso = np.where(nao_paga, dias_em_aberto, atraso)

    estado_prest = np.select(
        [~nao_paga & (atraso == 0), ~nao_paga, nao_paga & (dias_atraso > 0)],
        ["Paga", "Paga com atraso", "Em atraso"], default="Pendente")

    pag = pd.DataFrame({
        "pagamento_id": np.arange(1, total + 1),
        "emprestimo_id": pd.Categorical.from_codes(loan_idx, categories=emp["emprestimo_id"]),
        "numero_prestacao": num,
        "data_vencimento": venc,
        "data_pagamento": data_pag_prev.mask(nao_paga),
        "valor_prestacao_aoa": prest[loan_idx],
        "valor_pago_aoa": np.where(nao_paga, 0.0, prest[loan_idx]),
        "dias_atraso": dias_atraso,
        "estado_prestacao": estado_prest,
    })

    # Estado do contrato à data de referência
    max_atraso = np.zeros(n, dtype=int)
    np.maximum.at(max_atraso, loan_idx, np.where(nao_paga, dias_atraso, 0))
    n_nao_paga = np.bincount(loan_idx, weights=nao_paga.astype(float), minlength=n)
    estado = np.where(max_atraso >= 90, "Incumprimento",
                      np.where((meses >= prazo) & (n_nao_paga == 0), "Liquidado", "Ativo"))
    return pag, estado


# --------------------------------------------------------------------------- #
# 5. Transacções
# --------------------------------------------------------------------------- #
def gerar_transacoes(rng, clientes, ocultos, contas, n_contas, acc_start,
                     alvo: int, taxa_anomalia: float):
    n = len(clientes)
    renda, w = ocultos["renda"], ocultos["w"]

    # Volume por cliente (actividade ~ lognormal, ligeiramente ligada à renda)
    actividade = rng.lognormal(0, 0.8, n) * (renda / np.median(renda)) ** 0.25
    esperado = actividade / actividade.sum() * alvo
    n_tx = rng.poisson(esperado)
    cust = np.repeat(np.arange(n), n_tx)
    m = len(cust)

    # Conta usada (enviesada para a conta principal)
    k = np.floor(rng.random(m) ** 2 * n_contas[cust]).astype(int)
    conta_idx = acc_start[cust] + k

    # Tipo de transacção: P(levantamento) = w do cliente; resto pela partilha base
    u1, u2 = rng.random(m), rng.random(m)
    resto = np.searchsorted(np.cumsum(PARTILHA_RESTO), u2, side="right") + 1
    tipo = np.where(u1 < w[cust], 0, np.minimum(resto, 5))

    # Canal condicionado ao tipo
    canal = np.zeros(m, dtype=int)
    for t, (opcoes, probs) in CANAL_POR_TIPO.items():
        mk = tipo == t
        canal[mk] = rng.choice(opcoes, mk.sum(), p=probs)

    # Calendário com sazonalidade
    dias = pd.date_range(DATA_INICIO, DATA_REFERENCIA, freq="D")
    n_dias = len(dias)
    dom, dow, mes = dias.day.to_numpy(), dias.dayofweek.to_numpy(), dias.month.to_numpy()
    base = np.where(dow >= 5, 0.75, 1.0)
    base = base * np.where(dom >= 25, 1.7, 1.0) * np.where(dom <= 3, 1.3, 1.0)
    base = base * np.where(dom == 15, 1.15, 1.0)
    base = base * (1 + 0.008 * np.arange(n_dias) / 30)            # crescimento suave
    black_friday = (mes == 11) & (dow == 4) & (dom + 7 > 30)
    w_geral = base
    w_compra = base * np.where(black_friday, 4.0, 1.0) * np.where((mes == 12) & (dom >= 10), 1.6, 1.0)
    w_levant = base * np.where(dom >= 25, 1.3, 1.0)

    dia_idx = np.zeros(m, dtype=int)
    for t in range(6):
        mk = tipo == t
        pesos = {1: w_compra, 0: w_levant}.get(t, w_geral)
        dia_idx[mk] = rng.choice(n_dias, mk.sum(), p=pesos / pesos.sum())

    hora = np.clip(np.round(rng.normal(13, 4.5, m)), 0, 23).astype(int)
    hora = np.where(canal == 5, rng.integers(8, 16, m), hora)

    # Valor (AOA) proporcional à renda
    renda_tx = renda[cust]
    valor = renda_tx * FACTOR_VALOR[tipo] * rng.lognormal(0, SIGMA_VALOR[tipo])
    # levantamentos em múltiplos de 1 000 AOA; limite de 150 000 AOA por operação em ATM
    valor = np.where(tipo == 0, np.maximum(np.round(valor / 1000) * 1000, 1000),
                     np.maximum(valor, 100))
    valor = np.where((tipo == 0) & (canal == 0), np.minimum(valor, 150_000), valor)
    anomalia = np.zeros(m, dtype=int)

    # Anomalia 1: valores atípicos de madrugada
    n_an = int(m * taxa_anomalia)
    if n_an > 0:
        idx = rng.choice(m, n_an, replace=False)
        valor[idx] *= rng.uniform(8, 25, n_an)
        hora[idx] = rng.integers(0, 5, n_an)
        anomalia[idx] = 1

    # Anomalia 2: picos de volume num canal, num dia (ex.: ataque / campanha)
    eventos = [(3, 2), (2, 2), (1, 1), (3, 2)]        # (canal, tipo)
    dias_ev = rng.choice(np.arange(30, n_dias), len(eventos), replace=False)
    extra = {k_: [] for k_ in ("conta_idx", "tipo", "canal", "dia_idx", "hora", "valor", "cust")}
    n_contas_total = len(contas)
    for (c, t), d in zip(eventos, dias_ev):
        q = int(rng.integers(2500, 4500))
        ci = rng.integers(0, n_contas_total, q)
        cu = np.repeat(np.arange(n), n_contas)[ci]
        val = renda[cu] * FACTOR_VALOR[t] * rng.lognormal(0, SIGMA_VALOR[t], q)
        extra["conta_idx"].append(ci)
        extra["tipo"].append(np.full(q, t))
        extra["canal"].append(np.full(q, c))
        extra["dia_idx"].append(np.full(q, d))
        extra["hora"].append(rng.integers(1, 4, q))
        extra["valor"].append(np.maximum(val, 100))
        extra["cust"].append(cu)
    conta_idx = np.concatenate([conta_idx] + extra["conta_idx"])
    tipo = np.concatenate([tipo] + extra["tipo"])
    canal = np.concatenate([canal] + extra["canal"])
    dia_idx = np.concatenate([dia_idx] + extra["dia_idx"])
    hora = np.concatenate([hora] + extra["hora"])
    valor = np.concatenate([valor] + extra["valor"])
    n_burst = sum(len(a) for a in extra["conta_idx"])
    anomalia = np.concatenate([anomalia, np.full(n_burst, 2)])

    df = pd.DataFrame({
        "conta_id": pd.Categorical.from_codes(conta_idx, categories=contas["conta_id"]),
        "data_transacao": dias.to_numpy()[dia_idx],
        "hora": hora,
        "tipo_transacao": pd.Categorical.from_codes(tipo, categories=TIPOS),
        "canal": pd.Categorical.from_codes(canal, categories=CANAIS),
        "valor_aoa": np.round(valor, 2),
        "_anomalia": anomalia,
    })
    df = df.sort_values(["data_transacao", "hora"], kind="stable").reset_index(drop=True)
    df.insert(0, "transacao_id", np.arange(1, len(df) + 1))

    rotulos = df.loc[df["_anomalia"] > 0, ["transacao_id", "_anomalia"]].copy()
    rotulos["tipo_anomalia"] = rotulos["_anomalia"].map({1: "valor_atipico_madrugada",
                                                          2: "pico_volume_canal"})
    rotulos = rotulos.drop(columns="_anomalia")
    df = df.drop(columns="_anomalia")
    return df, rotulos


# --------------------------------------------------------------------------- #
# Programa principal
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="Gerador de dados bancários sintéticos (Angola)")
    ap.add_argument("--clientes", type=int, default=50_000)
    ap.add_argument("--emprestimos", type=int, default=30_000)
    ap.add_argument("--transacoes", type=int, default=3_000_000,
                    help="número aproximado de transacções (sem contar picos injectados)")
    ap.add_argument("--pd-alvo", type=float, default=0.14,
                    help="PD média latente; o incumprimento observado fica abaixo (censura)")
    ap.add_argument("--taxa-anomalia", type=float, default=0.0004)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--saida", type=str, default="data/raw")
    ap.add_argument("--formato", choices=["csv", "parquet"], default="csv")
    ap.add_argument("--sal", type=str,
                    default=os.environ.get("SAL_PSEUDONIMIZACAO", "credit-risk-ao"),
                    help="sal do hash do cliente_id (em produção ficaria num cofre)")
    args = ap.parse_args()

    t0 = time.time()
    rng = np.random.default_rng(args.seed)
    pasta = Path(args.saida)
    pasta.mkdir(parents=True, exist_ok=True)

    print("▶ A gerar dados sintéticos (contexto angolano, valores em AOA)...")
    clientes, ocultos = gerar_clientes(rng, args.clientes, args.sal)
    contas, n_contas, acc_start = gerar_contas(rng, clientes)
    emp, internos = gerar_emprestimos(rng, clientes, ocultos, contas, acc_start,
                                      args.emprestimos, args.pd_alvo)
    pag, estado = gerar_pagamentos(rng, emp, internos)
    emp["estado_contrato"] = estado
    trans, rotulos = gerar_transacoes(rng, clientes, ocultos, contas, n_contas, acc_start,
                                      args.transacoes, args.taxa_anomalia)

    print(f"▶ A gravar em {pasta.resolve()} ({args.formato})")
    gravar(clientes, "clientes", pasta, args.formato)
    gravar(contas, "contas", pasta, args.formato)
    gravar(emp, "emprestimos", pasta, args.formato)
    gravar(pag, "pagamentos_emprestimo", pasta, args.formato)
    gravar(trans, "transacoes", pasta, args.formato)
    gravar(rotulos, "validacao_anomalias", pasta, args.formato)

    # ----------------------------- verificações ----------------------------- #
    print("\n▶ Verificações rápidas de sanidade")
    inc = (emp["estado_contrato"] == "Incumprimento").mean()
    print(f"   PD latente média ........ {internos['pd'].mean():.1%}")
    print(f"   Incumprimento observado . {inc:.1%}  (≥90 dias de atraso)")
    dti = emp["prestacao_mensal_aoa"].to_numpy() / internos["renda"]
    faixa = pd.cut(dti, [0, 0.30, 0.50, 10], labels=["DTI <30%", "DTI 30-50%", "DTI >50%"])
    tabela = (emp.assign(faixa=faixa)
                 .groupby("faixa", observed=True)["estado_contrato"]
                 .apply(lambda s: (s == "Incumprimento").mean()))
    for k_, v in tabela.items():
        print(f"   {k_:<12} → incumprimento {v:.1%}")
    top = trans.groupby(["data_transacao", "canal"], observed=True).size().nlargest(3)
    print("   Maiores picos dia×canal:")
    for (d, c), q in top.items():
        print(f"     {pd.Timestamp(d).date()}  {c:<18} {q:>6,} transacções")
    print(f"\n✔ Concluído em {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
