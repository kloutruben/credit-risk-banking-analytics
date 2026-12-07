select
    transacao_id,
    conta_id,
    cast(data_transacao as date)                    as data_transacao,
    cast(hora as smallint)                          as hora,
    tipo_transacao,
    canal,
    cast(valor_aoa as decimal(18, 2))               as valor_aoa
from {{ source('raw', 'transacoes') }}
