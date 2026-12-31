# Kubernetes, in the mode where AWS also looks after the servers: it adds them when pods wait,
# removes empty ones, and replaces each after three weeks at the latest. It also brings what makes
# load balancers and disks.

data "aws_iam_policy_document" "assume" {
  for_each = { cluster = "eks.amazonaws.com", servers = "ec2.amazonaws.com", pods = "pods.eks.amazonaws.com" }
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "Service"
      identifiers = [each.value]
    }
  }
}

resource "aws_iam_role" "cluster" {
  name               = "${var.name}-cluster"
  assume_role_policy = data.aws_iam_policy_document.assume["cluster"].json
}

resource "aws_iam_role_policy_attachment" "cluster" {
  for_each = toset([
    "AmazonEKSClusterPolicy",
    "AmazonEKSComputePolicy",
    "AmazonEKSBlockStoragePolicy",
    "AmazonEKSLoadBalancingPolicy",
    "AmazonEKSNetworkingPolicy",
  ])
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/${each.key}"
}

resource "aws_iam_role" "servers" {
  name               = "${var.name}-servers"
  assume_role_policy = data.aws_iam_policy_document.assume["servers"].json
}

resource "aws_iam_role_policy_attachment" "servers" {
  for_each   = toset(["AmazonEKSWorkerNodeMinimalPolicy", "AmazonEC2ContainerRegistryPullOnly"])
  role       = aws_iam_role.servers.name
  policy_arn = "arn:aws:iam::aws:policy/${each.key}"
}

resource "aws_kms_key" "secrets" {
  description             = "Encrypts Kubernetes secrets once more, inside of the cluster"
  enable_key_rotation     = true
  deletion_window_in_days = 14
}

resource "aws_eks_cluster" "this" {
  name                = var.name
  role_arn            = aws_iam_role.cluster.arn
  version             = "1.36"
  deletion_protection = local.is_large

  bootstrap_self_managed_addons = false
  enabled_cluster_log_types     = ["audit", "authenticator"]

  access_config {
    authentication_mode                         = "API"
    bootstrap_cluster_creator_admin_permissions = false # They're all in var.admins.
  }
  compute_config {
    enabled       = true
    node_pools    = ["general-purpose", "system"]
    node_role_arn = aws_iam_role.servers.arn
  }
  kubernetes_network_config {
    elastic_load_balancing {
      enabled = true
    }
  }
  storage_config {
    block_storage {
      enabled = true
    }
  }
  vpc_config {
    subnet_ids              = [for subnet in aws_subnet.private : subnet.id]
    endpoint_private_access = true
    endpoint_public_access  = true
    public_access_cidrs     = var.admin_networks
  }
  encryption_config {
    resources = ["secrets"]
    provider {
      key_arn = aws_kms_key.secrets.arn
    }
  }
  upgrade_policy {
    # Extended support costs six times as much. It's better to stay up to date.
    support_type = "STANDARD"
  }

  depends_on = [aws_iam_role_policy_attachment.cluster]
}

resource "aws_eks_access_entry" "admins" {
  for_each      = var.admins
  cluster_name  = aws_eks_cluster.this.name
  principal_arn = each.key
}

resource "aws_eks_access_policy_association" "admins" {
  for_each      = aws_eks_access_entry.admins
  cluster_name  = aws_eks_cluster.this.name
  principal_arn = each.value.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
  access_scope {
    type = "cluster"
  }
}

# How busy the pods are. Without it, Kubernetes doesn't know when to add some.
resource "aws_eks_addon" "metrics" {
  cluster_name = aws_eks_cluster.this.name
  addon_name   = "metrics-server"
}

# Writes the addresses of the chart's Ingress into Route 53.
resource "aws_eks_addon" "addresses" {
  cluster_name = aws_eks_cluster.this.name
  addon_name   = "external-dns"
  configuration_values = jsonencode({
    policy        = "sync"
    domainFilters = [var.domain]
    txtOwnerId    = var.name
  })
  pod_identity_association {
    role_arn        = aws_iam_role.addresses.arn
    service_account = "external-dns"
  }
}

resource "aws_iam_role" "addresses" {
  name               = "${var.name}-addresses"
  assume_role_policy = data.aws_iam_policy_document.assume["pods"].json
}

data "aws_iam_policy_document" "addresses" {
  statement {
    actions   = ["route53:ChangeResourceRecordSets", "route53:ListResourceRecordSets", "route53:ListTagsForResources"]
    resources = [aws_route53_zone.this.arn]
  }
  statement {
    actions   = ["route53:ListHostedZones"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "addresses" {
  name   = "route53"
  role   = aws_iam_role.addresses.id
  policy = data.aws_iam_policy_document.addresses.json
}
