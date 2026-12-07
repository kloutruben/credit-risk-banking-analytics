-- Transacções, montantes e exposição não podem ser negativos.
select transacao_id as id from {{ ref('fato_transacoes') }} where valor_aoa <= 0
union all
select emprestimo_id from {{ ref('fato_credito') }} where montante_aoa <= 0 or exposicao_aoa < 0
