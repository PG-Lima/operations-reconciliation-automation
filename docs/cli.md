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

O comando fecha a competência anterior à data de execução e só pode ser executado na primeira segunda-feira do mês seguinte ou depois dela. Sem `--as-of`, a aplicação usa a data local atual. **Por padrão, o comando executa uma prévia sem alterar a referência ativa, o arquivo de arquivamento ou o JSON de tarefas.**

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07
```

| Argumento | Obrigatório | Descrição |
|---|---|---|
| `--movement-dir` | Sim | Pasta local com as planilhas de movimentação. |
| `--reference` | Sim | Arquivo Excel da referência ativa da competência que será fechada. |
| `--archive-dir` | Sim | Pasta para arquivar a referência anterior; usada somente com `--apply`. |
| `--output-dir` | Sim | Pasta do relatório e da referência candidata. |
| `--task-board` | Sim | Caminho JSON do quadro simulado; é gravado somente com `--apply`. |
| `--as-of` | Não | Data de execução em `YYYY-MM-DD`; quando omitida, usa a data atual. |
| `--apply` | Não | Solicita a aplicação efetiva: grava tarefas, arquiva a referência anterior e promove a candidata. |
| `--confirm-promotion` | Com `--apply` | Confirma a competência exata em `YYYY-MM`; deve acompanhar `--apply`. |

A prévia gera `reconciliation_YYYY-MM.xlsx` e `reference_candidate_YYYY-MM.xlsx` dentro de `--output-dir`. Para aplicar, revise os dois arquivos e execute novamente com `--apply --confirm-promotion YYYY-MM`, mantendo a mesma data `--as-of`, os mesmos arquivos de entrada e o mesmo diretório de saída usados na prévia. Um manifesto registra hashes dos arquivos; se a entrada, o relatório ou a candidata mudar, a aplicação é bloqueada. Para uma nova prévia depois de uma alteração, use um diretório de saída limpo.

Os diretórios de movimentações, referência ativa, arquivamento, quadro JSON e saída precisam ser separados; não use diretórios iguais, aninhados ou compartilhados entre essas funções. Use somente dados fictícios em pastas isoladas.

Na aplicação, o sistema persiste tarefas simuladas, arquiva uma cópia byte a byte da referência anterior e promove a candidata validada. O comando é manual; o repositório não configura o Windows Task Scheduler nem outro agendador do sistema operacional. Consulte o [guia de fechamento mensal](monthly-close.md) para os pré-requisitos, a ordem completa e os limites de recuperação.

## Códigos de saída

- `0`: comando concluído. No fechamento mensal, a saída identifica se foi concluída uma prévia ou uma aplicação.
- `1`: falha de execução, inclusive fonte ausente/inválida, data de fechamento ainda não elegível, candidata desatualizada, quadro JSON inválido ou falha de arquivamento/promoção. Uma prévia pode já ter gerado relatório ou candidata antes de uma falha posterior.
- `2`: argumentos ausentes ou inválidos, tratados pelo argparse.

A CLI não cria dados de exemplo, não agenda execuções, não acessa serviços remotos, não cria tarefas em quadros externos e não modifica as planilhas de movimentação. No fechamento mensal padrão, a referência ativa, o arquivo de arquivamento e o quadro JSON não são alterados. Somente o uso explícito de `--apply` pode modificar os caminhos de saída informados, após a confirmação exata da competência. Não execute o comando em dados ou diretórios reais de empregadores.

## Verificação

Execute os testes da interface:

```powershell
python -m pytest tests/unit/test_cli.py -v
```

Execute também a suíte completa de qualidade antes de propor mudanças.
