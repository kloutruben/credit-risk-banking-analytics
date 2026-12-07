select
    emprestimo_id,
    cliente_id,
    conta_id,
    produto,
    cast(montante_aoa as decimal(18, 2))            as montante_aoa,
    cast(prazo_meses as integer)                    as prazo_meses,
    cast(taxa_juro_anual_pct as decimal(6, 2))      as taxa_juro_anual_pct,
    cast(prestacao_mensal_aoa as decimal(18, 2))    as prestacao_mensal_aoa,
    cast(data_concessao as date)                    as data_concessao,
    cast(n_atrasos_previos_12m as integer)          as n_atrasos_previos_12m,
    estado_contrato
from {{ source('raw', 'emprestimos') }}
