# Relatório técnico para correção e refatoração do ecossistema Autorclone customizado

## Objetivo

Este documento foi elaborado para servir de insumo a um agente de correção/refatoração de código. O foco é: identificar os erros encontrados nos scripts Python fornecidos, mapear a interconexão entre eles, comparar a solução atual com referências consolidadas do ecossistema `rclone` e `AutoRclone`, e propor uma arquitetura-alvo que preserve a lógica de negócio já existente, mas torne o sistema executável, previsível e sustentável. [cite:16][cite:7]

## Escopo analisado

Os arquivos fornecidos foram:

- `autorclone_server_side-3.py`
- `autorclone-2.py`
- `run_cycle-4.py`
- `share_folders-5.py`
- `add_sas_to_group.py`

A estrutura pretendida pelos arquivos sugere um pipeline em quatro camadas: geração/gerência de service accounts, compartilhamento de pastas, execução de cópia com rclone, e orquestração de ciclos automáticos. Essa visão é coerente com a proposta do projeto AutoRclone, que separa geração de SAs, associação a grupos ou drives e execução automatizada de cópias com rotação de contas. [cite:16]

## Referências externas relevantes

### Rclone oficial

A documentação oficial do `rclone` para Google Drive confirma que o backend suporta `service_account_file`, `root_folder_id`, Shared Drives e cópia server-side entre remotes distintos com a opção `--drive-server-side-across-configs`. [cite:7][cite:12]

A mesma documentação também deixa claro que o escopo `drive.file` é restritivo: ele permite ler e modificar apenas arquivos criados pela própria aplicação, não todo o conteúdo já existente no Drive. Para acessar conteúdo arbitrário em pastas existentes, o escopo `drive` tende a ser o caminho correto. [cite:7]

### AutoRclone original

O repositório `xyou365/AutoRclone` organiza o fluxo em scripts com responsabilidades mais claras: geração de SAs, adição a Google Group ou Team Drive e execução do copy/move/sync com rotação automática de service accounts. O projeto também recomenda explicitamente adicionar grupos ou SAs ao source e ao destination antes da execução da cópia. [cite:16]

O README do AutoRclone também deixa evidente que o caso clássico de uso é Shared Drive/Team Drive e que o uso de SAs para copiar para pastas privadas fora de Team Drives não é o cenário preferido. Isso é relevante porque parte da lógica atual tenta operar tanto em origem quanto destino por compartilhamento direto de pastas via API. [cite:16]

### Guias e práticas da comunidade

Guias de comunidade para rclone com service accounts reforçam a prática de usar Google Group para agregar SAs e então compartilhar o grupo com origem e destino, reduzindo operações individuais por conta. Eles também reforçam a necessidade de conceder acesso explícito ao grupo ou às SAs nas pastas ou Shared Drives envolvidos. [cite:10][cite:6]

## Diagnóstico executivo

O estado atual do código aponta dois problemas simultâneos:

1. Há falhas graves de sintaxe e integridade textual nos arquivos fornecidos, com indentações ausentes, parênteses não fechados, dicionários truncados e blocos repetidos ou corrompidos.
2. Mesmo abstraindo os erros de sintaxe, existem inconsistências arquiteturais que fariam o fluxo falhar em tempo de execução, sobretudo em nomes de arquivos, imports, escopos OAuth, contratos de dados e controle de ciclo. [cite:7][cite:16]

Em termos práticos, o projeto hoje não precisa apenas de “conserto de linha”; ele precisa de uma reconstrução orientada por contrato, preservando a lógica útil já existente: gerar ou reaproveitar SAs, registrar manifest, compartilhar origem/destino, executar cópia server-side com rotação, e automatizar repetição enquanto houver contas e trabalho pendente. [cite:12][cite:16]

## Interconexão pretendida entre os scripts

### 1. `autorclone-2.py` como núcleo

Esse arquivo aparenta ser o núcleo do sistema. Ele reúne utilidades de configuração, persistência JSON, helpers de Google Drive, criação de projeto GCP, criação de service accounts, geração de chaves e construção de comando `rclone copy`. Também há indícios de gerenciamento de estado e rotação de contas. Essa função é consistente com o papel exercido pelo AutoRclone original, em que a lógica principal concentra geração de SAs e automação da cópia. [cite:16]

### 2. `share_folders-5.py` como preparação de permissão

Esse script pretende carregar `config.json`, ler `service_accounts/manifest.json`, extrair `source_remote` e `dest_remote`, obter token OAuth do usuário via `gcloud`, testar escopo Drive e compartilhar as pastas com cada SA como `writer`. O conceito é válido e compatível com a exigência do ecossistema Drive/rclone: as SAs precisam ter acesso explícito às localizações com as quais irão operar. [cite:7][cite:10]

### 3. `autorclone_server_side-3.py` como executor de cópia

Esse script pretende iterar sobre as SAs do manifest, criar um `rclone.conf` temporário por SA, usar a mesma SA para `origin` e `dest`, e executar `rclone copy` com `--drive-server-side-across-configs`. Essa estratégia é tecnicamente compatível com a orientação oficial do rclone para cópias server-side entre remotes distintos, desde que a conta autenticada tenha acesso aos dois lados. [cite:12][cite:7]

### 4. `run_cycle-4.py` como orquestrador

Esse script pretende chamar `share_folders.py`, depois `autorclone_server_side.py`, registrar logs e repetir o ciclo até o manifest esvaziar. Como conceito, isso preserva a lógica operacional desejada: preparar acesso, copiar com SAs disponíveis e repetir enquanto houver contas ou trabalho. [cite:16]

### 5. `add_sas_to_group.py` como utilitário auxiliar

Esse script é um utilitário paralelo para adicionar todas as SAs do manifest a um Google Group. Essa abordagem é alinhada ao AutoRclone original e a guias comunitários, que recomendam Google Group para simplificar o compartilhamento massivo. [cite:16][cite:10]

## Erros encontrados por arquivo

## `share_folders-5.py`

### Erros de sintaxe e integridade

Os trechos disponíveis mostram falhas de indentação logo nos primeiros blocos condicionais (`if hasattr(...)`), o que em Python gera `IndentationError` imediatamente. Também há sinais de parênteses abertos sem fechamento em chamadas a `subprocess.run(...)` e na construção de URLs com `url = (`. O mesmo vale para blocos `try`, `with`, `for` e `if`, que aparecem sem indentação adequada no conteúdo disponibilizado. Esses pontos são erros fatais de parsing. [cite:7]

### Erros lógicos

A função `get_token()` tenta primeiro `gcloud auth print-access-token --scopes=https://www.googleapis.com/auth/drive` e depois fallback para `application-default`. Essa ideia é razoável, mas a validação de permissões é baseada em leitura de metadados de uma pasta específica, o que é apenas uma verificação parcial. [cite:7]

### Risco funcional

O script compartilha cada SA individualmente nas pastas de origem e destino. Isso funciona, mas escala pior do que compartilhar um Google Group já contendo as SAs, abordagem recomendada na comunidade AutoRclone/rclone. Em ambientes com muitas contas, isso aumenta o número de chamadas à API e a superfície de falha. [cite:16][cite:10]

### Recomendação

Esse arquivo deve ser preservado conceitualmente, mas reescrito do zero com funções pequenas e testáveis:

- `load_config()`
- `load_manifest()`
- `extract_folder_id()`
- `get_drive_token()`
- `validate_drive_access()`
- `share_folder_with_email()`
- `share_all_accounts()`

Também é recomendável adicionar modo opcional `--via-group` para compartilhar apenas o grupo, em vez de cada SA individualmente, quando houver `google_group_email` configurado. [cite:10][cite:16]

## `run_cycle-4.py`

### Erros de sintaxe

O trecho de `subprocess.Popen(` aparece truncado, sem fechamento explícito antes do loop `for line in proc.stdout:`. Isso é erro de sintaxe. [cite:12]

### Erros de integração

O script chama `share_folders.py` e `autorclone_server_side.py`, mas os nomes reais anexados são `share_folders-5.py` e `autorclone_server_side-3.py`. Se esses nomes também estiverem assim no disco, o processo falhará por `FileNotFoundError` ou invocação incorreta. [cite:16]

### Erros de contrato de ciclo

O critério de continuação é `manifest_is_empty()`. Porém o executor server-side atual pretende apagar `manifest.json` ao final, o que faz o orquestrador encerrar mesmo que o estado real da operação não tenha sido devidamente consolidado. Isso cria um ciclo inconsistente entre “trabalho concluído” e “manifest removido”. [cite:12]

### Recomendação

Esse arquivo deve ser mantido como `orchestrator.py` ou `run_cycle.py`, mas com as seguintes mudanças:

- chamar módulos por nome padronizado;
- usar `subprocess.run(..., check=False)` com captura de retorno padronizada;
- não depender de apagamento de `manifest.json` como semântica de conclusão;
- ler um estado explícito, por exemplo `autorclone_state.json`, contendo `pending_accounts`, `completed_accounts`, `last_exit_reason`, `last_copy_status`. [cite:16]

## `add_sas_to_group.py`

### Erros de sintaxe

A construção do comando `cmd = (` aparece sem fechamento claro antes de `res = run_cmd(cmd)`, o que gera erro sintático. [cite:16]

### Qualidade estrutural

Apesar de simples, esse script está mais próximo de algo reaproveitável, porque a intenção é clara: ler `config.json`, extrair `google_group_email`, carregar `manifest.json` e adicionar cada `email` ao grupo com paralelismo via `ThreadPoolExecutor`. [cite:16]

### Recomendação

O script deve ser mantido, mas encapsulado como utilitário idempotente. A implementação ideal precisa:

- tratar “already exists” como sucesso idempotente;
- limitar concorrência configurável;
- registrar resultados em JSON, não só em stdout;
- permitir `--from-manifest`, `--emails-file` e `--group-email` explícitos. [cite:16]

## `autorclone_server_side-3.py`

### Erros de sintaxe e corrupção textual

Esse arquivo apresenta o pior estado entre os fornecidos. Há duplicação de docstrings, imports e blocos inteiros, sugerindo concatenação acidental ou merge corrompido. Também aparecem construções de string multilinha e comandos `cmd_group = (` ou `conf_content = (` sem fechamento visível no conteúdo recebido. Assim, o arquivo não é confiável como base executável. [cite:16]

### Erros de integração

O arquivo tenta importar `from autorclone import Config, load_json, save_json, ensure_dir`, porém o código principal anexado está em `autorclone-2.py`. Sem um `autorclone.py` real, o import falhará. [cite:16]

### Problemas de estratégia rclone

A ideia de gerar dois remotes temporários (`origin` e `dest`) usando a mesma SA e então chamar `rclone copy origin:{source_folder_id}: dest:{dest_folder_id}: --drive-server-side-across-configs` é válida em princípio, mas o formato do path precisa ser alinhado ao modelo oficial do `rclone`: remotes Google Drive usam `remote:path`, e o acesso por ID de pasta deve preferencialmente ser feito via `root_folder_id` na configuração do remote, não por improviso de sintaxe no caminho. [cite:7][cite:12]

### Problemas de ciclo e cleanup

Apagar o `key_file` da SA logo após cada cópia pode inviabilizar retries, auditoria ou retomada. Apagar o `manifest.json` ao final também destrói o estado de trabalho antes de o orquestrador consolidar resultados. [cite:16]

### Recomendação

Esse arquivo deve ser reconstruído como executor puro de cópia, com este fluxo:

1. Carregar `config.json` e `manifest.json`.
2. Para cada SA pendente, gerar `rclone_temp_<sa>.conf` usando `root_folder_id` em ambos os remotes. [cite:7]
3. Executar `rclone copy` com flags controladas por config, incluindo `--drive-server-side-across-configs`. [cite:12]
4. Classificar resultado: sucesso, quota, permissão, erro transitório, erro fatal.
5. Atualizar `autorclone_state.json` e opcionalmente um `results.jsonl`.
6. Só remover `key_file` se houver política explícita de cleanup pós-sucesso.
7. Nunca apagar `manifest.json`; no máximo marcar itens como processados. [cite:16]

## `autorclone-2.py`

### Estado atual

É o arquivo com maior densidade de lógica útil, mas também apresenta vários trechos truncados, incluindo chamadas `run(...)`, blocos de inicialização e construção de registros parcialmente abertos. Isso indica que o conteúdo recebido não está íntegro, então uma correção pontual linha a linha sobre esse snapshot não é segura. [cite:16]

### Pontos fortes já existentes

Mesmo corrompido, o arquivo contém várias ideias corretas e valiosas para preservar:

- helper de token OAuth com refresh;
- abstração `DriveApiHelper` para adicionar e remover permissões;
- `Config` para leitura centralizada de `config.json`;
- geração de projeto GCP e habilitação de APIs;
- criação e persistência de service accounts em `manifest.json`;
- escrita de configuração temporária do `rclone` por SA;
- construção de comando `rclone copy` com `transfers`, `checkers`, `tpslimit`, `max-transfer`, `--fast-list` e outros parâmetros. [cite:7][cite:16]

### Problema importante de escopo

Há sinal de concessão do papel `roles/drive.file` para a SA. Porém, conforme a documentação do rclone, o escopo `drive.file` limita acesso a arquivos criados pela própria aplicação e não é suficiente para enxergar toda uma pasta preexistente compartilhada, exceto em cenários muito controlados. Para a lógica desejada — operar sobre origem e destino compartilhados — o modelo de acesso precisa ser revisto para escopo `drive` e permissões explícitas de pasta/drive. [cite:7]

### Recomendação

`autorclone-2.py` deve virar o módulo canônico `autorclone_core.py` ou `autorclone.py`, contendo apenas bibliotecas internas e sem lógica de CLI misturada com execução. A separação recomendada é:

- `autorclone_core/config.py`
- `autorclone_core/state.py`
- `autorclone_core/drive_api.py`
- `autorclone_core/gcloud.py`
- `autorclone_core/manifest.py`
- `autorclone_core/rclone_builder.py`
- `autorclone_core/sa_manager.py`
- `autorclone_core/copy_runner.py`

## Comparação com AutoRclone e como adaptar sem perder sua lógica

## O que deve ser herdado do AutoRclone

O AutoRclone original traz três ideias centrais que continuam boas:

- separar geração de SAs da execução de cópia;
- usar Google Group ou associação prévia ao drive para reduzir atrito operacional;
- tratar rotação de contas como mecanismo de continuidade da operação. [cite:16]

Esses princípios combinam com sua lógica atual e devem ser preservados.

## O que não deve ser copiado cegamente

O projeto original está desatualizado, com último commit listado há cerca de sete anos no repositório principal. Portanto, ele serve melhor como referência de arquitetura e fluxo do que como base literal de código. [cite:16]

Além disso, a própria documentação do rclone evoluiu bastante e hoje cobre com mais clareza recursos como `root_folder_id`, `service_account_file`, `--drive-server-side-across-configs`, `--fast-list` e flags para shortcuts e Google Docs, que devem prevalecer sobre hacks antigos do ecossistema AutoRclone/gclone. [cite:7][cite:12]

## O que preservar da sua lógica

Os seus códigos já embutem requisitos específicos que merecem ser mantidos:

- operar com `config.json` declarativo;
- manter manifest em JSON com `index`, `project_id`, `name`, `email`, `key_file`;
- compartilhar origem e destino programaticamente;
- rodar cópia server-side por SA individual;
- manter orquestração cíclica e logs centralizados;
- suportar geração automática adicional de SAs quando necessário. [cite:16]

A solução ideal, portanto, não é “trocar tudo por AutoRclone”, e sim reimplementar sua solução com padrões mais estáveis do rclone e a decomposição funcional do AutoRclone. [cite:7][cite:16]

## Revisão do uso de rclone no seu código

## Problemas atuais no uso de rclone

### 1. Uso misto de sintaxe de caminho e `root_folder_id`

Seu código tenta converter strings como `remote:{folder_id}` para formatos derivados em tempo de execução. A documentação oficial mostra que `root_folder_id` é a forma adequada de restringir o remote a uma pasta raiz específica. Isso é mais robusto do que embutir IDs em caminhos improvisados. [cite:7]

### 2. Escopo inadequado potencial

Se o remote ou a autenticação das SAs estiver usando lógica equivalente a `drive.file`, haverá visibilidade limitada. Para a operação pretendida, o conjunto correto é: permissão explícita na origem/destino e remote com acesso Drive adequado. [cite:7]

### 3. Falta de classificação de erros do rclone

O sistema atual parece testar apenas `returncode != 0` e alguns textos associados a quota. O executor deveria classificar ao menos:

- quota/upload limit;
- permission denied / file not found;
- invalid service account;
- configuração inválida do remote;
- erro transitório de rede/API;
- sucesso parcial versus sucesso total. [cite:7][cite:12]

### 4. Falta de validação prévia

Antes do `copy`, a solução deveria validar os dois lados com algo como `rclone lsd` ou `rclone size`, prática sugerida inclusive pelo README do AutoRclone para confirmar leitura de source e destination. [cite:16]

## Uso recomendado de rclone na nova implementação

### Estrutura recomendada de remotes temporários

Cada SA deve gerar um `rclone.conf` temporário com dois blocos, um para origem e outro para destino, ambos com:

- `type = drive`
- `scope = drive`
- `service_account_file = ...`
- `root_folder_id = <id da pasta>`
- opcionalmente `team_drive = <id>` quando o alvo for Shared Drive real. [cite:7]

### Comando recomendado base

```bash
rclone copy src_sa: dst_sa: \
  --config /caminho/rclone_temp.conf \
  --drive-server-side-across-configs \
  --fast-list \
  --checkers 8 \
  --transfers 4 \
  --tpslimit 3 \
  --log-file logs/sa_x.log \
  --log-level INFO
```

Esse padrão está alinhado ao mecanismo documentado pelo rclone para cópia server-side entre remotes configurados separadamente. [cite:12][cite:7]

### Flags opcionais úteis

Dependendo do cenário, considerar:

- `--drive-stop-on-upload-limit` para cortar ao bater cota;
- `--disable ListR` ou equivalente quando houver problemas de listagem em casos específicos, como citado pelo AutoRclone em fontes públicas antigas;
- `--drive-skip-shortcuts` ou `--drive-copy-shortcut-content` quando houver recursão ou necessidade de copiar o conteúdo real de atalhos; [cite:16][cite:7]
- `--drive-show-all-gdocs` quando houver Google Forms/Docs não exportáveis e o objetivo for cópia server-side desses objetos. [cite:7]

## Gclone e outros forks: como usar como referência sem criar dependência ruim

Há histórico na comunidade de forks como `gclone` para lidar com cenários pesados de Google Drive e service accounts, inclusive em discussões do fórum rclone e issues antigas. Contudo, esses forks existem em um espaço menos estável do que o rclone oficial e frequentemente nascem para contornar limites ou agregar patches específicos não incorporados ao upstream. [cite:8][cite:20]

Para este projeto, a melhor abordagem não é depender diretamente de `gclone`, mas extrair ideias arquiteturais:

- rotação explícita de service accounts;
- execução orientada por lotes;
- classificação de erro por stderr/log;
- possibilidade de retomada a partir do último índice processado. [cite:8][cite:20]

O backend e a CLI devem continuar centrados no `rclone` oficial sempre que possível, porque a documentação, o comportamento esperado e a manutenção são mais previsíveis. [cite:7]

## Arquitetura-alvo recomendada

## Módulos

### 1. `autorclone_core.py` ou pacote `autorclone_core/`

Responsabilidades:

- leitura de config;
- leitura e escrita de state;
- leitura e escrita de manifest;
- helpers de gcloud;
- helpers de Drive API;
- geração de remotes rclone;
- classificação de erros. [cite:7]

### 2. `generate_sas.py`

Responsabilidades:

- criar projeto opcionalmente;
- habilitar APIs;
- criar SAs;
- gerar chaves JSON;
- registrar manifest;
- opcionalmente adicionar SAs ao grupo. [cite:16]

### 3. `share_access.py`

Responsabilidades:

- compartilhar origem/destino com grupo ou com SAs individuais;
- validar acesso antes da cópia;
- gravar relatório de permissões. [cite:10][cite:7]

### 4. `copy_server_side.py`

Responsabilidades:

- consumir contas pendentes;
- gerar `rclone.conf` temporário por SA;
- executar `rclone copy`;
- interpretar retorno;
- marcar status por conta. [cite:12][cite:7]

### 5. `run_cycle.py`

Responsabilidades:

- chamar `share_access.py`;
- chamar `copy_server_side.py`;
- decidir repetição por estado explícito;
- consolidar logs e encerrar com código coerente.

## Contratos de dados recomendados

### `config.json`

Campos mínimos recomendados:

```json
{
  "source_remote": "gsrc:{FOLDER_ID}",
  "dest_remote": "gdst:{FOLDER_ID}",
  "service_accounts_dir": "service_accounts",
  "log_dir": "logs",
  "google_group_email": "grupo@dominio.com",
  "use_google_group": true,
  "transfers": 4,
  "checkers": 8,
  "tpslimit": 3,
  "max_transfer_per_sa": "15G",
  "dry_run": false,
  "stop_on_upload_limit": true,
  "ignore_existing": true,
  "extra_flags": []
}
```

### `manifest.json`

```json
[
  {
    "index": 1,
    "project_id": "autorclone-prj-xxxx",
    "name": "autorclone-sa-001",
    "email": "autorclone-sa-001@project.iam.gserviceaccount.com",
    "key_file": "service_accounts/autorclone-sa-001.json",
    "status": "pending"
  }
]
```

### `autorclone_state.json`

```json
{
  "current_project_id": "autorclone-prj-xxxx",
  "last_index": 0,
  "pending": 100,
  "success": 0,
  "failed": 0,
  "last_exit_reason": null,
  "last_copy_status": null
}
```

## Correções específicas que o agente deve implementar

## Prioridade 1 — tornar o projeto parseável e executável

- Renomear arquivos para nomes estáveis sem sufixos numéricos temporários.
- Reescrever integralmente a indentação Python.
- Fechar todos os parênteses, colchetes, dicionários e strings multilinha.
- Remover duplicações acidentais de conteúdo em `autorclone_server_side-3.py`.
- Corrigir imports para um módulo central real, por exemplo `autorclone_core.py` ou pacote equivalente. [cite:16]

## Prioridade 2 — alinhar com o rclone oficial

- Substituir hacks de path por `root_folder_id` nos remotes temporários. [cite:7]
- Garantir uso de `scope = drive` para operações que exigem visibilidade ampla. [cite:7]
- Adicionar `--drive-server-side-across-configs` no executor, ou configurar `server_side_across_configs = true` em ambos os remotes temporários. [cite:12]
- Fazer verificação prévia com `rclone lsd` ou `rclone size` em source e destination. [cite:16]

## Prioridade 3 — corrigir contrato operacional

- `manifest.json` não deve ser apagado ao final; apenas atualizado. [cite:16]
- `key_file` não deve ser apagado automaticamente sem política configurável.
- `run_cycle.py` deve decidir repetição por estado explícito, não pela mera existência física do manifest.
- `add_sas_to_group.py` e `share_access.py` devem ser idempotentes.

## Prioridade 4 — incorporar melhorias inspiradas em AutoRclone/gclone

- rotação por conta com persistência de índice atual; [cite:16][cite:8]
- classificação semântica de falhas por stderr/log do rclone; [cite:12]
- suporte opcional a compartilhamento por grupo em vez de compartilhamento individual massivo; [cite:10][cite:16]
- retomada segura após interrupção de processo;
- logs estruturados por SA e por ciclo.

## Fluxo operacional recomendado

1. Validar `config.json` e pastas de trabalho.
2. Carregar ou gerar service accounts.
3. Atualizar `manifest.json` com status `pending`.
4. Se `use_google_group=true`, garantir presença das SAs no grupo; caso contrário, seguir para compartilhamento individual. [cite:10][cite:16]
5. Compartilhar origem e destino com grupo ou SAs. [cite:10][cite:7]
6. Validar acesso com `rclone lsd`/`size`. [cite:16]
7. Executar `rclone copy` server-side por SA, registrando resultado por conta. [cite:12]
8. Ao detectar quota/limite, trocar de SA e continuar. [cite:8][cite:16]
9. Ao fim do ciclo, consolidar estado e decidir se há pendências reais.
10. Só então iniciar novo ciclo ou encerrar.

## Antipadrões a evitar na correção

- Não usar `drive.file` para um caso que depende de leitura ampla em pastas já existentes. [cite:7]
- Não apagar `manifest.json` para sinalizar fim do trabalho.
- Não mesclar geração de SAs, compartilhamento, cópia e orquestração em um único arquivo gigante.
- Não depender de nomes físicos inconsistentes entre arquivos e imports.
- Não usar parsing frágil de strings de remote quando o próprio rclone fornece suporte a `root_folder_id`. [cite:7]

## Checklist para o agente implementador

### Estrutura

- [ ] Criar módulo central reutilizável (`autorclone_core.py` ou pacote).
- [ ] Padronizar nomes dos scripts finais.
- [ ] Extrair lógica comum de config, JSON, gcloud, Drive API e rclone.

### Sintaxe

- [ ] Corrigir toda a indentação dos 5 arquivos.
- [ ] Fechar todas as estruturas abertas.
- [ ] Eliminar blocos duplicados e texto corrompido.

### Integração

- [ ] Corrigir imports.
- [ ] Corrigir nomes dos scripts chamados por subprocesso.
- [ ] Garantir presença e contrato estável de `config.json`, `manifest.json` e `autorclone_state.json`.

### Rclone

- [ ] Usar `root_folder_id` nos remotes temporários. [cite:7]
- [ ] Usar `--drive-server-side-across-configs` na cópia. [cite:12]
- [ ] Adicionar pré-validação com `lsd`/`size`. [cite:16]
- [ ] Tratar shortcuts, Google Docs e quota de forma explícita quando necessário. [cite:7]

### Operação

- [ ] Tornar `add_sas_to_group.py` idempotente.
- [ ] Tornar `share_access.py` idempotente.
- [ ] Não deletar manifest automaticamente.
- [ ] Não deletar key files por padrão.
- [ ] Persistir progresso por SA.

## Conclusão técnica

A base fornecida contém lógica de negócio útil e relativamente bem definida, mas o material atual está corrompido o suficiente para exigir reimplementação controlada, não apenas patch pontual. A referência mais segura para reconstrução é combinar a arquitetura operacional do AutoRclone com o comportamento oficialmente documentado do `rclone` para Google Drive, especialmente `service_account_file`, `root_folder_id`, Shared Drives e `--drive-server-side-across-configs`. [cite:16][cite:7][cite:12]

A recomendação final é reconstruir o projeto em módulos pequenos, preservar o seu contrato de configuração e manifesto, substituir compartilhamento individual por grupo quando possível, usar o `rclone` oficial como backend primário, e incorporar do ecossistema AutoRclone/gclone apenas os padrões de rotação, retomada e classificação de falhas. [cite:10][cite:8][cite:20]
