# Operations Reconciliation Automation — Robô 2

**Version 1.1.0**

This is the existing **second robot** in a two-robot portfolio. The first robot, `automacao-crm-excel-cloud`, remains in its own repository and handles the Pipedrive/Excel workflow. This update belongs to `operations-reconciliation-automation`: it is not a third robot and does not create another repository.

The robot reconciles monthly operational releases against a reference workbook at the **Company (Contract) + Load Type** grain. Each company/load-type pair is compared independently. The project is intended as a reusable portfolio and learning template; each adopter configures their own local folders, workbook contract, Monday workspace, credentials, and business rules.

Only generic code, empty configuration placeholders, and synthetic tests are included. No company workbooks, workspace names, IDs, tokens, internal folder paths, logs, backups, or generated reports are part of the public project.

## Português

### O que o Robô 2 faz

- Lê planilhas `.xls`, `.xlsx` e `.xlsm`, incluindo exportações HTML do Excel salvas como `.xls`.
- Considera somente registros `LIBERADO` e valida empresa, tipo de carga, quantidade e data.
- Seleciona a planilha da competência pela maior `Data da Liberação` válida; a modificação do arquivo desempata.
- Consolida quantidades, dias e datas por empresa + tipo de carga.
- Classifica cada combinação como `Aguardando`, `Menor`, `Igual`, `Maior` ou `Não pagou`. Combinações novas aparecem em `Novas cargas`.
- Gera relatórios Excel e promove a referência mensal, arquivando a versão anterior.
- Pode criar itens Monday para `Menor` e `Não pagou`, deduplicados por empresa + tipo + competência.
- Para `Menor`, envia a última data de liberação; para `Não pagou`, deixa a data vazia.
- Usa Windows Credential Manager (`keyring`) ou variável de ambiente para obter o token.
- A criação real no Monday fica **desabilitada por padrão**. O token só pode ser enviado para `https://api.monday.com/v2` por HTTPS.

### Requisitos e instalação

Windows 10/11 é recomendado para OneDrive sincronizado e Gerenciador de Credenciais. Compatível com Python 3.13 e 3.14.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Configure `.env` com os caminhos e identificadores do seu próprio ambiente. Não armazene tokens ou segredos no arquivo; ele é ignorado pelo Git.

### Pastas e referência

`SHARED_FOLDER_NAME` identifica uma biblioteca/pasta já sincronizada no OneDrive do operador. Dentro dela, o robô espera `Planilhas/` com arquivos `Planilha*`. Os relatórios são gravados em `<biblioteca>/<REPORT_FOLDER_NAME>/<ano>/`.

`REFERENCE_WORKBOOK_PATH` aponta para a referência ativa. A aba padrão é `Referencia_Principal`, com cabeçalho na linha 5. A referência precisa conter `Empresa`, `Tipo da Carga`, `Quantidade consolidada (mmm/aaaa)` e `Dias de liberação observados`. Referências antigas sem tipo precisam ser migradas; não é seguro inventar um tipo ou somar cargas diferentes.

### Monday.com (opcional)

Configure os IDs e títulos do seu próprio quadro, grupo e colunas em `.env`. Não copie identificadores de outro workspace. A integração exige `MONDAY_CREATE_ITEMS_ENABLED=true` explicitamente. Antes disso, nenhum item é criado.

Para cadastrar o token no Gerenciador de Credenciais do Windows:

```powershell
python .\src\robo_comparacao.py --configurar-token-monday
```

A integração consulta e cria itens somente no grupo configurado. Não atualiza nem exclui itens existentes. Itens antigos sem tipo são ambíguos e podem bloquear novas criações para evitar duplicações. Teste primeiro com um quadro de demonstração e permissões mínimas: habilitar a integração pode criar itens e opções Dropdown reais.

### Testes e execução

Os testes usam dados sintéticos e mocks; não acessam OneDrive, SharePoint ou Monday.com.

```powershell
python -m py_compile .\src\robo_comparacao.py
python -m unittest discover -s .\tests -v
python -m ruff check src tests
python .\src\robo_comparacao.py
```

Os diretórios locais `dados/`, `logs/`, `controle/` e `relatorios/` são ignorados pelo Git. Nunca versione dados reais, planilhas, relatórios, backups ou logs.

## English

The robot reconciles monthly movement exports against a reference workbook by **Company (Contract) + Load Type**. Different load types for the same company are compared independently.

- Reads `.xls`, `.xlsx`, and `.xlsm`, including HTML-based Excel exports saved as `.xls`.
- Processes only `LIBERADO` rows and validates company, load type, quantity, and release date.
- Selects the workbook with the greatest valid release date; modification time breaks ties.
- Consolidates and classifies each company/load-type pair separately.
- Generates Excel reports and rolls the monthly reference forward with an archive.
- Can create Monday.com items for `Menor` and `Não pagou`, deduplicated by company + load type + competence.
- Monday creation is disabled by default. The token is restricted to the official HTTPS API endpoint.

Use Python 3.13 or 3.14. On Windows PowerShell:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Configure your own synced folder, reference workbook, and Monday board/group/column identifiers in `.env`. Never commit `.env`, company workbooks, reports, logs, backups, or workspace identifiers.

Run the automated checks with:

```powershell
python -m py_compile .\src\robo_comparacao.py
python -m unittest discover -s .\tests -v
python -m ruff check src tests
```

See `docs/` for architecture, business rules, operations, and security in Portuguese and English. This is a reusable reference implementation, not production-certified software. Each adopter must confirm business rules, access rights, privacy requirements, backup/recovery, and authorization to publish code derived from internal processes.
