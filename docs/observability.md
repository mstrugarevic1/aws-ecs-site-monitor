# Observability

Terraform defines CloudWatch log groups for the API, scheduler, and worker containers.

Logs are JSON. The worker writes one line for each check with the monitor ID, job ID, host, status, and latency. Errors include the traceback in the `exception` field.

Prepared CloudWatch alarms cover:

- unhealthy ALB targets;
- API and worker running task counts;
- SQS oldest message age;
- DLQ visible messages;
- CPU and memory usage of the API and worker services;
- ALB 5xx errors.

The alarms have no actions. They do not send notifications and are visible only in CloudWatch.

The prepared dashboard includes ALB request/error/latency metrics, CPU and memory metrics for the API and worker services, and SQS queue depth/age/DLQ metrics.

In the December 2026 test, the DLQ alarm changed to `ALARM` after an invalid message reached the DLQ.
