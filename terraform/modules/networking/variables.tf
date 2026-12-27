# Inputs for the networking module.

variable "name_prefix" {
  type = string
}

variable "vpc_cidr" {
  type = string
}

variable "public_subnet_cidrs" {
  type = list(string)
}

variable "private_subnet_cidrs" {
  type    = list(string)
  default = ["10.20.11.0/24", "10.20.12.0/24"]
}

variable "single_nat_gateway" {
  type        = bool
  default     = true
  description = "Use one NAT Gateway for all private subnets. Set to false for one in each Availability Zone."
}

variable "alb_ingress_cidrs" {
  type        = list(string)
  description = "CIDR blocks that can reach the ALB on port 80."
}

variable "availability_zones" {
  type = list(string)
}

