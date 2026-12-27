# Security Considerations

## Network

- The ALB is the only entry point. It accepts port 80 only from the CIDR blocks in `alb_ingress_cidrs`, which has no default.
- ECS tasks run in private subnets without public IPs. Outbound traffic uses the NAT Gateway, except DynamoDB traffic, which uses a gateway endpoint.
- API tasks accept traffic only from the ALB security group. Scheduler and worker tasks accept no inbound traffic.

## Monitored Targets

- Localhost, loopback, link-local, and multicast targets are always rejected.
- Private addresses are rejected unless `ALLOW_PRIVATE_TARGETS=true`.
- The API checks the URL when a monitor is saved. The checker also resolves the hostname before each request and checks every returned address.
- DNS rebinding is still possible. The HTTP client resolves the name again when it connects, so a DNS server can return a public address first and a private one second.
- Redirects are not followed, and the response body is not downloaded.

## Access and Data

- The API, scheduler, and worker have separate ECS task roles.
- GitHub Actions uses OIDC. No AWS access keys are stored in the repository.
- DynamoDB, SQS, and SNS use encryption at rest with AWS-managed keys.

## Current Limitations

- The API has no authentication or authorization. Anyone who can reach the ALB can change monitors.
- HTTPS, a domain, and an ACM certificate are not configured.
- The ECS task roles were tested on AWS. The GitHub deployment role has not been used for a deployment yet.
