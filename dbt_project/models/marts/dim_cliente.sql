-- Dimensão cliente. A chave é o cliente_id pseudonimizado (hash).
with clientes as (
    select
        *,
        date_sub('year', data_nascimento,
                 cast('{{ var("data_referencia") }}' as date))       as idade,
        date_sub('year', data_inicio_relacionamento,
                 cast('{{ var("data_referencia") }}' as date))       as anos_relacionamento
    from {{ ref('stg_clientes') }}
),

faixas as (
    select * from {{ ref('dim_faixa_renda') }}
)

select
    c.cliente_id,
    c.documento_mascarado,
    c.genero,
    c.estado_civil,
    c.provincia,
    c.situacao_profissional,
    c.data_nascimento,
    c.idade,
    case
        when c.idade < 25 then '18-24'
        when c.idade < 35 then '25-34'
        when c.idade < 45 then '35-44'
        when c.idade < 55 then '45-54'
        else '55+'
    end                                  as faixa_etaria,
    c.renda_mensal_aoa,
    f.faixa_renda_id,
    c.data_inicio_relacionamento,
    c.anos_relacionamento
from clientes c
left join faixas f
    on c.renda_mensal_aoa >= f.renda_min_aoa
   and c.renda_mensal_aoa <  f.renda_max_aoa
