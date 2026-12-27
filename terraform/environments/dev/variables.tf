# Inputs for the dev environment. See terraform.tfvars.example for sample values.

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "name_prefix" {
  type    = string
  default = "aws-ecs-site-monitor-dev"
}

variable "image_uri" {
  type        = string
  default     = "aws-ecs-site-monitor:local"
  description = "Future immutable ECR image URI tagged with a Git SHA."
}

variable "notification_email" {
  type        = string
  default     = ""
  description = "Optional future SNS email subscription. Do not commit personal email addresses."
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "public_subnet_cidrs" {
  type    = list(string)
  default = ["10.20.1.0/24", "10.20.2.0/24"]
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
  description = "CIDR blocks that can reach the ALB on port 80. The application has no authentication."

  validation {
    condition     = length(var.alb_ingress_cidrs) > 0 && alltrue([for cidr in var.alb_ingress_cidrs : can(cidrnetmask(cidr))])
    error_message = "Set at least one valid IPv4 CIDR block."
  }
}

variable "availability_zones" {
  type        = list(string)
  default     = []
  description = "Optional override. An empty list uses the first two available zones in the region."
}

variable "result_ttl_days" {
  type    = number
  default = 7
}
