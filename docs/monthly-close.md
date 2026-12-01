# Fechamento mensal

O subcomando `close-month` fecha localmente a competência anterior à data de execução e promove uma nova referência mensal após validar o resultado. O processo é manual: o repositório não instala nem agenda uma tarefa do Windows Task Scheduler, cron ou outro agendador.

## Pré-requisitos

- Uma planilha de movimentações da competência que será fechada.
- O caminho do arquivo de referência ativo, cujo cabeçalho deve indicar essa mesma competência.
- Uma pasta de arquivamento para a cópia imutável da referência anterior.
- Uma pasta de relatórios.
- Um arquivo JSON local para o quadro de tarefas simulado.

Use somente dados fictícios no projeto público. A referência ativa, o relatório, o arquivo arquivado e o JSON podem conter nomes de empresas e quantidades operacionais. Mantenha-os em locais apropriados e fora do Git.

## Elegibilidade e competência

A competência fechada é o mês imediatamente anterior à data de execução. O comando só é elegível na primeira segunda-feira do mês seguinte ou depois dela. Se a execução prevista não ocorrer, a execução manual posterior no mesmo mês continua permitida.

O argumento opcional `--as-of` permite informar uma data de execução para testes e recuperação controlada. Quando omitido, a aplicação usa a data local atual.

Exemplo: com `--as-of 2026-12-07`, a competência fechada é novembro de 2026. Uma execução em 6 de dezembro ainda não é elegível; em 7 de dezembro ou depois, é.

## Executar o fechamento

No PowerShell, com o ambiente virtual ativo e o pacote instalado:

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07
```

Argumentos:

| Argumento | Obrigatório | Descrição |
|---|---|---|
| `--movement-dir` | Sim | Pasta local com as planilhas de movimentação. |
| `--reference` | Sim | Caminho do arquivo Excel que representa a referência ativa. |
| `--archive-dir` | Sim | Pasta que receberá a cópia arquivada da referência anterior. |
| `--output-dir` | Sim | Pasta do relatório de conciliação da competência fechada. |
| `--task-board` | Sim | JSON persistente usado para criar tarefas simuladas sem duplicação. |
| `--as-of` | Não | Data de execução no formato `YYYY-MM-DD`; quando omitida, usa a data atual. |

O relatório recebe o nome `reconciliation_YYYY-MM.xlsx`. O arquivo arquivado recebe o nome baseado no arquivo ativo e na competência fechada, por exemplo `active-reference_2026-11_archived.xlsx`.

## Como a nova referência é construída

O arquivo de movimentações é selecionado pelas regras de descoberta existentes: maior Data da Liberação na competência; data de modificação do arquivo apenas como desempate. A maior Data da Liberação real define a data de corte, sem exigir movimentação no último dia do calendário.

A nova referência contém somente empresas com pelo menos um registro `LIBERADO` na competência fechada. Para cada empresa:

- A quantidade esperada da próxima competência é o total efetivamente liberado.
- Os dias previstos da próxima competência são os dias únicos de liberação observados.
- Empresas que constavam na referência anterior, mas não tiveram movimentação, são removidas.
- Empresas novas com movimentação são incluídas.

## Ordem das etapas e segurança da promoção

1. Validar a data de execução e a referência ativa.
2. Descobrir e ler a planilha de movimentações da competência fechada.
3. Definir o corte pela maior data real de liberação e calcular a comparação.
4. Gerar o relatório Excel.
5. Construir a referência da competência seguinte em um arquivo temporário.
6. Ler novamente a candidata e validar competência, empresas, quantidades e dias.
7. Processar as empresas `Menor` no quadro local. A chave empresa normalizada + competência torna a repetição idempotente.
8. Arquivar uma cópia byte a byte da referência anterior.
9. Substituir atomicamente o caminho da referência ativa pela candidata validada.

A referência ativa só é promovida depois das etapas anteriores. Se a criação de tarefas, a validação da candidata ou o arquivamento falhar, o arquivo ativo permanece na versão anterior. O relatório pode já ter sido produzido e algumas tarefas podem já existir; a próxima execução ignora tarefas existentes e pode continuar o fechamento.

Se o processo for repetido depois da promoção, a referência antiga é recuperada do arquivo arquivado. A aplicação valida que a referência ativa ainda corresponde ao resultado reconstruído antes de repetir a promoção. Se a referência ativa tiver sido modificada depois do fechamento, a repetição é interrompida em vez de sobrescrevê-la silenciosamente.

## Limites

O fluxo é local e sequencial. Não há integração com Monday.com, criação de tarefas externas, agendamento automático, coordenação de múltiplas execuções concorrentes ou transação distribuída entre relatório, JSON e Excel. O arquivo arquivado não substitui um backup externo.