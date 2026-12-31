# Prometheus watches the programs, from the inside. These alarms are about what AWS runs for us, and
# about the front door. They still work when the whole cluster is down, and Prometheus with it.

resource "aws_sns_topic" "alarms" {
  name              = "${var.name}-alarms"
  kms_master_key_id = aws_kms_key.alarms.key_id
}

resource "aws_sns_topic_subscription" "alarms" {
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

# CloudWatch may not use AWS's own key for this, so its messages would silently never arrive.
resource "aws_kms_key" "alarms" {
  description             = "Encrypts alarms on their way"
  enable_key_rotation     = true
  deletion_window_in_days = 14
  policy                  = data.aws_iam_policy_document.alarms_key.json
}

data "aws_iam_policy_document" "alarms_key" {
  statement {
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.me.account_id}:root"]
    }
  }
  statement {
    actions   = ["kms:Decrypt", "kms:GenerateDataKey*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }
  }
}

locals {
  database = { DBInstanceIdentifier = aws_db_instance.this.identifier }
  redis    = { CacheClusterId = "${aws_elasticache_replication_group.this.id}-001" }
  alarms = {
    database-is-busy = {
      about     = "PostgreSQL's processor has been over 80 percent for 15 minutes."
      namespace = "AWS/RDS", metric = "CPUUtilization", of = local.database
      above     = true, limit = 80, minutes = 15
    }
    database-is-nearly-full = {
      about     = "PostgreSQL has less than 5 GB left. AWS adds more, but not more than ten times."
      namespace = "AWS/RDS", metric = "FreeStorageSpace", of = local.database
      above     = false, limit = 5 * 1024 * 1024 * 1024, minutes = 5
    }
    database-has-many-visitors = {
      about     = "PostgreSQL has more than 150 connections. See connections-run-out in the runbooks."
      namespace = "AWS/RDS", metric = "DatabaseConnections", of = local.database
      above     = true, limit = 150, minutes = 5
    }
    redis-is-nearly-full = {
      about     = "Redis uses more than 80 percent of its memory."
      namespace = "AWS/ElastiCache", metric = "DatabaseMemoryUsagePercentage", of = local.redis
      above     = true, limit = 80, minutes = 10
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each            = local.alarms
  alarm_name          = "${var.name}-${each.key}"
  alarm_description   = each.value.about
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.of
  statistic           = "Average"
  comparison_operator = each.value.above ? "GreaterThanThreshold" : "LessThanThreshold"
  threshold           = each.value.limit
  period              = 60
  evaluation_periods  = each.value.minutes
  # If AWS stops telling us, that's a reason to look too.
  treat_missing_data = "breaching"
  alarm_actions      = [aws_sns_topic.alarms.arn]
  ok_actions         = [aws_sns_topic.alarms.arn]
}

# --- From the outside ---------------------------------------------------------------------------

# Several places in the world ask the API every half minute whether it can work. For a yes, the
# address, the certificate, the load balancer, the cluster and PostgreSQL all have to be fine.
resource "aws_route53_health_check" "front_door" {
  type              = "HTTPS"
  fqdn              = "api.${var.domain}"
  port              = 443
  resource_path     = "/api/v1/health/ready/"
  request_interval  = 30
  failure_threshold = 3
  tags              = { Name = var.domain }
}

resource "aws_sns_topic" "front_door" {
  provider = aws.virginia
  name     = "${var.name}-front-door"
}

resource "aws_sns_topic_subscription" "front_door" {
  provider  = aws.virginia
  topic_arn = aws_sns_topic.front_door.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

resource "aws_cloudwatch_metric_alarm" "front_door" {
  provider            = aws.virginia
  alarm_name          = "${var.name}-nobody-gets-in"
  alarm_description   = "https://api.${var.domain} doesn't answer. See nobody-gets-in in the runbooks."
  namespace           = "AWS/Route53"
  metric_name         = "HealthCheckStatus"
  dimensions          = { HealthCheckId = aws_route53_health_check.front_door.id }
  statistic           = "Minimum"
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  period              = 60
  evaluation_periods  = 2
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.front_door.arn]
  ok_actions          = [aws_sns_topic.front_door.arn]
}

# --- Money --------------------------------------------------------------------------------------

# A mistake in the cloud costs money every hour, so someone has to hear about it before the bill.
resource "aws_budgets_budget" "month" {
  name         = var.name
  budget_type  = "COST"
  limit_amount = tostring(var.budget)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = { ACTUAL = 80, FORECASTED = 100 }
    content {
      notification_type          = notification.key
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      comparison_operator        = "GREATER_THAN"
      subscriber_email_addresses = [var.alarm_email]
    }
  }
}
