# Garantia de Qualidade — Automação de Conciliação Operacional

Este documento descreve como a qualidade é verificada localmente e na integração contínua. A estratégia combina testes unitários, testes de integração, cobertura de código e análise estática.

## Objetivos

- Verificar as regras de domínio e os contratos das planilhas.
- Detectar regressões na leitura, descoberta, consolidação, comparação, geração de relatórios e fechamento mensal.
- Validar o fluxo de conciliação ponta a ponta com arquivos Excel sintéticos.
- Exigir cobertura de statements e branches conforme a configuração do projeto.
- Aplicar regras de análise estática com Ruff.

## Organização dos testes

Os testes estão separados em duas camadas:

- **Unitários — tests/unit/:** verificam regras e componentes isolados, incluindo normalização, consolidação, comparação, leitura Excel, descoberta, geração de relatórios, geração de referência mensal, escrita de referência Excel, orquestração da aplicação, fechamento mensal, simulador local do quadro e parsing/execução da CLI.
- **Integração — tests/integration/:** verificam fluxos que conectam componentes reais. Incluem a passagem de Excel para comparação e o fluxo completo de arquivos de entrada até o relatório final.

Os testes do quadro local verificam persistência JSON, validação do estado, gravação atômica e deduplicação. Os testes de fechamento verificam elegibilidade, corte por data real, construção e gravação da nova referência, arquivamento, promoção, falhas parciais e repetição após a promoção. O teste test_monthly_close_integration.py executa o fechamento com planilhas sintéticas e verifica a referência ativa, a cópia arquivada e a ausência de tarefas duplicadas em uma segunda execução. Os testes da CLI cobrem os subcomandos reconcile e close-month.

## Executar localmente

Instale as dependências de desenvolvimento:

```bash
python -m pip install -e ".[dev]"
```

Execute a suíte completa com cobertura:

```bash
python -m pytest tests -v --cov=operations_reconciliation --cov-report=term-missing --cov-fail-under=100
```

Execute apenas os testes unitários:

```bash
python -m pytest tests/unit -v
```

Execute apenas os testes de integração:

```bash
python -m pytest tests/integration -v
```

Execute o teste ponta a ponta da conciliação:

```bash
python -m pytest tests/integration/test_application_workflow_integration.py -v
```

Execute o teste ponta a ponta do fechamento mensal:

```bash
python -m pytest tests/integration/test_monthly_close_integration.py -v
```

Execute Ruff:

```bash
python -m ruff check src tests
```

## Cobertura de código

A configuração em pyproject.toml habilita a medição de branches e limita a análise ao pacote operations_reconciliation.

A meta configurada é de 100% de cobertura. A execução de pytest-cov utiliza --cov-fail-under=100 para que uma cobertura inferior à meta faça o comando falhar.

Cobertura de statements indica quais instruções foram executadas pelos testes. Cobertura de branches indica se os caminhos de decisão medidos foram exercitados. As duas métricas ajudam a encontrar lacunas, mas não provam ausência de defeitos, qualidade de todos os casos de teste ou adequação para produção.

Ao adicionar uma nova condição, exceção ou caminho alternativo, inclua testes que exercitem tanto o comportamento esperado quanto as rejeições relevantes.

## Análise estática com Ruff

O Ruff é configurado em pyproject.toml com comprimento máximo de linha de 100 caracteres, alvo Python 3.13 e as famílias de regras E4, E7, E9, F, I, B e UP.

Execute:

```bash
python -m ruff check src tests
```

A configuração atual executa a verificação de lint. O workflow de CI não executa ruff format nem uma etapa separada de verificação de formatação.

## Integração contínua

O workflow .github/workflows/ci.yml executa em:

- Pushes para a branch main.
- Pull requests direcionados à branch main.

A matriz combina Python 3.13 e 3.14 com Ubuntu, Windows e macOS, totalizando seis ambientes. Cada ambiente instala o projeto com as dependências de desenvolvimento, executa a suíte com meta de cobertura de statements e branches de 100% e executa Ruff.

O workflow limita as permissões do token a contents: read e utiliza concorrência para cancelar uma execução anterior do mesmo grupo quando uma nova execução é iniciada.

A CI atual verifica testes e lint. Ela não executa análise estática de tipos, auditoria automatizada de dependências, varredura de segredos, análise dinâmica, build de pacote ou validação automatizada de links e documentação.

## Fluxo recomendado para pull requests

1. Crie uma branch de trabalho a partir da main atualizada.
2. Implemente a alteração e seus testes.
3. Execute os testes unitários e de integração localmente.
4. Execute a suíte completa com cobertura e Ruff.
5. Revise os diffs e confirme que apenas arquivos intencionais foram alterados.
6. Abra o pull request e aguarde a CI.
7. Corrija falhas e execute novamente as verificações antes do merge.

Não reduza a meta de cobertura apenas para fazer uma alteração passar. Se uma regra de cobertura precisar mudar, documente a justificativa e o impacto.

## Interpretar resultados

- **Testes aprovados:** os casos automatizados executados passaram; isso não garante que todos os cenários possíveis foram cobertos.
- **Cobertura abaixo de 100%:** identifique statements ou branches não exercitados e avalie testes adicionais.
- **Falha no Ruff:** corrija os problemas de lint antes do merge.
- **Falha na CI:** consulte o log do job, reproduza o comando localmente e corrija a causa, não apenas o sintoma.

Uma CI verde é uma condição importante para integração, mas não substitui revisão de código, revisão das regras de negócio ou avaliação de segurança.

## Limites da estratégia atual

A estratégia atual não inclui testes de desempenho, testes de carga, testes em todas as versões de Python ou sistemas operacionais, análise estática de tipos, auditoria de vulnerabilidades ou validação automatizada de documentação. A matriz cobre especificamente Python 3.13 e 3.14 em Ubuntu, Windows e macOS; versões e ambientes fora dessa matriz não são validados pela CI.

## Referências internas

- [Arquitetura](architecture.md)
- [Regras de Negócio](business-rules.md)
- [Guia de aprendizagem](learning-guide.md)
- [Segurança](security.md)
