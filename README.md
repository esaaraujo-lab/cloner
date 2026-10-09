# AUTORCLONE — Documentação Completa

Copia pastas do Google Drive com rotação automática de Service Accounts (SAs) e criação automática de novos projetos GCP quando necessário. Totalmente autônomo: não exige intervenção manual após o início.

---

## Arquivos do Projeto
| Arquivo | Descrição |
|---|---|
| `autorclone.py` | Script principal (toda a lógica) |
| `autorclone.sh` | Atalho Bash para execução |
| `config.json` | Configuração central |
| `autorclone_state.json` | Estado persistente (gerado automaticamente) |
| `service_accounts/manifest.json` | Registro de todas as SAs criadas |
| `logs/` | Logs individuais por SA |

---

## Requisitos
- Python 3.10+
- [`gcloud` CLI](https://cloud.google.com/sdk/docs/install) instalado e autenticado
- [`rclone`](https://rclone.org/downloads/) instalado
- Uma conta Google com acesso ao Google Cloud Console

---

## Configuração (`config.json`)

### Campos obrigatórios
| Campo | Descrição |
|---|---|
| `gcp_project_id` | ID do primeiro projeto GCP (usado apenas na 1ª vez) |
| `origin_client_id` | Client ID OAuth2 da conta de **origem** |
| `origin_client_secret` | Client Secret OAuth2 da conta de **origem** |
| `origin_token_json` | Token JSON completo da conta de **origem** |
| `dest_client_id` | Client ID OAuth2 da conta de **destino** |
| `dest_client_secret` | Client Secret OAuth2 da conta de **destino** |
| `dest_token_json` | Token JSON completo da conta de **destino** |

> O `token_json` deve ser obtido via `rclone config` e tem o formato:
> `{"access_token":"...","refresh_token":"...","expiry":"..."}`

### Pastas configuradas
- **Origem:** `https://drive.google.com/drive/folders/1lZo5wBhqC44yEySqX6rjyzBuJEEvGPs7`
- **Destino:** `https://drive.google.com/drive/folders/1eEjrGMeKIHEg7o3leMnPqVvH__XCdqZa`

### Parâmetros de comportamento
| Campo | Padrão | Descrição |
|---|---|---|
| `sa_count` | `100` | SAs por projeto GCP |
| `max_transfer_per_sa` | `"15G"` | Limite de dados por SA antes de rotacionar |
| `auto_generate_sas` | `true` | Criar novo projeto e SAs ao esgotar automaticamente |
| `dry_run` | `false` | `true` para simular sem transferir dados |

---

## Como funciona o fluxo completo

```
Início
  │
  ▼
Lê state.json → já tinha SAs? ──NÃO──► Cria Projeto GCP (autorclone-prj-xxxxxxxx)
  │                                     └─► Ativa APIs (Drive + IAM)
  │                                     └─► Aguarda 120s (propagação)
  │                                     └─► Para cada uma das 100 SAs:
  │                                           ├─► Cria a SA no projeto
  │                                           ├─► Baixa a chave JSON
  │                                           ├─► [SHARE-SRC] Adiciona SA como editor na ORIGEM
  │                                           │   (usa token da conta pessoal via Drive API)
  │                                           └─► [SHARE-DST] Adiciona SA como editor no DESTINO
  │                                               (usa token da conta Gmail via Drive API)
  ▼ SIM (SAs já existem)
Pega próxima SA da fila
  │
  ▼
rclone copy --max-transfer=15G --drive-service-account-file=SA.json
  │         (SA autentica tanto na leitura da origem quanto na escrita do destino)
  │
  ├── Cópia concluída (código 0) ──────► [DONE] Script termina
  │
  ├── Limite de 15GB / quota ──────────► [ROTATE] Próxima SA na fila
  │
  └── Erro real (permissão, rede...) ──► [STOP] Para e mostra o log
  
Quando as 100 SAs esgotarem:
  │
  ▼
Cria novo Projeto GCP → ativa APIs → aguarda 120s → cria +100 SAs
(com compartilhamento automático nas pastas de origem e destino)
  │
  ▼
Continua do ponto onde parou ♻️
```

---

## Passo a Passo para Iniciar

### 1. Obter os tokens OAuth2
Use o `rclone config` para autenticar as duas contas (origem e destino) e copie os tokens gerados para os campos `origin_token_json` e `dest_token_json` no `config.json`.

### 2. Preencher o `config.json`
Edite pelo menos:
- `gcp_project_id` — ID do seu projeto GCP inicial
- `origin_client_id` / `origin_client_secret` — Credenciais OAuth2 da conta de origem
- `dest_client_id` / `dest_client_secret` — Credenciais OAuth2 da conta de destino
- `origin_token_json` — Token da conta de origem
- `dest_token_json` — Token da conta de destino

### 3. Gerar o `rclone.conf`
```bash
python3 autorclone.py build-rclone-config --config config.json --output rclone.conf.template
```
Copie o conteúdo gerado para o seu `rclone.conf` (normalmente em `~/.config/rclone/rclone.conf`).

### 4. Rodar — faz tudo automaticamente
```bash
python3 autorclone.py run --config config.json
```

Na primeira execução este comando vai:
1. Criar o projeto GCP inicial
2. Gerar as 100 contas de serviço
3. Adicionar cada SA como editor nas pastas de **origem** e **destino** via Drive API
4. Iniciar a cópia com rotação automática a cada 15GB
5. Criar novos projetos e SAs indefinidamente quando necessário

---

## Retomar após desligamento / falha

Rode o mesmo comando novamente. O script lê `autorclone_state.json` e `manifest.json` e continua exatamente de onde parou — tanto a SA quanto o projeto GCP atual são preservados.

```bash
python3 autorclone.py run --config config.json
```

---

## Comandos disponíveis

| Comando | Descrição |
|---|---|
| `python3 autorclone.py run` | Inicia ou retoma a cópia completa |
| `python3 autorclone.py create-sas` | Cria SAs manualmente (sem rodar a cópia) |
| `python3 autorclone.py build-rclone-config` | Gera template do `rclone.conf` |

---

## Avisos importantes

> ⚠️ **Limite de projetos GCP:** Contas Gmail normais podem criar entre 10 e 25 projetos. Quando o limite for atingido o script para com erro do GCP. Acesse o [Google Cloud Console](https://console.cloud.google.com/iam-admin/quotas) para solicitar aumento de cota.

> ⚠️ **Arquivos NÃO são deletados ao esgotar uma SA.** As SAs são apenas credenciais de acesso. Os arquivos ficam no Google Drive e não são afetados.

> ⚠️ **Capacidade por projeto:** Cada SA copia até 15GB. Com 100 SAs por projeto = **1,5 TB por projeto** antes de criar um novo.

> ⚠️ **Tokens OAuth2 expiram.** Se o `refresh_token` estiver presente e o `client_id`/`client_secret` estiverem preenchidos, o script renova automaticamente. Se não estiverem, atualize o token manualmente no `config.json` quando necessário.
