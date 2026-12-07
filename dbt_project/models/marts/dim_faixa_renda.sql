-- Faixas de renda mensal (AOA). Limite inferior inclusivo, superior exclusivo.
select * from (
    values
        (1, 'Até 150 mil Kz',      0,        150000),
        (2, '150 a 300 mil Kz',    150000,   300000),
        (3, '300 a 600 mil Kz',    300000,   600000),
        (4, '600 mil a 1,5 M Kz',  600000,   1500000),
        (5, 'Acima de 1,5 M Kz',   1500000,  1000000000)
) as t(faixa_renda_id, faixa_renda, renda_min_aoa, renda_max_aoa)
