"""
share_folders.py — Compartilha as pastas de origem e destino com todas as SAs do manifest.

Pré-requisito: autenticar com escopo de Drive:
    gcloud auth login --enable-gdrive-access

Uso:
    python share_folders.py
"""
import sys
import json
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')


def get_token():
    """Tenta obter token de acesso com escopo do Drive."""
    # 1. Tenta token com enable-gdrive-access
    for scope_flag in [
        "--scopes=https://www.googleapis.com/auth/drive",
        "",
    ]:
        cmd = f"gcloud auth print-access-token {scope_flag}".strip()
        res = subprocess.run(cmd, shell=True, text=True, capture_output=True)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()

    # 2. Tenta application-default
    res2 = subprocess.run(
        "gcloud auth application-default print-access-token",
        shell=True, text=True, capture_output=True
    )
    if res2.returncode == 0 and res2.stdout.strip():
        return res2.stdout.strip()

    return None


def test_token_has_drive_scope(token, folder_id):
    """Testa se o token tem escopo de Drive listando metadados da pasta."""
    url = f"https://www.googleapis.com/drive/v3/files/{folder_id}?fields=id,name"
    req = urllib.request.Request(url, method="GET")
    req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
            print(f"[OK] Token válido para Drive. Pasta: {data.get('name', folder_id)}")
            return True
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        print(f"[ERRO] Token sem escopo Drive (HTTP {exc.code}): {body[:200]}")
        print()
        print("=" * 60)
        print("SOLUÇÃO: Execute no terminal e depois rode este script novamente:")
        print("  gcloud auth login --enable-gdrive-access")
        print("=" * 60)
        return False
    except Exception as exc:
        print(f"[ERRO] Falha ao verificar token: {exc}")
        return False


def add_editor(token, folder_id, email):
    url = (
        f"https://www.googleapis.com/drive/v3/files/{folder_id}"
        f"/permissions?sendNotificationEmail=false"
    )
    payload = json.dumps({
        "type": "user",
        "role": "writer",
        "emailAddress": email
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        return True
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        if exc.code == 403 and "already" in body.lower():
            return True  # já compartilhado
        print(f"  [WARN] HTTP {exc.code}: {body[:100]}")
        return False
    except Exception as exc:
        print(f"  [WARN] Erro: {exc}")
        return False


def main():
    # Carrega config
    config = json.loads(Path("config.json").read_text(encoding="utf-8"))
    manifest_path = Path(config.get("service_accounts_dir", "service_accounts")) / "manifest.json"
    # Obtem e valida o email do Google Group
    group_email = config.get("google_group_email")
    if not group_email:
        print("[ERRO] google_group_email não configurado em config.json.")
        return

    if not manifest_path.exists():
        print("[ERRO] manifest.json não existe. Rode o autorclone primeiro.")
        return

    sas = json.loads(manifest_path.read_text(encoding="utf-8"))
    print(f"[INFO] {len(sas)} service accounts carregadas do manifest.")

    import re
    def extract_id(s):
        if not s: return None
        m = re.search(r'\{([^}]+)\}', s)
        return m.group(1) if m else None

    src_id = extract_id(config.get("source_remote", ""))
    dst_id = extract_id(config.get("dest_remote", ""))
    print(f"[INFO] Pasta Origem:  {src_id}")
    print(f"[INFO] Pasta Destino: {dst_id}")

    token = get_token()
    if not token:
        print("[ERRO] Não foi possível obter token. Execute:")
        print("  gcloud auth login --enable-gdrive-access")
        return

    print(f"[AUTH] Token obtido. Verificando escopo...")

    # Testa com a pasta de destino
    check_id = dst_id or src_id
    if check_id and not test_token_has_drive_scope(token, check_id):
        return

    print(f"\n[INICIO] Compartilhando {len(sas)} SAs nas pastas...\n")
    ok_src = ok_dst = 0

    for i, sa in enumerate(sas):
        email = sa["email"]
        print(f"[{i+1}/{len(sas)}] {email}")

        if src_id:
            if add_editor(token, src_id, email):
                ok_src += 1
                print("  Origem : OK")
            # Se falhou, já imprimiu o aviso dentro de add_editor

        if dst_id:
            if add_editor(token, dst_id, email):
                ok_dst += 1
                print("  Destino: OK")

        # Também assegura que o Grupo tem permissão de escrita
        if src_id:
            add_editor(token, src_id, group_email)
        if dst_id:
            add_editor(token, dst_id, group_email)

    print(f"\n[FIM] Origem: {ok_src}/{len(sas)} OK | Destino: {ok_dst}/{len(sas)} OK")

    if ok_src < len(sas) or ok_dst < len(sas):
        print("\n[AVISO] Alguns compartilhamentos falharam.")
        print("  Solução: gcloud auth login --enable-gdrive-access")
        print("  Depois:  python share_folders.py")


if __name__ == "__main__":
    main()
