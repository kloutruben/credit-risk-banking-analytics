select
    pagamento_id,
    emprestimo_id,
    cast(numero_prestacao as integer)               as numero_prestacao,
    cast(data_vencimento as date)                   as data_vencimento,
    cast(data_pagamento as date)                    as data_pagamento,
    cast(valor_prestacao_aoa as decimal(18, 2))     as valor_prestacao_aoa,
    cast(valor_pago_aoa as decimal(18, 2))          as valor_pago_aoa,
    cast(dias_atraso as integer)                    as dias_atraso,
    estado_prestacao
from {{ source('raw', 'pagamentos_emprestimo') }}
