# VPC, subnet and security group IDs, used by the ECS module.

output "vpc_id" {
  value = aws_vpc.this.id
}

output "public_subnet_ids" {
  value = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  value = aws_subnet.private[*].id

  # Tasks in these subnets need the NAT routes to pull images and reach AWS APIs.
  depends_on = [
    aws_route_table.private,
    aws_route_table_association.private,
    aws_route_table_association.public,
  ]
}

output "alb_security_group_id" {
  value = aws_security_group.alb.id
}

output "api_security_group_id" {
  value = aws_security_group.api.id
}

output "worker_security_group_id" {
  value = aws_security_group.worker.id
}

