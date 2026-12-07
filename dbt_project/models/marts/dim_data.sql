-- Dimensão calendário (2024-2026), com atributos úteis para sazonalidade.
with datas as (
    select cast(d as date) as data
    from generate_series(date '2024-01-01', date '2026-12-31', interval 1 day) as t(d)
)

select
    cast(strftime(data, '%Y%m%d') as integer)                       as data_id,
    data,
    year(data)                                                      as ano,
    quarter(data)                                                   as trimestre,
    month(data)                                                     as mes,
    strftime(data, '%Y-%m')                                         as ano_mes,
    (['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho',
      'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'])[month(data)]
                                                                    as nome_mes,
    day(data)                                                       as dia,
    isodow(data)                                                    as dia_semana,
    (['Segunda-feira', 'Terça-feira', 'Quarta-feira', 'Quinta-feira',
      'Sexta-feira', 'Sábado', 'Domingo'])[isodow(data)]            as nome_dia_semana,
    isodow(data) >= 6                                               as eh_fim_de_semana,
    (day(data) >= 25 or day(data) <= 3)                             as eh_periodo_salarial,
    (month(data) = 11 and isodow(data) = 5 and day(data) + 7 > 30) as eh_black_friday
from datas
