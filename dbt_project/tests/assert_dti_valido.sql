-- DTI tem de estar entre 0 (exclusivo) e 1 (inclusivo).
select emprestimo_id
from {{ ref('fato_credito') }}
where dti_taxa_endividamento <= 0 or dti_taxa_endividamento > 1
