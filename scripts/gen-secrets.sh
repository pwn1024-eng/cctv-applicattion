#!/bin/sh
# Creates ./secrets/{master_key,jwt_secret,db_password} for docker compose. Existing files are kept.
set -eu
dir="$(dirname "$0")/../secrets"
mkdir -p "$dir"
make() {
  if [ -f "$dir/$1" ]; then echo "kept     $1"; else printf '%s' "$2" > "$dir/$1"; chmod 600 "$dir/$1"; echo "created  $1"; fi
}
make master_key "$(openssl rand -base64 32)"
make jwt_secret "$(openssl rand -base64 48 | tr -d '\n')"
make db_password "$(openssl rand -hex 24)"
echo "Back up secrets/master_key safely: without it stored device credentials cannot be decrypted."
