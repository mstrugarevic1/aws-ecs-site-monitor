# aws-ecs-site-monitor

Site Monitor checks websites and HTTP services and records their status and response time. It sends an alert when a site fails repeatedly and another message when it recovers.

You add a site through the API. Every five minutes, a scheduler puts one check job for each site in a queue. A worker takes each job, sends a request to the site, and compares the returned status code with the expected one. The latest status is on the dashboard. The application is written in Python with FastAPI, runs on Amazon ECS Fargate, and is defined in Terraform.

**Status:** This is a learning project. It was deployed to AWS and tested in December 2026, and then removed. The `Deploy` workflow has not been run yet; the test used Terraform from a local machine.

## Contents

- [Architecture](#architecture)
- [Dashboard](#dashboard)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [API](#api)
- [Deploy to AWS](#deploy-to-aws)
- [Limitations](#limitations)
- [Documentation](#documentation)

## Architecture

![Site Monitor AWS architecture](docs/images/site-monitor-aws-architecture.png)

The load balancer and NAT Gateway are in public subnets, and all ECS tasks are in private subnets without public IPs.

One Docker image runs in three roles:

| Role | Runs as | What it does |
|---|---|---|
| API | ECS service behind the load balancer | Serves the dashboard and the API, stores monitors, and queues manual checks |
| Scheduler | ECS task started by EventBridge | Queues one check for each enabled monitor |
| Worker | ECS service that reads from SQS | Sends the HTTP `GET` request, stores the result in DynamoDB, and publishes alerts to SNS |

## Dashboard

![Site Monitor dashboard](docs/images/site-monitor-dashboard.png)

The dashboard is read-only and shows the name, URL, status, and last check time; the other fields are available through the API.

## Quick Start

You need Python 3.12.

```bash
make install
make test
make run-api
```

Add a monitor:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/monitors \
  -H "Content-Type: application/json" \
  -d '{"name": "Example", "url": "https://example.com/"}'
```

Run a check with the `monitor_id` from the response, then open `http://127.0.0.1:8000/`:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/monitors/MONITOR_ID/check
```

List or delete monitors:

```bash
curl http://127.0.0.1:8000/api/v1/monitors
curl -X DELETE http://127.0.0.1:8000/api/v1/monitors/MONITOR_ID
```

## Configuration

| Field | Default | Limits |
|---|---|---|
| `name` | required | 1 to 100 characters |
| `url` | required | `http` or `https`; see [allowed targets](docs/security-considerations.md#monitored-targets) |
| `expected_status` | `200` | 100 to 599 |
| `timeout_seconds` | `5` | 1 to 30 |
| `failure_threshold` | `3` | 1 to 10 failed checks before an alert |
| `enabled` | `true` | `true` or `false` |

## API

The full API reference is at `/docs` when the application is running.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/monitors` | Add a monitor |
| `GET` | `/api/v1/monitors` | List monitors |
| `PATCH` | `/api/v1/monitors/{monitor_id}` | Change a monitor |
| `DELETE` | `/api/v1/monitors/{monitor_id}` | Delete a monitor and its results |
| `POST` | `/api/v1/monitors/{monitor_id}/check` | Run a check |
| `GET` | `/api/v1/monitors/{monitor_id}/results` | List results, newest first |

## Deploy to AWS

1. Run `scripts/bootstrap-deployment.sh` once to create the Terraform state storage and the GitHub deployment role.
2. Set the `ALB_INGRESS_CIDRS` variable in the `aws-dev` GitHub environment.
3. Run the `Deploy` workflow from `main`.

The [deployment guide](docs/deployment.md) has the commands. The NAT Gateway costs money every hour, even when the application is idle.

## Limitations

- There is no authentication and no HTTPS.
- There is one NAT Gateway by default, so outbound traffic depends on one Availability Zone.
- The schedule is the same for all monitors: every five minutes.
- Local processes do not share data.
- Checks cannot use custom headers or a request body.

## Documentation

- [Architecture](docs/architecture.md)
- [Local Development](docs/local-development.md)
- [Deployment](docs/deployment.md)
- [Observability](docs/observability.md)
- [Security Considerations](docs/security-considerations.md)
- [Cost and Cleanup](docs/cost-and-cleanup.md)
