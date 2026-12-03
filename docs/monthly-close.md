# Fechamento mensal

O subcomando `close-month` calcula o fechamento da competência anterior e prepara uma nova referência mensal. **Por padrão, ele executa somente uma prévia**: gera o relatório e uma planilha candidata, sem arquivar a referência ativa, promover a candidata ou gravar tarefas no JSON local.

O projeto é educacional e deve ser executado com dados fictícios. O fluxo é manual; o repositório não instala nem agenda uma tarefa do Windows Task Scheduler, cron ou outro agendador.

## Pré-requisitos

- Uma planilha fictícia de movimentações da competência que será fechada.
- O arquivo de referência ativa, cujo cabeçalho deve indicar essa mesma competência.
- Uma pasta para a cópia arquivada da referência (usada somente com `--apply`).
- Uma pasta para relatórios e candidatas.
- Um caminho JSON para o quadro de tarefas simulado (lido/gravado somente com `--apply`).

Não use planilhas reais de empregadores ou clientes no projeto público. Mantenha dados de exemplo e artefatos gerados fora de qualquer diretório corporativo sincronizado.

## Elegibilidade e competência

A competência fechada é o mês imediatamente anterior à data de execução. O comando só é elegível na primeira segunda-feira do mês seguinte ou depois dela.

O argumento opcional `--as-of` permite informar uma data para testes determinísticos. Quando omitido, a aplicação usa a data local atual. Exemplo: com `--as-of 2026-12-07`, a competência fechada é novembro de 2026.

## Prévia padrão

No PowerShell, com o ambiente virtual ativo e o pacote instalado:

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07
```

A prévia gera:

- `reports/reconciliation_2026-11.xlsx`: relatório da comparação.
- `reports/reference_candidate_2026-12.xlsx`: nova referência candidata para inspeção.

A prévia não grava no caminho `--task-board`, não cria o arquivo de arquivamento e não substitui o caminho `--reference`. Ela calcula as tarefas elegíveis em memória e informa quantas seriam planejadas.

## Aplicação explícita

Depois de abrir e revisar o relatório e a referência candidata, a aplicação pode ser solicitada de forma explícita:

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07 --apply --confirm-promotion 2026-11
```

`--apply` é obrigatório para gravar tarefas simuladas, arquivar a referência anterior e promover a candidata para o caminho informado em `--reference`. `--confirm-promotion` também é obrigatório e deve repetir exatamente a competência que será fechada, no formato `YYYY-MM`. Uma confirmação diferente ou ausente interrompe a operação antes de processar os arquivos.

Mesmo no modo aplicado, use somente uma cópia fictícia e isolada dos arquivos. Não aponte o comando para pastas reais, compartilhadas ou sincronizadas.

## Como a nova referência é construída

O arquivo de movimentações é selecionado pelas regras de descoberta existentes. A maior Data da Liberação real na competência define a data de corte.

A nova referência contém somente empresas com pelo menos um registro `LIBERADO` na competência fechada. Para cada empresa, a quantidade esperada da próxima competência passa a ser o total efetivamente liberado e os dias previstos passam a ser os dias únicos observados. Empresas sem movimentação são removidas; empresas novas com movimentação são incluídas.

## Ordem das etapas e limites

1. Validar a data e ler a referência ativa.
2. Descobrir e ler as movimentações da competência fechada.
3. Calcular a comparação e gerar o relatório.
4. Construir a referência candidata e relê-la para validar competência, empresas, quantidades e dias.
5. Na prévia, parar aqui e calcular as tarefas somente em memória.
6. Com `--apply`, gravar as tarefas simuladas, arquivar a referência anterior e substituir atomicamente o caminho ativo pela candidata validada.

O arquivamento é uma cópia byte a byte e tentativas repetidas verificam se o arquivo já existente corresponde à referência original. A promoção é atômica no mesmo sistema de arquivos, mas isso não substitui a revisão humana, o isolamento dos arquivos ou um backup independente.

## Limitações

O fluxo é local e sequencial. Não há integração com Monday.com, criação de tarefas externas, agendamento automático nem coordenação de execuções concorrentes. O quadro de tarefas é apenas uma simulação JSON.