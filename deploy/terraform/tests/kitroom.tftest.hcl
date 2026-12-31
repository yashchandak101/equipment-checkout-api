# terraform test: checks what would be built, without an AWS account and without building anything.
# The answers of AWS are made up here.

mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["ap-south-1a", "ap-south-1b", "ap-south-1c"] }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\": \"2012-10-17\", \"Statement\": []}" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/made-up" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:ap-south-1:123456789012:key/made-up" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:ap-south-1:123456789012:made-up" }
  }
  mock_resource "aws_msk_configuration" {
    defaults = { arn = "arn:aws:kafka:ap-south-1:123456789012:configuration/made-up", latest_revision = 1 }
  }
  mock_resource "aws_acm_certificate" {
    defaults = {
      arn = "arn:aws:acm:ap-south-1:123456789012:certificate/made-up"
      domain_validation_options = [{
        domain_name           = "kitroom.example.com"
        resource_record_name  = "_made-up.kitroom.example.com"
        resource_record_type  = "CNAME"
        resource_record_value = "_made-up.acm-validations.aws"
      }]
    }
  }
  mock_resource "aws_db_instance" {
    defaults = {
      master_user_secret = [{
        secret_arn    = "arn:aws:secretsmanager:ap-south-1:123456789012:secret:made-up"
        secret_status = "active"
        kms_key_id    = "made-up"
      }]
    }
  }
}

mock_provider "aws" {
  alias = "virginia"
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:123456789012:made-up" }
  }
}

variables {
  domain         = "kitroom.example.com"
  admins         = ["arn:aws:iam::123456789012:role/admin"]
  admin_networks = ["203.0.113.7/32"]
  alarm_email    = "someone@example.com"
}

run "nobody_reaches_the_data_from_the_internet" {
  command = plan
  variables {
    tracking = true
    search   = true
  }

  assert {
    condition     = !aws_db_instance.this.publicly_accessible
    error_message = "PostgreSQL has a public address."
  }
  assert {
    condition = alltrue([
      for rule in aws_vpc_security_group_ingress_rule.from_the_cluster :
      rule.cidr_ipv4 == null && rule.cidr_ipv6 == null
    ])
    error_message = "Someone from outside of the cluster can knock."
  }
  assert {
    condition     = toset([for rule in aws_vpc_security_group_ingress_rule.from_the_cluster : rule.from_port]) == toset([5432, 6379, 9094, 443])
    error_message = "Another door is open."
  }
}

run "everything_is_encrypted" {
  command = plan
  variables {
    tracking = true
    search   = true
  }

  assert {
    condition     = aws_db_instance.this.storage_encrypted && anytrue([for one in aws_db_parameter_group.this.parameter : one.name == "rds.force_ssl" && one.value == "1"])
    error_message = "PostgreSQL isn't encrypted, on its disk or on the way."
  }
  assert {
    condition     = aws_elasticache_replication_group.this.transit_encryption_enabled && aws_elasticache_replication_group.this.at_rest_encryption_enabled == "true"
    error_message = "Redis isn't."
  }
  assert {
    condition     = aws_msk_cluster.this[0].encryption_info[0].encryption_in_transit[0].client_broker == "TLS"
    error_message = "Kafka isn't."
  }
  assert {
    condition     = aws_opensearch_domain.this[0].domain_endpoint_options[0].enforce_https && aws_opensearch_domain.this[0].encrypt_at_rest[0].enabled
    error_message = "OpenSearch isn't."
  }
}

run "photos_are_private" {
  command = plan

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.photos.block_public_acls,
      aws_s3_bucket_public_access_block.photos.block_public_policy,
      aws_s3_bucket_public_access_block.photos.ignore_public_acls,
      aws_s3_bucket_public_access_block.photos.restrict_public_buckets,
    ])
    error_message = "Someone could make the bucket public."
  }
  assert {
    condition     = one(aws_s3_bucket_cors_configuration.photos.cors_rule).allowed_origins == toset(["https://kitroom.example.com"])
    error_message = "Other websites can use the bucket."
  }
}

run "a_large_one_survives_when_a_building_goes_dark" {
  command = plan
  variables {
    size     = "large"
    tracking = true
  }

  assert {
    condition     = length(aws_subnet.private) == 3 && length(aws_nat_gateway.exit) == 3
    error_message = "The programs share a building, or a way out."
  }
  assert {
    condition     = aws_db_instance.this.multi_az && aws_elasticache_replication_group.this.multi_az_enabled && aws_elasticache_replication_group.this.automatic_failover_enabled
    error_message = "There's only one PostgreSQL or Redis."
  }
  assert {
    condition     = aws_msk_cluster.this[0].number_of_broker_nodes == 3 && strcontains(aws_msk_configuration.this[0].server_properties, "min.insync.replicas = 2")
    error_message = "Kafka stops, or forgets something, without one of its servers."
  }
}

run "a_small_one_costs_as_little_as_possible" {
  command = plan

  assert {
    condition     = length(aws_nat_gateway.exit) == 1 && !aws_db_instance.this.multi_az && length(aws_msk_cluster.this) == 0 && length(aws_opensearch_domain.this) == 0
    error_message = "It has something that it doesn't need."
  }
  assert {
    # Even here, a mistake can be undone.
    condition     = aws_db_instance.this.deletion_protection && aws_db_instance.this.backup_retention_period >= 7
    error_message = "One wrong command, and the data is gone."
  }
  assert {
    condition     = aws_budgets_budget.month.limit_amount == "300"
    error_message = "Nobody hears about the bill."
  }
}

run "subnets_never_overlap" {
  command = plan
  variables {
    size = "large"
  }

  assert {
    condition = sort(concat(
      [for subnet in aws_subnet.public : subnet.cidr_block],
      [for subnet in aws_subnet.data : subnet.cidr_block],
      [for subnet in aws_subnet.private : subnet.cidr_block],
      )) == sort([
      "10.20.0.0/24", "10.20.1.0/24", "10.20.2.0/24",
      "10.20.16.0/24", "10.20.17.0/24", "10.20.18.0/24",
      "10.20.64.0/20", "10.20.80.0/20", "10.20.96.0/20",
    ])
    error_message = "The addresses changed. On a running installation that means building everything again."
  }
}

run "the_cluster_only_listens_to_its_admins" {
  command = plan

  assert {
    condition     = aws_eks_cluster.this.vpc_config[0].public_access_cidrs == toset(["203.0.113.7/32"])
    error_message = "Others can reach Kubernetes."
  }
  assert {
    condition     = !aws_eks_cluster.this.access_config[0].bootstrap_cluster_creator_admin_permissions && length(aws_eks_access_entry.admins) == 1
    error_message = "Someone who isn't on the list is an admin."
  }
}

run "the_whole_internet_is_no_office" {
  command = plan
  variables {
    admin_networks = ["0.0.0.0/0"]
  }
  expect_failures = [var.admin_networks]
}

run "there_are_only_two_sizes" {
  command = plan
  variables {
    size = "medium"
  }
  expect_failures = [var.size]
}
