# Architecture

Site Monitor is one Python/FastAPI codebase packaged into one Docker image. The image can run in three roles: API, scheduler, or worker.

![Site Monitor AWS architecture](images/site-monitor-aws-architecture.png)

## Runtime Roles

- API service (Monitoring Task in the architecture diagram): serves the lightweight dashboard and monitor API, reads and writes monitor state, and enqueues manual checks.
- Scheduler task: scans enabled monitors and sends check jobs to the queue.
- Worker service (Checker Worker in the diagrams): receives queued jobs, runs HTTP checks, writes result history, updates monitor status, and publishes alert or recovery notifications.

## Network

- The VPC has two public and two private subnets in two Availability Zones.
- The ALB and the NAT Gateway are in the public subnets.
- The API, scheduler, and worker tasks are in the private subnets without public IPs.
- Each private subnet has its own route table. The default route goes to the NAT Gateway, which handles HTTP checks and traffic to SQS, SNS, ECR, and CloudWatch.
- DynamoDB traffic uses a gateway endpoint instead of NAT.
- By default, both private subnets share one NAT Gateway. Set `single_nat_gateway = false` to create one in each Availability Zone.

## Check Flow

![Site Monitor check flow](images/site-monitor-check-flow.png)

1. An EventBridge schedule starts the scheduler task every five minutes.
2. The scheduler reads the enabled monitors from DynamoDB and sends one check job for each to SQS.
3. The worker takes a job from SQS.
4. The worker sends an HTTP `GET` request to the website through the NAT Gateway.
5. The worker stores the result and updates the monitor in DynamoDB.
6. The worker publishes to SNS when a monitor reaches its failure threshold, and when it recovers after an alert.

Users add monitors through the API, which stores them in DynamoDB. A manual check skips steps 1 and 2: the API sends the job directly to SQS.

## Local Runtime

Local mode uses in-memory repository, queue, and notifier implementations. It requires no AWS credentials and is useful for API and service tests.

Each local process owns its own memory. Running API, scheduler, and worker as separate local processes does not create shared queue or repository state. Use the AWS-backed runtime when the roles need shared state.

## AWS Runtime

AWS mode is selected only when all required runtime variables are present:

- `AWS_REGION`
- `MONITORS_TABLE`
- `CHECK_RESULTS_TABLE`
- `QUEUE_URL`
- `ALERTS_TOPIC_ARN`

When those variables are set, the runtime uses DynamoDB, SQS, and SNS adapters. `app/runtime.py` makes this selection. It imports `boto3` only in AWS mode, so local tests do not need AWS credentials.

`RESULT_TTL_DAYS` sets how long DynamoDB keeps check results. Terraform sets it from `result_ttl_days`.
