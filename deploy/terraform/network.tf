# One network with three kinds of rooms. Only the load balancer is in the ones with a door to the
# street. The programs can go out, but nobody can come in. The data can't even go out.

data "aws_availability_zones" "all" {
  state = "available"
  # Without the small ones in other cities. They don't have everything that we need.
  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

locals {
  zones = slice(data.aws_availability_zones.all.names, 0, local.size.buildings)
  # The load balancer is in here. The chart lets it in, see networkPolicy in the production values.
  public_networks = "10.20.0.0/20"
}

resource "aws_vpc" "this" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}

# Nobody uses this group, so nobody should get anything from it by accident.
resource "aws_default_security_group" "nothing" {
  vpc_id = aws_vpc.this.id
}

resource "aws_subnet" "public" {
  for_each          = toset(local.zones)
  vpc_id            = aws_vpc.this.id
  availability_zone = each.key
  cidr_block        = cidrsubnet(local.public_networks, 4, index(local.zones, each.key))
  tags = {
    Name                     = "${var.name}-public-${each.key}"
    "kubernetes.io/role/elb" = "1"
  }
}

# These are the largest, because every pod gets an address of its own.
resource "aws_subnet" "private" {
  for_each          = toset(local.zones)
  vpc_id            = aws_vpc.this.id
  availability_zone = each.key
  cidr_block        = cidrsubnet("10.20.64.0/18", 2, index(local.zones, each.key))
  tags = {
    Name                              = "${var.name}-private-${each.key}"
    "kubernetes.io/role/internal-elb" = "1"
  }
}

resource "aws_subnet" "data" {
  for_each          = toset(local.zones)
  vpc_id            = aws_vpc.this.id
  availability_zone = each.key
  cidr_block        = cidrsubnet("10.20.16.0/20", 4, index(local.zones, each.key))
  tags              = { Name = "${var.name}-data-${each.key}" }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "${var.name}-public" }
}

resource "aws_route" "to_the_internet" {
  route_table_id         = aws_route_table.public.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.this.id
}

resource "aws_route_table_association" "public" {
  for_each       = aws_subnet.public
  subnet_id      = each.value.id
  route_table_id = aws_route_table.public.id
}

# The way out. A small installation has one, and it costs about 40 dollars a month. A large one has
# one in every building, so a building without power only takes itself down.
locals {
  exits = toset(local.is_large ? local.zones : slice(local.zones, 0, 1))
}

resource "aws_eip" "exit" {
  for_each = local.exits
  domain   = "vpc"
  tags     = { Name = "${var.name}-exit-${each.key}" }
}

resource "aws_nat_gateway" "exit" {
  for_each      = local.exits
  allocation_id = aws_eip.exit[each.key].id
  subnet_id     = aws_subnet.public[each.key].id
  depends_on    = [aws_internet_gateway.this]
  tags          = { Name = "${var.name}-${each.key}" }
}

resource "aws_route_table" "private" {
  for_each = toset(local.zones)
  vpc_id   = aws_vpc.this.id
  tags     = { Name = "${var.name}-private-${each.key}" }
}

resource "aws_route" "out" {
  for_each               = aws_route_table.private
  route_table_id         = each.value.id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.exit[local.is_large ? each.key : local.zones[0]].id
}

resource "aws_route_table_association" "private" {
  for_each       = aws_subnet.private
  subnet_id      = each.value.id
  route_table_id = aws_route_table.private[each.key].id
}

# Photos go straight to S3, and not through the exit, where every gigabyte costs money.
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [for table in aws_route_table.private : table.id]
  tags              = { Name = "${var.name}-s3" }
}

# One group for everything that keeps data. Only the cluster may knock, and only at these doors.
resource "aws_security_group" "data" {
  name        = "${var.name}-data"
  description = "PostgreSQL, Redis, Kafka and OpenSearch"
  vpc_id      = aws_vpc.this.id
  tags        = { Name = "${var.name}-data" }
}

resource "aws_vpc_security_group_ingress_rule" "from_the_cluster" {
  for_each = merge(
    { PostgreSQL = 5432, Redis = 6379 },
    var.tracking ? { Kafka = 9094 } : {},
    var.search ? { OpenSearch = 443 } : {},
  )
  security_group_id            = aws_security_group.data.id
  referenced_security_group_id = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
  description                  = "${each.key} from the cluster"
  ip_protocol                  = "tcp"
  from_port                    = each.value
  to_port                      = each.value
}

# Kafka's servers copy data to each other.
resource "aws_vpc_security_group_ingress_rule" "between_brokers" {
  count                        = var.tracking ? 1 : 0
  security_group_id            = aws_security_group.data.id
  referenced_security_group_id = aws_security_group.data.id
  description                  = "Between the servers of Kafka"
  ip_protocol                  = "-1"
}
