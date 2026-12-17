# Operação e rotina

## Preparar

1. Configure `.env` com o nome da biblioteca sincronizada, pasta de relatórios e caminho da referência ativa.
2. Confirme que `Planilhas/` existe na pasta de origem.
3. Verifique se a referência ativa corresponde à competência esperada.
4. Faça os primeiros ensaios com cópias isoladas e dados sintéticos.

## Execução diária

Execute `python .\src\robo_comparacao.py`. O robô descobre planilhas candidatas, seleciona a fonte, consolida por empresa + tipo, compara com a referência, grava o relatório e executa a integração Monday somente quando explicitamente habilitada.

## Fechamento mensal

O fechamento da competência anterior ocorre no dia 1, ou no dia 2 quando o dia 1 é domingo. Uma execução posterior tenta recuperar o fechamento pendente. A planilha é selecionada pela maior data de liberação válida; não é necessário haver movimento no último dia do calendário. A referência ativa é preservada quando não há fonte válida ou uma etapa essencial falha.

## Validação sem efeitos externos

Execute:

```powershell
python -m py_compile .\src\robo_comparacao.py
python -m unittest discover -s .\tests -v
python -m ruff check src tests
```

Os testes usam dados sintéticos e mocks; não acessam OneDrive, SharePoint ou Monday.com. Mantenha `MONDAY_CREATE_ITEMS_ENABLED=false` até validar a integração no seu próprio quadro de teste.
