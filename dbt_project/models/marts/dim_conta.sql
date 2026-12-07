select
    conta_id,
    cliente_id,
    tipo_conta,
    iban_mascarado,
    moeda,
    data_abertura
from {{ ref('stg_contas') }}
