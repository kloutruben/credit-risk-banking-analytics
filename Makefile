.PHONY: dados carregar dbt docs tudo

dados:
	python src/generate_data.py

carregar:
	python src/load_to_duckdb.py

dbt:
	cd dbt_project && dbt build --profiles-dir .

docs:
	cd dbt_project && dbt docs generate --profiles-dir . && dbt docs serve --profiles-dir .

tudo: dados carregar dbt
