# Segurança e publicação

Este projeto é um template de referência, não uma aplicação certificada para produção.

## Antes de publicar

Não inclua planilhas reais, nomes de empresas/clientes/contratos/empregados, IDs de boards/groups/columns, tokens, cookies, credenciais, nomes de bibliotecas internas, relatórios, logs, backups, estado local ou capturas de sistemas corporativos. Revise também metadados e nomes de abas dos arquivos.

O `.gitignore` bloqueia dados operacionais comuns, mas não substitui a revisão manual de `git status` e do diff antes de cada commit.

## Credenciais e endpoint

Prefira Windows Credential Manager por meio de `keyring`. A alternativa `MONDAY_API_TOKEN` deve ser injetada por um gerenciador de segredos apropriado. O código valida HTTPS, host e caminho antes de anexar o token e aceita somente `https://api.monday.com/v2`. Nunca imprima tokens em logs, exceções ou relatórios.

## Integração externa

A criação real de itens Monday fica desabilitada por padrão. Use primeiro um quadro de teste seu, IDs próprios, permissões mínimas e dados fictícios. Verifique grupo e colunas antes de permitir gravações. A criação de opções Dropdown ausentes pode alterar a estrutura do quadro.

## Direitos e responsabilidade

A licença MIT que já existe na raiz do repositório é mantida. Cada adotante deve obter autorização para acessar seus dados e confirmar os direitos de publicar código derivado de processos internos. A remoção de nomes e IDs, por si só, não concede autorização de publicação. Também cabe ao adotante validar retenção, backups, recuperação, concorrência, privacidade e regras locais.
