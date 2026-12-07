-- Canais de atendimento/transacção (contexto angolano).
select * from (
    values
        (1, 'ATM Multicaixa',     'Físico',  'Caixa automático da rede Multicaixa'),
        (2, 'TPA (POS)',          'Físico',  'Terminal de pagamento automático em comerciantes'),
        (3, 'Multicaixa Express', 'Digital', 'Aplicação móvel Multicaixa Express'),
        (4, 'USSD',               'Digital', 'Operações via código USSD'),
        (5, 'Internet Banking',   'Digital', 'Homebanking do banco'),
        (6, 'Balcão',             'Físico',  'Agência bancária')
) as t(canal_id, canal, tipo_canal, descricao)
