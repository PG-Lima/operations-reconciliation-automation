# Arquitetura e configuração

## Componentes

- `src/robo_comparacao.py`: ponto de entrada, regras de negócio e orquestração.
- `tests/`: testes automatizados com dados sintéticos e chamadas Monday simuladas.
- `.env`: configuração local do adotante, ignorada pelo Git.
- `dados/`, `logs/`, `controle/` e `relatorios/`: estado operacional local, ignorado pelo Git.

## Fontes e destinos

O robô procura as raízes OneDrive conhecidas do usuário e localiza a biblioteca configurada por `SHARED_FOLDER_NAME`. Dentro dela, `Planilhas/` contém as planilhas de movimento. Os relatórios são gravados em `REPORT_FOLDER_NAME/<ano>/` na mesma biblioteca sincronizada. A referência ativa é indicada por `REFERENCE_WORKBOOK_PATH`; caminhos relativos são resolvidos a partir da raiz do projeto.

## Fluxo principal

A planilha da competência é selecionada pela maior `Data da Liberação` válida nos registros `LIBERADO`; a data de modificação desempata. Os registros são consolidados por empresa + tipo de carga, comparados com a referência, classificados e exportados para Excel.

O fechamento mensal ocorre no dia 1 do mês; se cair em domingo, passa para segunda-feira, dia 2. Uma execução posterior tenta recuperar o fechamento pendente. A referência anterior é arquivada antes da promoção da nova versão.

## Monday opcional

Os IDs de board, group e columns pertencem ao workspace do adotante e ficam em variáveis de ambiente. O token é obtido preferencialmente do Windows Credential Manager. A criação real fica desativada por padrão. O código valida o host, o caminho e HTTPS antes de anexar o token, aceitando somente `https://api.monday.com/v2`.

## Limites

O projeto usa pastas sincronizadas localmente; não implementa autenticação Microsoft 365 por API. Execução sequencial, agendamento do sistema operacional, backups, permissões e coordenação entre máquinas são responsabilidades externas.
