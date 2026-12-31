# Everything that remembers something. None of it can be reached from the internet, and all of it
# is encrypted, on the disk and on the way.

locals {
  data_subnets = [for subnet in aws_subnet.data : subnet.id]
}

# --- PostgreSQL ---------------------------------------------------------------------------------

resource "aws_db_subnet_group" "this" {
  name       = var.name
  subnet_ids = local.data_subnets
}

resource "aws_db_parameter_group" "this" {
  name_prefix = "${var.name}-"
  family      = "postgres16"

  dynamic "parameter" {
    for_each = {
      "rds.force_ssl"                       = "1"
      "log_min_duration_statement"          = "500"
      "log_lock_waits"                      = "1"
      "idle_in_transaction_session_timeout" = "60000"
    }
    content {
      name  = parameter.key
      value = parameter.value
    }
  }
  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_db_instance" "this" {
  identifier     = var.name
  engine         = "postgres"
  engine_version = "16"
  instance_class = local.size.database

  # AWS makes up this password, keeps it, and changes it. The programs don't use it. They have a
  # role of their own, which can't skip row-level security. deploy/production/database.yaml makes it.
  username                    = "postgres"
  manage_master_user_password = true

  allocated_storage     = local.size.storage
  max_allocated_storage = local.size.storage * 10
  storage_type          = "gp3"
  storage_encrypted     = true

  # A second one in another building has the same data, and takes over within two minutes.
  multi_az               = local.is_large
  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [aws_security_group.data.id]
  publicly_accessible    = false
  parameter_group_name   = aws_db_parameter_group.this.name

  # Any second of these days can be brought back.
  backup_retention_period   = local.size.backup_days
  backup_window             = "20:30-21:00" # Two in the morning in India.
  maintenance_window        = "sun:21:30-sun:22:30"
  copy_tags_to_snapshot     = true
  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name}-last"

  performance_insights_enabled    = true
  enabled_cloudwatch_logs_exports = ["postgresql"]
  auto_minor_version_upgrade      = true
}

# --- Redis --------------------------------------------------------------------------------------
# Jobs also wait here for a worker. If one gets lost, nothing else does: what has to happen is
# written down in PostgreSQL, and the scheduler looks for it again and again. So there's no need
# to pay for RabbitMQ too.

resource "aws_elasticache_subnet_group" "this" {
  name       = var.name
  subnet_ids = local.data_subnets
}

resource "aws_elasticache_replication_group" "this" {
  replication_group_id = var.name
  description          = "Rate limits, live updates, and jobs on their way to a worker"
  engine               = "valkey"
  engine_version       = "8.0"
  node_type            = local.size.cache
  num_cache_clusters   = local.is_large ? 2 : 1

  automatic_failover_enabled = local.is_large
  multi_az_enabled           = local.is_large
  subnet_group_name          = aws_elasticache_subnet_group.this.name
  security_group_ids         = [aws_security_group.data.id]
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  auth_token_wo              = ephemeral.random_password.redis.result
  auth_token_wo_version      = var.redis_password
  apply_immediately          = true
}

# --- Kafka --------------------------------------------------------------------------------------

resource "aws_msk_configuration" "this" {
  count             = var.tracking ? 1 : 0
  name              = var.name
  server_properties = <<-EOT
    auto.create.topics.enable = false
    default.replication.factor = ${local.size.buildings}
    min.insync.replicas = ${local.size.buildings - 1}
    unclean.leader.election.enable = false
  EOT
}

resource "aws_msk_cluster" "this" {
  count                  = var.tracking ? 1 : 0
  cluster_name           = var.name
  kafka_version          = "3.9.x"
  number_of_broker_nodes = local.size.buildings

  broker_node_group_info {
    instance_type   = local.size.kafka
    client_subnets  = local.data_subnets
    security_groups = [aws_security_group.data.id]
    storage_info {
      ebs_storage_info {
        volume_size = local.size.storage
      }
    }
  }
  configuration_info {
    arn      = aws_msk_configuration.this[0].arn
    revision = aws_msk_configuration.this[0].latest_revision
  }
  # Encrypted, and without a password: the network only lets the cluster in.
  client_authentication {
    unauthenticated = true
  }
  encryption_info {
    encryption_in_transit {
      client_broker = "TLS"
      in_cluster    = true
    }
  }
}

# --- Search -------------------------------------------------------------------------------------

resource "aws_opensearch_domain" "this" {
  count          = var.search ? 1 : 0
  domain_name    = var.name
  engine_version = "OpenSearch_3.1"

  cluster_config {
    instance_type          = local.size.search
    instance_count         = local.is_large ? 2 : 1
    zone_awareness_enabled = local.is_large
    dynamic "zone_awareness_config" {
      for_each = local.is_large ? [2] : []
      content {
        availability_zone_count = zone_awareness_config.value
      }
    }
  }
  ebs_options {
    ebs_enabled = true
    volume_size = local.size.storage
    volume_type = "gp3"
  }
  vpc_options {
    subnet_ids         = slice(local.data_subnets, 0, local.is_large ? 2 : 1)
    security_group_ids = [aws_security_group.data.id]
  }
  encrypt_at_rest {
    enabled = true
  }
  node_to_node_encryption {
    enabled = true
  }
  domain_endpoint_options {
    enforce_https       = true
    tls_security_policy = "Policy-Min-TLS-1-2-PFS-2023-10"
  }
  access_policies = data.aws_iam_policy_document.search[0].json
}

data "aws_caller_identity" "me" {}

# Whoever can reach it may use it, and only the cluster can reach it.
data "aws_iam_policy_document" "search" {
  count = var.search ? 1 : 0
  statement {
    actions   = ["es:ESHttp*"]
    resources = ["arn:aws:es:${var.region}:${data.aws_caller_identity.me.account_id}:domain/${var.name}/*"]
    principals {
      type        = "AWS"
      identifiers = ["*"]
    }
  }
}
