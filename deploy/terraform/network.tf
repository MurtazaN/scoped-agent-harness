# A private VPC with no internet route. The task reaches AWS only through VPC endpoints:
#   - S3 (gateway, free): the results upload, and ECR's image layers, which ECR stores in S3;
#   - ecr.api and ecr.dkr (interface): pulling the image;
#   - logs (interface): the awslogs driver;
#   - bedrock-runtime (interface): the agent's and the judge's Converse calls.
# The task role's credentials come from the ECS agent inside the task, so no STS endpoint is needed.

locals {
  interface_services = ["ecr.api", "ecr.dkr", "logs", "bedrock-runtime"]
}

data "aws_availability_zones" "available" {
  state = "available"

  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

data "aws_vpc_endpoint_service" "interface" {
  for_each     = toset(local.interface_services)
  service      = each.key
  service_type = "Interface"
}

locals {
  # Zones that every interface endpoint is offered in, so each subnet can reach all four.
  usable_azs = sort(setintersection(
    data.aws_availability_zones.available.names,
    [for svc in data.aws_vpc_endpoint_service.interface : svc.availability_zones]...
  ))
  azs = slice(local.usable_azs, 0, min(var.az_count, length(local.usable_azs)))
}

resource "aws_vpc" "this" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true # interface endpoints' private DNS needs both

  tags = { Name = var.name }

  lifecycle {
    precondition {
      condition     = length(local.usable_azs) > 0
      error_message = "No availability zone in ${var.region} offers all of ${join(", ", local.interface_services)}."
    }
  }
}

resource "aws_subnet" "private" {
  count             = length(local.azs)
  vpc_id            = aws_vpc.this.id
  availability_zone = local.azs[count.index]
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index)

  tags = { Name = "${var.name}-private-${local.azs[count.index]}" }
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "${var.name}-private" }
}

resource "aws_route_table_association" "private" {
  count          = length(aws_subnet.private)
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

resource "aws_security_group" "task" {
  name        = "${var.name}-task"
  description = "The harness task: no inbound; HTTPS out to the VPC endpoints and S3."
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_egress_rule" "task_https" {
  security_group_id = aws_security_group.task.id
  description       = "HTTPS to the endpoints; the route table has no internet route, so nothing else is reachable"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_security_group" "endpoints" {
  name        = "${var.name}-endpoints"
  description = "Interface endpoints: HTTPS in from the harness task."
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "endpoints_from_task" {
  security_group_id            = aws_security_group.endpoints.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = aws_security_group.task.id
}

resource "aws_vpc_endpoint" "interface" {
  for_each            = toset(local.interface_services)
  vpc_id              = aws_vpc.this.id
  service_name        = data.aws_vpc_endpoint_service.interface[each.key].service_name
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.endpoints.id]
  private_dns_enabled = true

  tags = { Name = "${var.name}-${each.key}" }
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]

  tags = { Name = "${var.name}-s3" }
}
