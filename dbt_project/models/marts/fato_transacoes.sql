-- Fato de transacções: 1 linha por movimento.
with transacoes as (
    select * from {{ ref('stg_transacoes') }}
),

contas as (
    select conta_id, cliente_id from {{ ref('dim_conta') }}
),

canais as (
    select canal_id, canal from {{ ref('dim_canal') }}
),

base as (
    select
        t.transacao_id,
        t.conta_id,
        c.cliente_id,
        ca.canal_id,
        cast(strftime(t.data_transacao, '%Y%m%d') as integer) as data_id,
        t.data_transacao,
        t.hora,
        t.tipo_transacao,
        t.valor_aoa,
        case
            when t.tipo_transacao in ('Transferência Recebida', 'Depósito') then 'Crédito'
            else 'Débito'
        end                                                    as direcao
    from transacoes t
    left join contas c  on t.conta_id = c.conta_id
    left join canais ca on t.canal = ca.canal
)

select
    transacao_id,
    conta_id,
    cliente_id,
    canal_id,
    data_id,
    data_transacao,
    hora,
    case
        when hora < 6  then 'Madrugada'
        when hora < 12 then 'Manhã'
        when hora < 18 then 'Tarde'
        else 'Noite'
    end                                                        as periodo_dia,
    tipo_transacao,
    direcao,
    valor_aoa,
    case when direcao = 'Crédito' then valor_aoa else -valor_aoa end as valor_assinado_aoa
from base
