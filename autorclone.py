import argparse
import json
import re
import subprocess
import sys
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

GCLOUD_ACCOUNT = "admin@araujo.eu.org"

APP_NAME = "AUTORCLONE"
DEFAULT_CONFIG = "config.json"
DEFAULT_STATE = "autorclone_state.json"
DEFAULT_SA_DIR = "service_accounts"
DEFAULT_LOG_DIR = "logs"

file_lock = threading.Lock()


def run(cmd, check=True):
    result = subprocess.run(cmd, shell=True, text=True, capture_output=True)
    if check and result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"command failed: {cmd}")
    return result


def ensure_dir(path):
    Path(path).mkdir(parents=True, exist_ok=True)


def load_json(path, default=None):
    with file_lock:
        p = Path(path)
        if not p.exists():
            return default if default is not None else {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return default if default is not None else {}


def save_json(path, data):
    with file_lock:
        Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def sanitize_name(value):
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9-]+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-")
    return value[:24] if len(value) > 24 else value


def sh_quote(value):
    return '"' + str(value).replace('"', '\\"') + '"'


def extract_folder_id(remote_str):
    """Extrai o ID da pasta de uma string no formato 'remote:{ID}' ou 'remote:path'."""
    if not remote_str:
        return None
    match = re.search(r'\{([^}]+)\}', remote_str)
    return match.group(1) if match else None


class DriveApiHelper:
    """Faz chamadas à API do Google Drive usando OAuth2 do usuário (sem libs externas)."""

    GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
    DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"

    def __init__(self, token_json_str, client_id="", client_secret=""):
        if not token_json_str or token_json_str.strip() in ("", "{}" , "{\"access_token\":\"...\""):
            self.token_data = {}
        else:
            try:
                self.token_data = json.loads(token_json_str) if isinstance(token_json_str, str) else dict(token_json_str)
            except Exception:
                self.token_data = {}
        self.client_id = client_id
        self.client_secret = client_secret

    def _is_valid(self):
        if not self.token_data.get("access_token"):
            return False
        expiry_str = self.token_data.get("expiry", "")
        if not expiry_str:
            return True
        try:
            expiry = datetime.fromisoformat(expiry_str.replace("Z", "+00:00"))
            return datetime.now(timezone.utc) < expiry - timedelta(seconds=60)
        except Exception:
            return True

    def _refresh_token(self):
        refresh = self.token_data.get("refresh_token", "")
        if not refresh or not self.client_id or not self.client_secret:
            return  # Sem credenciais para renovar
        data = urllib.parse.urlencode({
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": refresh,
            "grant_type": "refresh_token"
        }).encode("utf-8")
        req = urllib.request.Request(self.GOOGLE_TOKEN_URL, data=data, method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        with urllib.request.urlopen(req, timeout=30) as resp:
            new_data = json.loads(resp.read())
        self.token_data["access_token"] = new_data["access_token"]
        if "expires_in" in new_data:
            expiry = datetime.now(timezone.utc) + timedelta(seconds=int(new_data["expires_in"]))
            self.token_data["expiry"] = expiry.isoformat()

    def get_access_token(self):
        if not self._is_valid():
            self._refresh_token()
        return self.token_data.get("access_token", "")

    def add_editor(self, folder_id, email):
        """Adiciona o e-mail como editor da pasta. Retorna True em caso de sucesso."""
        token = self.get_access_token()
        if not token:
            # Attempt to obtain token via gcloud with Drive scope
            try:
                token_res = run("gcloud auth print-access-token --scopes=https://www.googleapis.com/auth/drive", check=True)
                token = token_res.stdout.strip()
                if token:
                    self.token_data["access_token"] = token
                    # set expiry to 1 hour from now
                    self.token_data["expiry"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            except Exception as e:
                print(f"[WARN] Não foi possível obter token de acesso: {e}")
        if not token:
            print(f"[WARN] Token de destino ainda não disponível. Pulando compartilhamento de {email}.")
            return False
        url = f"{self.DRIVE_API_BASE}/files/{folder_id}/permissions?sendNotificationEmail=false"
        payload = json.dumps({"type": "user", "role": "writer", "emailAddress": email}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, method="POST")
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read()
            return True
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            if exc.code == 403 and ("already" in body.lower() or "user already has permission" in body.lower()):
                return True
            print(f"[WARN] Falha ao compartilhar {email} na pasta de destino: HTTP {exc.code} — {body[:200]}")
            return False
    def remove_editor(self, folder_id, email):
        """Remove a permissão de editor da conta da pasta."""
        token = self.get_access_token()
        if not token:
            print(f"[WARN] Token não disponível para remover permissão de {email}.")
            return False
            
        # 1. Lista as permissões para achar a ID correspondente ao email
        url_list = f"{self.DRIVE_API_BASE}/files/{folder_id}/permissions?fields=permissions(id,emailAddress)"
        req_list = urllib.request.Request(url_list, method="GET")
        req_list.add_header("Authorization", f"Bearer {token}")
        
        try:
            with urllib.request.urlopen(req_list, timeout=30) as resp:
                data = json.loads(resp.read())
                
            permissions = data.get("permissions", [])
            permission_id = None
            for p in permissions:
                if p.get("emailAddress", "").lower() == email.lower():
                    permission_id = p.get("id")
                    break
                    
            if not permission_id:
                # Já não tem acesso ou ID não encontrada
                return True
                
            # 2. Deleta a permissão
            url_delete = f"{self.DRIVE_API_BASE}/files/{folder_id}/permissions/{permission_id}"
            req_delete = urllib.request.Request(url_delete, method="DELETE")
            req_delete.add_header("Authorization", f"Bearer {token}")
            
            with urllib.request.urlopen(req_delete, timeout=30) as resp:
                resp.read()
            print(f"[CLEANUP] Acesso de {email} removido com sucesso da pasta {folder_id}.")
            return True
            
        except Exception as exc:
            print(f"[WARN] Falha ao remover permissão de {email} na pasta {folder_id}: {exc}")
            return False


class Config:
    def __init__(self, path):
        self.path = Path(path)
        self.data = load_json(self.path, default={})
        if not self.data:
            raise RuntimeError(f"config file not found or empty: {self.path}")

    def get(self, key, default=None):
        return self.data.get(key, default)


class ProjectManager:
    def __init__(self, config):
        self.config = config

    def create_new_project(self):
        project_id = f"autorclone-prj-{uuid.uuid4().hex[:8]}"
        print(f"[PROJECT] Criando novo projeto GCP: {project_id}")
        
        cmd_create = f"gcloud --account={GCLOUD_ACCOUNT} projects create {project_id} --name={project_id}"
        run(cmd_create, check=True)
        
        print(f"[PROJECT] Habilitando APIs (Drive e IAM) no projeto {project_id}...")
        cmd_enable = f"gcloud --account={GCLOUD_ACCOUNT} services enable drive.googleapis.com iam.googleapis.com --project={project_id}"
        run(cmd_enable, check=True)
        
        print(f"[PROJECT] Aguardando 120 segundos para a propagação das APIs...")
        time.sleep(120)
        
        print(f"[PROJECT] Projeto {project_id} pronto para uso!")
        return project_id


def get_gcloud_access_token():
    """Obtém token de acesso com escopo do Google Drive para compartilhamento."""
    try:
        # Tenta com escopo do Drive e Cloud Storage primeiro
        res = run(
            "gcloud auth print-access-token "
            "--scopes=https://www.googleapis.com/auth/drive https://www.googleapis.com/auth/devstorage.full_control",
            check=False
        )
        if res.returncode == 0:
            token = res.stdout.strip()
            if token:
                print(f"[AUTH] Token Drive e Storage obtido com sucesso.")
                return token
        # Fallback: token padrão
        res2 = run("gcloud auth print-access-token", check=False)
        if res2.returncode == 0:
            token2 = res2.stdout.strip()
            if token2:
                print(f"[AUTH] Usando token de acesso padrão do gcloud.")
                return token2
    except Exception as e:
        print(f"[WARN] Falha ao obter token do gcloud: {e}")
    return None


class ServiceAccountManager:
    def __init__(self, config, state):
        self.config = config
        self.state = state
        self.prefix = sanitize_name(config.get("sa_prefix", "autorclone-sa"))
        self.sa_count = int(config.get("sa_count", 100))
        self.sa_dir = Path(config.get("service_accounts_dir", DEFAULT_SA_DIR))
        ensure_dir(self.sa_dir)

        gcloud_token = get_gcloud_access_token()

        # ── Pasta de ORIGEM ─────────────────────────────────────────────────
        # A conta pessoal (origin) concede acesso de leitura à SA na origem
        self.source_folder_id = extract_folder_id(config.get("source_remote", ""))
        self.origin_drive_helper = DriveApiHelper(
            config.get("origin_token_json", ""),
            config.get("origin_client_id", ""),
            config.get("origin_client_secret", "")
        )
        # t_src = self.origin_drive_helper.token_data.get("access_token", "")
        # if gcloud_token and (not t_src or "..." in t_src):
        #     self.origin_drive_helper.token_data["access_token"] = gcloud_token
        #     self.origin_drive_helper.token_data["expiry"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoisoformat()


        # ── Pasta de DESTINO ────────────────────────────────────────────────
        # A conta de destino (gmail) concede acesso de escrita à SA no destino
        self.dest_folder_id = extract_folder_id(config.get("dest_remote", ""))
        self.dest_drive_helper = DriveApiHelper(
            config.get("dest_token_json", ""),
            config.get("dest_client_id", ""),
            config.get("dest_client_secret", "")
        )
        t_dst = self.dest_drive_helper.token_data.get("access_token", "")
        if gcloud_token and (not t_dst or "..." in t_dst):
            self.dest_drive_helper.token_data["access_token"] = gcloud_token
            self.dest_drive_helper.token_data["expiry"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()

    def create_single_service_account(self, i, project_id):
        name = f"{self.prefix}-{i:03d}"
        email = f"{name}@{project_id}.iam.gserviceaccount.com"
        key_file = self.sa_dir / f"{name}.json"

        manifest = self.sa_dir / "manifest.json"
        created = load_json(manifest, default=[])

        existing = next((acc for acc in created if acc.get("email") == email), None)
        if existing and Path(existing.get("key_file", "")).exists():
            return existing
        # If entry exists but key file missing, fall through to create new key
        print(f"[SA] creating {name}")
        cmd_sa = (
            f"gcloud --account={GCLOUD_ACCOUNT} iam service-accounts create {name} "
            f"--project={sh_quote(project_id)} "
            f"--display-name={sh_quote(name)}"
        )
        run(cmd_sa, check=True)
        time.sleep(2)
        # Add the SA to the group after creation
        threading.Thread(
            target=run,
            args=(
                f"gcloud --account=admin@araujo.eu.org identity groups memberships add --group-email={self.config.get('google_group_email')} --member-email={email}",
            ),
            kwargs={"check": False},
            daemon=True,
        ).start()

        # Propagation check skipped; assume SA is ready.
        propagated = True

        if key_file.exists() and key_file.stat().st_size == 0:
            key_file.unlink()

        if not key_file.exists():
            print(f"[KEY] creating {key_file}")
            # Retry key creation up to 3 times
            for attempt in range(1, 4):
                try:
                    cmd_key = (
                        f"gcloud --account={GCLOUD_ACCOUNT} iam service-accounts keys create {sh_quote(key_file)} "
                        f"--iam-account={sh_quote(email)} "
                        f"--project={sh_quote(project_id)}"
                    )
                    run(cmd_key, check=True)
                    break  # success
                except Exception as e:
                    print(f"[WARN] Attempt {attempt} to create key failed: {e}")
                    if attempt == 3:
                        raise
                    time.sleep(3)
            # Grant Drive access role to the Service Account
            cmd_iam_file = f"gcloud --account={GCLOUD_ACCOUNT} projects add-iam-policy-binding {sh_quote(project_id)} --member=serviceAccount:{sh_quote(email)} --role=roles/drive.file"
            run(cmd_iam_file, check=False)
            # Grant IAM roles for service account usage
            cmd_iam_user = f"gcloud --account={GCLOUD_ACCOUNT} projects add-iam-policy-binding {sh_quote(project_id)} --member=serviceAccount:{sh_quote(email)} --role=roles/iam.serviceAccountUser"
            run(cmd_iam_user, check=False)
            cmd_iam_token = f"gcloud --account={GCLOUD_ACCOUNT} projects add-iam-policy-binding {sh_quote(project_id)} --member=serviceAccount:{sh_quote(email)} --role=roles/iam.serviceAccountTokenCreator"
            run(cmd_iam_token, check=False)
        else:
            print(f"[SKIP] Chave já existe: {key_file}")

        record = {
            "index": i,
            "project_id": project_id,
            "name": name,
            "email": email,
            "key_file": str(key_file)
        }

        created = load_json(manifest, default=[])
        if not any(acc.get("email") == email for acc in created):
            created.append(record)
            save_json(manifest, created)
            print(f"[OK] manifest saved to {manifest}")

        # If using Google Group as primary sharing, add SA to group and skip folder sharing
        if self.config.get("use_google_group"):
            group_email = self.config.get("google_group_email")
            if group_email:
                print(f"[GROUP] Adding {email} to Google Group {group_email}")
                run(f"gcloud --account=admin@araujo.eu.org identity groups memberships add --group-email={group_email} --member-email={email}", check=False)
            else:
                print("[WARN] Google Group email not configured.")
            return record

        # ── Compartilhar pasta de ORIGEM (leitura pela SA) ────────────
        if self.source_folder_id:
            ok_src = self.origin_drive_helper.add_editor(self.source_folder_id, email)
            if ok_src:
                print(f"[SHARE-SRC] {email} → pasta de origem (editor)")
            else:
                print(f"[WARN] Falha ao compartilhar {email} na pasta de origem.")
        else:
            print(f"[WARN] ID da pasta de origem não encontrado. Compartilhamento manual necessário.")

        # ── Compartilhar pasta de DESTINO (escrita pela SA) ───────────
        if self.dest_folder_id:
            ok_dst = self.dest_drive_helper.add_editor(self.dest_folder_id, email)
            if ok_dst:
                print(f"[SHARE-DST] {email} → pasta de destino (editor)")
            else:
                print(f"[WARN] Falha ao compartilhar {email} na pasta de destino.")
        else:
            print(f"[WARN] ID da pasta de destino não encontrado. Compartilhamento manual necessário.")

        return record

    def create_service_accounts(self):
        project_id = self.state.get("current_project_id")

        manifest = self.sa_dir / "manifest.json"
        created = load_json(manifest, default=[])

        start_index = 1
        if created:
            start_index = max([acc.get("index", 0) for acc in created]) + 1

        sas_in_current_project = len(
            [acc for acc in created if acc.get("project_id") == project_id]
        ) if project_id else 0

        # We will dynamically ensure we have at least 5 SAs created synchronously on startup to get going quickly!
        startup_target = min(5, self.sa_count)
        if sas_in_current_project < startup_target:
            if not project_id:
                project_id = ProjectManager(self.config).create_new_project()
                self.state["current_project_id"] = project_id
                save_json(self.config.get("state_file", DEFAULT_STATE), self.state)
                sas_in_current_project = 0

            print(f"[SA] Gerando contas de servico iniciais no projeto {project_id}...")
            needed = startup_target - sas_in_current_project
            for _ in range(needed):
                self.create_single_service_account(start_index, project_id)
                start_index += 1

        return manifest


class RcloneConfigBuilder:
    def __init__(self, config):
        self.config = config

    def render(self):
        origin_name = self.config.get("origin_remote_name", "workspace_src")
        dest_name = self.config.get("dest_remote_name", "gmail_dest")
        origin_client_id = self.config.get("origin_client_id", "")
        origin_client_secret = self.config.get("origin_client_secret", "")
        dest_client_id = self.config.get("dest_client_id", "")
        dest_client_secret = self.config.get("dest_client_secret", "")
        origin_token = self.config.get("origin_token_json", "")
        dest_token = self.config.get("dest_token_json", "")
        scope = self.config.get("drive_scope", "drive")
        team_drive = self.config.get("team_drive_id", "")

        blocks = []
        blocks.append(f"[{origin_name}]\ntype = drive\nscope = {scope}\nclient_id = {origin_client_id}\nclient_secret = {origin_client_secret}\ntoken = {origin_token}\n")
        blocks.append(f"[{dest_name}]\ntype = drive\nscope = {scope}\nclient_id = {dest_client_id}\nclient_secret = {dest_client_secret}\ntoken = {dest_token}\n")
        if team_drive:
            blocks.append(f"# optional shared drive id\n# team_drive = {team_drive}\n")
        return "\n".join(blocks)

    def write(self, out_path):
        content = self.render()
        Path(out_path).write_text(content, encoding="utf-8")
        print(f"[OK] rclone config template saved to {out_path}")


def sa_background_generator(config, state_path, manifest_path):
    print("[BG-SA-INIT] Iniciando thread de geração de SAs em segundo plano...")
    time.sleep(5)  # Aguarda a inicialização terminar suavemente
    state = load_json(state_path)
    manager = ServiceAccountManager(config, state)
    
    while True:
        try:
            created = load_json(manifest_path, default=[])
            total_sas = len(created)
            target_sas = int(config.get("sa_count", 100))
            
            # Se já atingimos a meta, aguarda um tempo e verifica novamente
            if total_sas >= target_sas:
                time.sleep(30)
                continue
            
            next_idx = 1
            if created:
                next_idx = max([acc.get("index", 0) for acc in created]) + 1
            
            project_id = state.get("current_project_id")
            sas_in_current_project = len([acc for acc in created if acc.get("project_id") == project_id]) if project_id else 0
            
            # O limite do GCP é 100 por projeto. Vamos rotacionar de projeto ao chegar em 90 por segurança.
            if not project_id or sas_in_current_project >= 90:
                print(f"[BG-SA] Limite do projeto atual atingido ({sas_in_current_project}/90). Criando novo projeto GCP...")
                project_id = ProjectManager(config).create_new_project()
                state["current_project_id"] = project_id
                save_json(state_path, state)
                sas_in_current_project = 0
            
            print(f"[BG-SA] Gerando SA #{next_idx} no projeto {project_id}...")
            manager.create_single_service_account(next_idx, project_id)
            
        except Exception as e:
            print(f"[BG-SA-ERR] Erro na thread de SAs: {e}")
            time.sleep(30)
            
        time.sleep(15)


class RcloneRotator:
    def __init__(self, config, state_path=None):
        self.config = config
        self.state_path = Path(state_path or config.get("state_file", DEFAULT_STATE))
        self.log_dir = Path(config.get("log_dir", DEFAULT_LOG_DIR))
        ensure_dir(self.log_dir)
        self.sa_dir = Path(config.get("service_accounts_dir", DEFAULT_SA_DIR))
        self.manifest_path = self.sa_dir / "manifest.json"
        
        self.state = load_json(self.state_path, default={
            "last_index": 0,
            "completed": False,
            "attempts": [],
            "started_at": int(time.time()),
            "current_project_id": self.config.get("gcp_project_id")
        })
        
        self.sa_manager = ServiceAccountManager(self.config, self.state)
        self.accounts = load_json(self.manifest_path, default=[])
        if not self.accounts:
            # No service accounts yet; background generator will populate them
            pass
        # Inicia a thread de geração de SAs em background
        bg_thread = threading.Thread(
            target=sa_background_generator,
            args=(self.config, self.state_path, self.manifest_path),
            daemon=True
        )
        bg_thread.start()

    def write_temp_config(self, sa_file):
        """Generate a temporary rclone config for a given service account file."""
        # Generate unique remote names based on the service‑account file name.
        sa_name = Path(sa_file).stem
        origin_name = f"origin_{sa_name}"
        dest_name = f"dest_{sa_name}"

        # Build base rclone config from config.json using RcloneConfigBuilder
        base_config = RcloneConfigBuilder(self.config).render()
        conf_lines = [base_config]

        # Origin remote using this SA
        conf_lines.append(f"[{origin_name}]")
        conf_lines.append("type = drive")
        conf_lines.append("scope = drive")
        conf_lines.append(f"service_account_file = {Path(sa_file).absolute()}")
        conf_lines.append("")
        # Destination remote using the same SA
        conf_lines.append(f"[{dest_name}]")
        conf_lines.append("type = drive")
        conf_lines.append("scope = drive")
        conf_lines.append(f"service_account_file = {Path(sa_file).absolute()}")
        conf_lines.append("")

        # Optionally include global rclone config if exists
        global_conf = Path(r"C:\\Users\\Administrator\\AppData\\Roaming\\rclone\\rclone.conf")
        if global_conf.exists():
            conf_lines.append(global_conf.read_text(encoding="utf-8", errors="ignore"))

        # Write temporary rclone config file used for the copy
        Path("rclone_temp.conf").write_text("\n".join(conf_lines), encoding="utf-8")

    def build_command(self, sa_file, log_file):
        source = self.config.get("source_remote")
        dest = self.config.get("dest_remote")
        transfers = int(self.config.get("transfers", 4))
        checkers = int(self.config.get("checkers", 8))
        tpslimit = self.config.get("tpslimit", 3)
        ignore_existing = bool(self.config.get("ignore_existing", True))
        stop_on_upload_limit = bool(self.config.get("stop_on_upload_limit", True))
        dry_run = bool(self.config.get("dry_run", False))
        extra_flags = self.config.get("extra_flags", [])
        max_transfer = self.config.get("max_transfer_per_sa", "15G")

        if not source or not dest:
            raise RuntimeError("source_remote and dest_remote must be set in config.json")

        # Convert {folder_id} syntax to standard rclone root_folder_id format
        source_id = extract_folder_id(source)
        if source_id:
            remote_name = source.split(":")[0]
            source = f"{remote_name},root_folder_id={source_id}:"

        dest_id = extract_folder_id(dest)
        if dest_id:
            remote_name = dest.split(":")[0]
            dest = f"{remote_name},root_folder_id={dest_id}:"

        parts = [
            "rclone", "copy",
            sh_quote(source),
            sh_quote(dest),
            "--config=rclone_temp.conf",
            f"--log-file={sh_quote(log_file)}",
            "--log-level=INFO",
            f"--transfers={transfers}",
            f"--checkers={checkers}",
            f"--tpslimit={tpslimit}",
            f"--max-transfer={max_transfer}",
            "--fast-list",
            "--stats=15s",
            "--stats-one-line",
            "--progress",
        ]
        if ignore_existing:
            parts.append("--ignore-existing")
        if stop_on_upload_limit:
            parts.append("--drive-stop-on-upload-limit")
        if dry_run:
            parts.append("--dry-run")
        if extra_flags:
            parts.extend(extra_flags)
        return " ".join(parts)

    def is_quota_error(self, text):
        t = text.lower()
        markers = [
            "storagequotaexceeded",
            "quota exceeded",
            "upload limit has been reached",
            "user rate limit exceeded",
            "daily limit exceeded",
            "team drive file limit exceeded",
            "file limit exceeded",
            "max transfer limit reached",
        ]
        return any(m in t for m in markers)

    def append_attempt(self, item):
        self.state.setdefault("attempts", []).append(item)
        save_json(self.state_path, self.state)

    def run(self):
        while True:
            start_idx = int(self.state.get("last_index", 0))
            self.accounts = load_json(self.manifest_path, default=[])

            if start_idx >= len(self.accounts):
                auto_generate = bool(self.config.get("auto_generate_sas", True))
                if auto_generate or len(self.accounts) < int(self.config.get("sa_count", 100)):
                    print("[ROTATE] Aguardando novas contas de serviço serem geradas em background pelo processo...")
                    time.sleep(15)
                    continue
                else:
                    print("[END] Todas as contas esgotadas e auto_generate_sas está desligado.")
                    return 2

            for idx in range(start_idx, len(self.accounts)):
                account = self.accounts[idx]
                sa_file = account["key_file"]
                log_file = self.log_dir / f"{Path(sa_file).stem}.log"
                
                # Gera as configurações dinâmicas
                self.write_temp_config(sa_file)
                
                cmd = self.build_command(sa_file, log_file)

                print(f"\n[COPY] SA {idx + 1}/{len(self.accounts)} => {account['email']} (Projeto: {account.get('project_id', 'unknown')})")
                print(f"[CMD]  {cmd}")
                result = run(cmd, check=False)
                combined = (result.stdout or "") + "\n" + (result.stderr or "")
                log_tail = ""
                if log_file.exists():
                    log_tail = log_file.read_text(encoding="utf-8", errors="ignore")[-12000:]

                self.state["last_index"] = idx + 1
                self.append_attempt({
                    "timestamp": int(time.time()),
                    "index": idx,
                    "email": account["email"],
                    "project_id": account.get("project_id", ""),
                    "returncode": result.returncode,
                    "log_file": str(log_file)
                })

                if result.returncode == 0:
                    self.state["completed"] = True
                    self.state["finished_at"] = int(time.time())
                    save_json(self.state_path, self.state)
                    print("[DONE] Cópia concluída com sucesso!")
                    return 0

                if self.is_quota_error(combined + "\n" + log_tail):
                    print("[ROTATE] Limite de 15GB ou quota atingida. Trocando para a próxima SA...")
                    
                    # Remove access to clean up Google Drive sharing limits
                    if self.sa_manager.source_folder_id:
                        print(f"[CLEANUP] Removendo permissão de origem para {account['email']}...")
                        self.sa_manager.origin_drive_helper.remove_editor(self.sa_manager.source_folder_id, account['email'])
                    if self.sa_manager.dest_folder_id:
                        print(f"[CLEANUP] Removendo permissão de destino para {account['email']}...")
                        self.sa_manager.dest_drive_helper.remove_editor(self.sa_manager.dest_folder_id, account['email'])
                    continue

                print("[STOP] Erro não relacionado a quota detectado. Abortando.")
                print(f"[LOG]  Verifique o arquivo: {log_file}")
                return result.returncode or 1

            # O for terminou — todas as contas disponíveis foram usadas.
            print("[INFO] All current service accounts processed. Generating additional accounts...")
            self.sa_manager.create_service_accounts()
            self.accounts = load_json(self.manifest_path, default=[])
            # Loop will continue to process new accounts
            # O while continuará, recarregando start_idx e gerando novas SAs se necessário.


def build_parser():
    parser = argparse.ArgumentParser(prog=APP_NAME)
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="generate sample config")
    p_init.add_argument("--output", default=DEFAULT_CONFIG)

    p_sas = sub.add_parser("create-sas", help="create service accounts and keys")
    p_sas.add_argument("--config", default=DEFAULT_CONFIG)
    p_sas.add_argument("--state-file", default=None)

    p_cfg = sub.add_parser("build-rclone-config", help="write rclone config template")
    p_cfg.add_argument("--config", default=DEFAULT_CONFIG)
    p_cfg.add_argument("--output", default="rclone.conf.template")

    p_run = sub.add_parser("run", help="run rotating copy")
    p_run.add_argument("--config", default=DEFAULT_CONFIG)
    p_run.add_argument("--state-file", default=None)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "init":
        print("[INIT] Use a configuracao existente ou adapte o codigo.")
        return

    config = Config(args.config)

    if args.command == "create-sas":
        state_path = args.state_file or config.get("state_file", DEFAULT_STATE)
        state = load_json(state_path, default={"current_project_id": config.get("gcp_project_id")})
        ServiceAccountManager(config, state).create_service_accounts()
        save_json(state_path, state)
        return

    if args.command == "build-rclone-config":
        RcloneConfigBuilder(config).write(args.output)
        return

    if args.command == "run":
        code = RcloneRotator(config, state_path=args.state_file).run()
        sys.exit(code)


if __name__ == "__main__":
    main()
