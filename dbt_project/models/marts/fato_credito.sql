-- Fato de crédito: 1 linha por contrato, com métricas de risco à data de referência.
-- Regras (ver docs/business_rules.md):
--   DTI (taxa de endividamento) = prestação mensal / renda mensal
--   NPL / default = prestação em aberto com 90 ou mais dias de atraso
--   Exposição = saldo devedor estimado (amortização francesa após as prestações pagas)

with emprestimos as (
    select * from {{ ref('stg_emprestimos') }}
),

pagamentos as (
    select
        emprestimo_id,
        count(*)                                                       as n_prestacoes_vencidas,
        count(*) filter (where data_pagamento is not null)             as n_prestacoes_pagas,
        count(*) filter (where dias_atraso > 0)                        as n_prestacoes_com_atraso,
        max(dias_atraso)                                               as max_dias_atraso_historico,
        coalesce(max(dias_atraso) filter (where data_pagamento is null), 0)
                                                                       as dias_atraso_atual,
        coalesce(sum(valor_prestacao_aoa)
                 filter (where data_pagamento is null and dias_atraso > 0), 0)
                                                                       as valor_em_atraso_aoa,
        coalesce(sum(valor_pago_aoa), 0)                               as total_pago_aoa
    from {{ ref('stg_pagamentos') }}
    group by emprestimo_id
),

clientes as (
    select cliente_id, renda_mensal_aoa, faixa_renda_id
    from {{ ref('dim_cliente') }}
),

base as (
    select
        e.*,
        c.renda_mensal_aoa,
        c.faixa_renda_id,
        coalesce(p.n_prestacoes_vencidas, 0)       as n_prestacoes_vencidas,
        coalesce(p.n_prestacoes_pagas, 0)          as n_prestacoes_pagas,
        coalesce(p.n_prestacoes_com_atraso, 0)     as n_prestacoes_com_atraso,
        coalesce(p.max_dias_atraso_historico, 0)   as max_dias_atraso_historico,
        coalesce(p.dias_atraso_atual, 0)           as dias_atraso_atual,
        coalesce(p.valor_em_atraso_aoa, 0)         as valor_em_atraso_aoa,
        coalesce(p.total_pago_aoa, 0)              as total_pago_aoa,
        e.taxa_juro_anual_pct / 1200.0             as taxa_mensal
    from emprestimos e
    left join clientes c using (cliente_id)
    left join pagamentos p using (emprestimo_id)
)

select
    emprestimo_id,
    cliente_id,
    conta_id,
    cast(strftime(data_concessao, '%Y%m%d') as integer)                as data_concessao_id,
    faixa_renda_id,
    produto,
    estado_contrato,
    montante_aoa,
    prazo_meses,
    taxa_juro_anual_pct,
    prestacao_mensal_aoa,
    renda_mensal_aoa,
    round(prestacao_mensal_aoa / renda_mensal_aoa, 4)                  as dti_taxa_endividamento,
    case
        when prestacao_mensal_aoa / renda_mensal_aoa < 0.30  then 'Até 30%'
        when prestacao_mensal_aoa / renda_mensal_aoa <= 0.50 then '30% a 50%'
        else 'Acima de 50%'
    end                                                                as faixa_dti,
    n_atrasos_previos_12m,
    data_concessao,
    strftime(data_concessao, '%Y-%m')                                  as safra_concessao,
    date_sub('month', data_concessao,
             cast('{{ var("data_referencia") }}' as date))             as meses_desde_concessao,
    n_prestacoes_vencidas,
    n_prestacoes_pagas,
    n_prestacoes_com_atraso,
    max_dias_atraso_historico,
    dias_atraso_atual,
    case
        when dias_atraso_atual = 0  then 'Em dia'
        when dias_atraso_atual < 30 then '1-29 dias'
        when dias_atraso_atual < 60 then '30-59 dias'
        when dias_atraso_atual < 90 then '60-89 dias'
        else '90+ dias'
    end                                                                as faixa_atraso,
    dias_atraso_atual >= 90                                            as flag_default,
    valor_em_atraso_aoa,
    total_pago_aoa,
    -- saldo devedor estimado (0 se liquidado)
    case
        when estado_contrato = 'Liquidado' then 0
        else round(
            montante_aoa
            * (pow(1 + taxa_mensal, prazo_meses) - pow(1 + taxa_mensal, n_prestacoes_pagas))
            / (pow(1 + taxa_mensal, prazo_meses) - 1), 2)
    end                                                                as exposicao_aoa
from base
