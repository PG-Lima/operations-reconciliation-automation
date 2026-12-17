# Regras de negócio

## Chave de reconciliação

A identidade é empresa normalizada + tipo de carga normalizado. A mesma empresa pode ter várias linhas na referência, uma por modalidade. A normalização ignora caixa, acentos e espaços repetidos, preservando o rótulo original no relatório.

## Entrada e consolidação

- São aceitos arquivos `.xls`, `.xlsx` e `.xlsm`; HTML do Excel salvo como `.xls` também é reconhecido.
- São considerados apenas registros com situação `LIBERADO`.
- Empresa/contrato, tipo, quantidade e data de liberação são obrigatórios nas linhas liberadas.
- Linhas de resumo e contratos vazios são ignorados.
- Quantidades, dias, datas e contagem de registros são consolidados por empresa + tipo.
- A data de corte inclui o primeiro dia da competência até o corte, inclusive.

## Seleção da planilha

A seleção prioriza a maior `Data da Liberação` válida na competência solicitada. A data de modificação desempata. Empates remanescentes ou planilhas candidatas inválidas interrompem a seleção de forma conservadora.

## Classificação

Cada linha da referência é comparada somente com movimentos da mesma empresa + tipo. Até o último dia previsto, inclusive, permanece `Aguardando`. Depois do prazo: `Igual` corresponde à quantidade esperada; `Maior` supera a referência; `Menor` possui movimento abaixo da referência; `Não pagou` não possui liberação. Combinações ausentes da referência aparecem em `Novas cargas`.

## Fechamento mensal

A nova referência contém uma linha por combinação que teve liberação. A quantidade consolidada passa a ser a quantidade esperada da próxima competência, e os dias observados passam a ser os dias previstos. A referência antiga é arquivada antes da promoção. Se uma etapa essencial falhar, a referência ativa deve ser preservada.

## Monday opcional

São criados itens apenas para `Menor` e `Não pagou`, com chave empresa + tipo + competência. `Menor` envia a última data de liberação; `Não pagou` deixa a data vazia. Itens antigos sem tipo são ambíguos e podem bloquear novas criações. A integração lê e cria somente no grupo configurado; não atualiza nem exclui itens existentes.

A criação real fica desabilitada por padrão. Habilite somente depois de validar um quadro de demonstração do próprio adotante.
