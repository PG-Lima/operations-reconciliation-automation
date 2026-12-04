# Arquitetura — Automação de Conciliação Operacional

O projeto é uma aplicação Python independente, organizada em camadas, para conciliar movimentações operacionais com uma referência de programação. O script original é utilizado apenas como referência comportamental. Caminhos internos, planilhas corporativas, credenciais, identificadores de quadros e configurações de serviços externos não fazem parte desta implementação pública.

## Visão geral

A execução local é coordenada por `application/reconciliation.py`, por meio da função `run_reconciliation()`. Ela recebe os diretórios das planilhas de movimentação e referência, a competência, a data de corte e o caminho do relatório de saída. A data de avaliação é opcional.

O fluxo atual segue estas etapas:

1. Validar a relação entre a competência, a data de corte e a data de avaliação.
2. Descobrir as planilhas de movimentação e referência correspondentes.
3. Ler e validar os dados dos arquivos selecionados.
4. Consolidar as movimentações liberadas.
5. Comparar os resultados com a referência e aplicar as classificações do domínio.
6. Gerar o relatório Excel no destino informado.
7. Retornar um `ReconciliationResult` com os caminhos dos arquivos selecionados, o resultado da comparação e o caminho do relatório.

## Camadas da aplicação

- **Domínio (`domain/`):** modelos tipados e imutáveis que representam os dados e resultados da conciliação.
- **Serviços (`services/`):** regras de normalização, consolidação de movimentações, comparação e seleção de empresas `Menor` para tarefas simuladas. As regras não dependem de arquivos Excel ou serviços externos.
- **Adaptadores (`adapters/`):** leitura e validação das planilhas Excel, descoberta de arquivos locais, geração do relatório Excel e persistência do quadro de tarefas simulado.
- **Aplicação (`application/`):** coordena a conciliação individual e o fechamento mensal com arquivamento e promoção controlada da referência.
- **CLI (`cli.py`):** interpreta os argumentos do terminal, valida o formato das datas e chama a função de aplicação sem duplicar regras de negócio.

## Adaptador de entrada Excel

O módulo `adapters/excel_reader.py` converte os arquivos de origem em modelos tipados do domínio.

O leitor de movimentações aceita arquivos `.xls`, `.xlsx` e `.xlsm`. Também reconhece exportações HTML do Excel identificadas pelo conteúdo, mesmo quando salvas com a extensão `.xls`.

O leitor da referência espera a planilha `Referencia_Principal` e utiliza a linha 5 como cabeçalho por padrão. Os cabeçalhos são identificados por nomes normalizados ou pelos prefixos definidos no contrato de dados.

A camada de domínio não depende do Pandas e não precisa conhecer nomes de arquivos, abas ou detalhes de apresentação das planilhas.

## Adaptador de saída do relatório Excel

O módulo `adapters/excel_report.py` transforma um `ComparisonReport` já calculado em um arquivo `.xlsx` no caminho local informado pelo chamador.

O relatório contém sete planilhas: `Resumo`, `Aguardando`, `Menor`, `Igual`, `Maior`, `Não pagou` e `Novas empresas`.

O adaptador cria o diretório de destino quando necessário. Ele não recalcula classificações, não altera as planilhas de entrada e não acessa serviços externos.

## Descoberta de arquivos Excel

O módulo `adapters/file_discovery.py` procura arquivos somente no diretório local informado, sem percorrer subpastas.

Arquivos ocultos, arquivos temporários do Excel, arquivos vazios e extensões não suportadas são ignorados. Uma planilha candidata não vazia que falhar na validação interrompe a descoberta e informa o nome do arquivo.

Para as movimentações, são considerados os registros liberados cuja data de liberação pertence à competência solicitada. A seleção prioriza a maior data de liberação; a data de modificação do arquivo é utilizada apenas como critério de desempate. Se os critérios continuarem empatados, a descoberta falha por ambiguidade.

Para a referência, a competência extraída do cabeçalho deve corresponder à competência solicitada, e deve existir exatamente um arquivo correspondente.

A descoberta recebe caminhos locais e datas explicitamente informados. Não pesquisa OneDrive, SharePoint ou outros serviços remotos, e não move, renomeia ou modifica arquivos.

## Orquestração de uma execução

A função `run_reconciliation()` coordena o fluxo descrito nesta documentação. A data de avaliação, quando omitida, assume o valor da data de corte.

A aplicação rejeita:
- Uma data de corte cuja competência não corresponda à competência solicitada.
- Uma data de avaliação anterior à data de corte.
- Um caminho de saída que sobrescreveria uma das planilhas de entrada.

Ao concluir, a função retorna um `ReconciliationResult` com as planilhas selecionadas, o relatório de comparação e o caminho do arquivo de saída.

## Interface de linha de comando

O entry point `operations-reconciliation` disponibiliza os subcomandos `reconcile` e `close-month`. O primeiro chama `run_reconciliation()` para uma competência explicitamente informada. O segundo chama `run_monthly_close()` para fechar o mês anterior à data de execução, usando um caminho explícito para a referência ativa, a pasta de arquivamento, a pasta dos relatórios e o JSON do quadro local.

A CLI valida os formatos de data e delega o processamento às funções de aplicação. Ela não implementa regras de negócio, leitura ou gravação de planilhas. O código de saída é `0` em caso de sucesso, `1` para falhas de execução e `2` para argumentos inválidos tratados pelo argparse. A CLI não instala um agendador do sistema operacional; o comando precisa ser executado na data elegível ou depois dela.

## Simulação local do quadro de tarefas

O adaptador `adapters/local_task_board.py` persiste o quadro simulado em um arquivo JSON local. Cada tarefa visível possui somente o título; a identidade interna é armazenada com a empresa normalizada e a competência para permitir deduplicação em reexecuções.

O serviço `services/task_creation.py` seleciona exclusivamente linhas com classificação `Menor` e constrói o título `Empresa - YYYY-MM`. A aplicação executa essa etapa somente quando `task_board_path` é fornecido. O arquivo é validado antes de ser atualizado, e a gravação utiliza arquivo temporário e substituição atômica. O simulador destina-se a execuções sequenciais locais; não oferece coordenação entre escritores concorrentes.

O relatório Excel é gravado antes da simulação do quadro. Portanto, uma falha ao ler ou atualizar o arquivo JSON pode encerrar a execução com erro, embora o relatório já tenha sido produzido.

## Fechamento mensal com prévia e aplicação explícita

A função `application/monthly_close.py` coordena o fechamento da competência anterior à data de execução. O comando só fica elegível na primeira segunda-feira do mês seguinte ou depois dela.

**A prévia é o comportamento padrão.** Ela calcula a conciliação e grava no diretório de saída:

- `reconciliation_YYYY-MM.xlsx`: relatório da competência fechada.
- `reference_candidate_YYYY-MM.xlsx`: referência proposta para a competência seguinte.
- `monthly_close_preview_YYYY-MM.json`: manifesto com a competência, a data de execução e hashes SHA-256 da referência de origem, da planilha de movimentações, do relatório e da candidata.

A prévia calcula as tarefas elegíveis em memória. Não lê nem grava o quadro JSON persistente, não cria o arquivo de arquivamento e não substitui a referência ativa.

Para aplicar a prévia revisada, a CLI exige simultaneamente `--apply` e `--confirm-promotion YYYY-MM`, com a competência exata que está sendo fechada. A aplicação deve reutilizar a mesma data `--as-of`, os mesmos arquivos de entrada e os mesmos caminhos usados na prévia. Os hashes e a competência/data registrados no manifesto são verificados; alterações nos arquivos revisados ou nas entradas bloqueiam a aplicação. Para produzir uma nova prévia depois de alterar entradas, relatório ou candidata, use um diretório de saída limpo.

Os diretórios de movimentações, referência ativa, arquivamento, quadro de tarefas e saída devem ser separados e não podem ser aninhados uns nos outros. Essa regra evita que relatórios, manifestos ou cópias arquivadas sobrescrevam entradas e estado persistente.

Na aplicação explícita, a aplicação valida primeiro o estado do quadro JSON, arquiva uma cópia byte a byte da referência anterior, persiste as tarefas simuladas e, por último, promove a candidata validada com substituição atômica. Se a promoção falhar depois da gravação de tarefas, uma nova tentativa pode reutilizar o arquivo arquivado e ignorar tarefas já existentes. A referência ativa só muda na etapa de promoção.

O fluxo permanece local e sequencial. Não há coordenação entre fechamentos concorrentes nem uma transação distribuída entre arquivo JSON, relatório, arquivamento e referência ativa. Uma falha pode deixar artefatos da prévia ou tarefas persistidas antes da promoção; a repetição idempotente existe para permitir recuperação, mas não substitui backup e revisão humana.

## Limites da implementação atual

A execução é local e depende dos caminhos fornecidos pelo chamador. O projeto não realiza autenticação em serviços remotos, não acessa diretamente ambientes Microsoft 365 ou Monday.com e não cria tarefas em quadros externos. A simulação local não substitui uma integração real.

A aplicação não instala nem executa automaticamente um agendador. O operador deve executar `close-month` na primeira segunda-feira do mês ou depois dela.

As planilhas de origem são utilizadas para leitura e não devem ser modificadas pelo fluxo de conciliação. A geração do relatório ocorre em um caminho de saída separado, e a aplicação impede que esse caminho sobrescreva os arquivos de entrada selecionados.

## Próximas etapas planejadas

O agendamento automático pelo sistema operacional e qualquer integração real com serviços remotos permanecem fora do escopo desta etapa. O processo de fechamento está disponível como comando local manual.

## Garantias e limites do fechamento

A aplicação valida a referência candidata antes da promoção, mantém uma cópia arquivada da versão anterior e usa substituição atômica para atualizar o caminho ativo. Uma repetição pode recuperar uma promoção concluída ou continuar depois de falhas anteriores sem duplicar tarefas.

Essas garantias se aplicam ao fluxo local sequencial. Não há coordenação entre execuções concorrentes, transação distribuída entre o relatório, o quadro JSON e o arquivo Excel, nem backup fora da pasta de arquivamento configurada.