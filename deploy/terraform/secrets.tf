# Passwords and keys. They're made up here and go straight to where they're needed. "Ephemeral" and
# "wo" for "write-only" mean that Terraform never writes them down, not even into its own state.

ephemeral "random_password" "key" {
  for_each = toset(["django", "webhooks", "metrics", "database"])
  length   = 64
  special  = false
}

# This one encrypts the payment keys of companies, and has to be exactly 32 letters long.
ephemeral "random_password" "seal" {
  length  = 32
  special = false
}

resource "aws_secretsmanager_secret" "keys" {
  name                    = "${var.name}/keys"
  description             = "What Kitroom's programs need to know"
  recovery_window_in_days = 7
}

# This only happens once. Terraform never looks at it again, so change it in Secrets Manager:
#
#   - Add EMAIL_USER and EMAIL_PASSWORD there. AWS can't make those up.
#   - SECRETS_KEYS can have several keys, with commas between them. Put a new one in front, and keep
#     the old one. Without it, nobody could read what it has encrypted.
#   - After a new POSTGRES_PASSWORD, tell PostgreSQL too: ALTER ROLE kitroom PASSWORD '...'
resource "aws_secretsmanager_secret_version" "keys" {
  secret_id = aws_secretsmanager_secret.keys.id
  secret_string_wo = jsonencode({
    DJANGO_SECRET_KEY   = ephemeral.random_password.key["django"].result
    WEBHOOK_SIGNING_KEY = ephemeral.random_password.key["webhooks"].result
    METRICS_TOKEN       = ephemeral.random_password.key["metrics"].result
    POSTGRES_PASSWORD   = ephemeral.random_password.key["database"].result
    SECRETS_KEYS        = base64encode(ephemeral.random_password.seal.result)
  })
  secret_string_wo_version = 1
}

ephemeral "random_password" "redis" {
  length  = 64
  special = false
}

resource "aws_secretsmanager_secret" "redis" {
  name                    = "${var.name}/redis"
  description             = "How to reach Redis"
  recovery_window_in_days = 7
}

# If Terraform stops between Redis and this, they have different passwords. Then raise
# var.redis_password, and both get a new one.
resource "aws_secretsmanager_secret_version" "redis" {
  secret_id = aws_secretsmanager_secret.redis.id
  secret_string_wo = jsonencode({
    REDIS_URL = join("", [
      "rediss://:", ephemeral.random_password.redis.result,
      "@", aws_elasticache_replication_group.this.primary_endpoint_address, ":6379",
    ])
  })
  secret_string_wo_version = var.redis_password
}

# External Secrets copies them into the cluster, see deploy/production/cluster.yaml. So nobody ever
# has to look at one, or to paste it somewhere.
resource "aws_iam_role" "secrets" {
  name               = "${var.name}-secrets"
  assume_role_policy = data.aws_iam_policy_document.assume["pods"].json
}

data "aws_iam_policy_document" "secrets" {
  statement {
    actions = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
    resources = [
      aws_secretsmanager_secret.keys.arn,
      aws_secretsmanager_secret.redis.arn,
      # Only for deploy/production/database.yaml, and only once.
      aws_db_instance.this.master_user_secret[0].secret_arn,
    ]
  }
}

resource "aws_iam_role_policy" "secrets" {
  name   = "read"
  role   = aws_iam_role.secrets.id
  policy = data.aws_iam_policy_document.secrets.json
}

resource "aws_eks_pod_identity_association" "secrets" {
  cluster_name    = aws_eks_cluster.this.name
  namespace       = "external-secrets"
  service_account = "external-secrets"
  role_arn        = aws_iam_role.secrets.arn
}
