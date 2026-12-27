# Stores Terraform state in S3. The bucket and key are passed to `terraform init`.

terraform {
  backend "s3" {}
}
