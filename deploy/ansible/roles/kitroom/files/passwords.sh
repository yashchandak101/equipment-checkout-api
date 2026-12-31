#!/bin/sh
# Every server has its own, and nobody has to see them.
set -eu
umask 077
word() { openssl rand -base64 60 | tr -d '+/=\n' | cut -c 1-48; }
file=/opt/kitroom/secrets.env
cat > "$file.new" <<END
# Made up by Ansible, once. If you lose SECRETS_KEYS, nobody can read the payment keys of companies
# any more. The backups have a copy of this file.
DJANGO_SECRET_KEY=$(word)
WEBHOOK_SIGNING_KEY=$(word)
SECRETS_KEYS=$(openssl rand -base64 32 | tr '+/' '-_')
METRICS_TOKEN=$(word)
POSTGRES_ADMIN_PASSWORD=$(word)
POSTGRES_PASSWORD=$(word)
STORAGE_USER=kitroom
STORAGE_PASSWORD=$(word)
END
mv "$file.new" "$file"
