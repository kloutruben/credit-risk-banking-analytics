-- Volume diário por canal com média móvel de 30 dias (sem o próprio dia),
-- z-score e sinalização de picos (z > 3). Cobre o requisito
-- "monitoramento de picos de transacções por canal".
with limites as (
    select min(data_transacao) as d_min, max(data_transacao) as d_max
    from {{ ref('fato_transacoes') }}
),

calendario as (
    select d.data_id, d.data, c.canal_id, c.canal
    from {{ ref('dim_data') }} d
    cross join {{ ref('dim_canal') }} c
    where d.data between (select d_min from limites) and (select d_max from limites)
),

diario as (
    select
        data_transacao                       as data,
        canal_id,
        count(*)                             as n_transacoes,
        sum(valor_aoa)                       as valor_total_aoa
    from {{ ref('fato_transacoes') }}
    group by 1, 2
),

serie as (
    select
        cal.data_id,
        cal.data,
        cal.canal_id,
        cal.canal,
        coalesce(d.n_transacoes, 0)          as n_transacoes,
        coalesce(d.valor_total_aoa, 0)       as valor_total_aoa
    from calendario cal
    left join diario d using (data, canal_id)
),

janela as (
    select
        *,
        avg(n_transacoes) over w             as media_movel_30d,
        stddev_samp(n_transacoes) over w     as desvio_30d,
        count(*) over w                      as n_dias_janela
    from serie
    window w as (
        partition by canal_id order by data
        rows between 30 preceding and 1 preceding
    )
)

select
    data_id,
    data,
    canal_id,
    canal,
    n_transacoes,
    valor_total_aoa,
    round(media_movel_30d, 2)                as media_movel_30d,
    round(desvio_30d, 2)                     as desvio_30d,
    case
        when n_dias_janela >= 30 and desvio_30d > 0
        then round((n_transacoes - media_movel_30d) / desvio_30d, 2)
    end                                      as z_score,
    coalesce(n_dias_janela >= 30 and desvio_30d > 0
             and (n_transacoes - media_movel_30d) / desvio_30d > 3, false)
                                             as flag_pico
from janela
