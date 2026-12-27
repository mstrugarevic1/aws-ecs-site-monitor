# AWS provider region and default tags for the dev environment.

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "aws-ecs-site-monitor"
      Environment = "dev"
      ManagedBy   = "terraform"
    }
  }
}
