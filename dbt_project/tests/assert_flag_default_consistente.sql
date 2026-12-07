-- O flag de default (>= 90 dias em aberto) tem de coincidir com o estado do contrato.
select emprestimo_id
from {{ ref('fato_credito') }}
where flag_default <> (estado_contrato = 'Incumprimento')
