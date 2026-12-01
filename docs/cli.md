# Interface de linha de comando

A interface de linha de comando permite executar uma conciliação local sem escrever um script Python que chame diretamente a função de aplicação.

## Instalação

Com o ambiente virtual ativo, instale o projeto e as dependências:

```powershell
python -m pip install -e ".[dev]"
```

O pacote registra o comando `operations-reconciliation` no ambiente Python ativo.

## Executar uma conciliação

```powershell
operations-reconciliation reconcile --movement-dir "data/movements" --reference-dir "data/references" --competence 2026-11 --cutoff-date 2026-11-12 --output "output/reconciliation.xlsx" --evaluation-date 2026-11-13 --task-board "local-state/task-board.json"
```

### Argumentos

| Argumento | Obrigatório | Descrição |
|---|---|---|
| `reconcile` | Sim | Subcomando para executar uma conciliação. |
| `--movement-dir` | Sim | Pasta local com as planilhas de movimentação. |
| `--reference-dir` | Sim | Pasta local com a planilha de referência. |
| `--competence` | Sim | Competência no formato `YYYY-MM`. |
| `--cutoff-date` | Sim | Última data de liberação incluída, no formato `YYYY-MM-DD`. |
| `--output` | Sim | Caminho local do relatório de saída, com extensão `.xlsx`. |
| `--evaluation-date` | Não | Data usada para avaliar as classificações. Quando omitida, assume a data de corte. |
| `--task-board` | Não | Caminho de um arquivo `.json` para persistir a simulação local. Quando omitido, nenhuma tarefa é simulada. |

A CLI valida o formato da competência e das datas antes de chamar `run_reconciliation()`. As regras de negócio, a descoberta dos arquivos, a leitura das planilhas, a comparação e a geração do relatório permanecem na aplicação e nos adaptadores existentes. Quando `--task-board` é informado, somente empresas `Menor` geram tarefas simuladas com título `Empresa - YYYY-MM`; reexecuções ignoram identidades já armazenadas. O diretório `local-state/` é ignorado pelo Git por padrão.

Os diretórios e arquivos de entrada precisam existir e atender aos [contratos Excel](learning-guide.md#entender-os-contratos-das-planilhas). A descoberta procura arquivos diretamente nas pastas informadas e não percorre subpastas.

## Executar o fechamento mensal

O comando fecha a competência anterior à data de execução. Ele só pode ser executado na primeira segunda-feira do mês seguinte ou depois dela. Sem `--as-of`, a aplicação usa a data local atual.

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07
```

| Argumento | Obrigatório | Descrição |
|---|---|---|
| `--movement-dir` | Sim | Pasta local com as planilhas de movimentação. |
| `--reference` | Sim | Arquivo Excel da referência ativa da competência que será fechada. |
| `--archive-dir` | Sim | Pasta para arquivar a referência anterior. |
| `--output-dir` | Sim | Pasta do relatório da competência fechada. |
| `--task-board` | Sim | Arquivo JSON persistente para simular tarefas e permitir tentativas idempotentes. |
| `--as-of` | Não | Data de execução em `YYYY-MM-DD`; quando omitida, usa a data atual. |

O fechamento gera um relatório chamado `reconciliation_YYYY-MM.xlsx`. A referência ativa só é substituída depois que o relatório e as tarefas forem processados, a referência candidata for relida e validada e a versão anterior for arquivada. Uma repetição após falha reutiliza o arquivo arquivado e ignora tarefas já criadas.

A execução é manual. O repositório não configura o Windows Task Scheduler nem outro agendador do sistema operacional. Consulte o [guia de fechamento mensal](monthly-close.md) para os pré-requisitos, a ordem completa e os limites de recuperação.

## Códigos de saída

- `0`: comando concluído. Na conciliação, o relatório foi gerado; no fechamento, a referência seguinte foi promovida.
- `1`: falha de execução, inclusive fonte ausente/inválida, data de fechamento ainda não elegível, quadro JSON inválido ou falha de arquivamento/promoção. O relatório pode já existir e tarefas podem já ter sido criadas se uma etapa posterior falhar.
- `2`: argumentos ausentes ou inválidos, tratados pelo argparse.

A CLI não cria dados de exemplo, não agenda execuções, não acessa serviços remotos, não cria tarefas em quadros externos e não modifica as planilhas de movimentação. O subcomando `close-month` atualiza somente o caminho de referência ativa que foi informado, depois de arquivar e validar as etapas anteriores.

## Verificação

Execute os testes da interface:

```powershell
python -m pytest tests/unit/test_cli.py -v
```

Execute também a suíte completa de qualidade antes de propor mudanças.
