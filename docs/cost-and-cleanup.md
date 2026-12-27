# Cost and Cleanup

Terraform describes a small demo environment.

## Cost

The NAT Gateway has an hourly cost and a data processing cost for each GB. The hourly cost applies even when the application is idle. Setting `single_nat_gateway = false` creates one NAT Gateway in each Availability Zone and multiplies the hourly cost.

The ALB, the public IPv4 addresses, and the two running Fargate tasks also cost money while the environment exists.

Choices that keep the cost low:

- one NAT Gateway by default;
- a free DynamoDB gateway endpoint, so this traffic does not use NAT;
- DynamoDB on-demand billing;
- SQS and SNS instead of a message broker;
- CloudWatch logs kept for 7 days and check results for 7 days;
- one API task and one worker task;
- only the last 10 images kept in ECR.

## Destroy the Environment

There is no destroy workflow. Run these steps from a trusted workstation with an AWS profile that can delete the resources. Use the values of the `aws-dev` GitHub environment variables.

1. Set the variables:

   ```bash
   export AWS_PROFILE=my-profile
   export AWS_REGION=us-east-1
   export NAME_PREFIX=aws-ecs-site-monitor-dev
   export TF_STATE_BUCKET=my-state-bucket
   export TF_STATE_KEY="$NAME_PREFIX/terraform.tfstate"
   export TF_LOCK_TABLE="$NAME_PREFIX-tf-locks"
   export TF_VAR_aws_region="$AWS_REGION"
   export TF_VAR_name_prefix="$NAME_PREFIX"
   export TF_VAR_alb_ingress_cidrs='["203.0.113.10/32"]'
   ```

2. Connect to the remote state:

   ```bash
   terraform -chdir=terraform/environments/dev init -reconfigure \
     -backend-config="bucket=$TF_STATE_BUCKET" \
     -backend-config="key=$TF_STATE_KEY" \
     -backend-config="region=$AWS_REGION" \
     -backend-config="dynamodb_table=$TF_LOCK_TABLE" \
     -backend-config="encrypt=true"
   ```

3. Delete the ECR repository with its images. Terraform cannot delete a repository that contains images:

   ```bash
   aws ecr delete-repository --repository-name "$NAME_PREFIX" --force
   ```

4. Review the plan and confirm. This also deletes all monitors and results:

   ```bash
   terraform -chdir=terraform/environments/dev destroy
   ```

5. Check in the AWS console that no NAT Gateway or Elastic IP remains.

The bootstrap resources are not part of this Terraform state: the state bucket, the lock table, the OIDC provider, the deployment role, and the GitHub environment. Delete them manually if you no longer need them. Other repositories in the same AWS account can use the same OIDC provider.
