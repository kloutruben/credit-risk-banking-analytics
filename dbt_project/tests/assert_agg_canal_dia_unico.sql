-- Uma linha por (data, canal) na tabela de picos.
select data, canal_id, count(*) as n
from {{ ref('agg_volume_canal_dia') }}
group by 1, 2
having count(*) > 1
