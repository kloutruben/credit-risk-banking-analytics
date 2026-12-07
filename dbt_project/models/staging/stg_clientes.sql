select
    cliente_id,
    documento_mascarado,
    cast(data_nascimento as date)                  as data_nascimento,
    genero,
    estado_civil,
    provincia,
    situacao_profissional,
    cast(renda_mensal_aoa as decimal(18, 2))       as renda_mensal_aoa,
    cast(data_inicio_relacionamento as date)       as data_inicio_relacionamento
from {{ source('raw', 'clientes') }}
