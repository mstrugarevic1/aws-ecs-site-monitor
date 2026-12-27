"""Creates the shared repository, queue and notifier used by the API, worker and scheduler.

Uses the AWS backends when all AWS settings are present, otherwise the in-memory ones.
"""

from app.backends import (
    InMemoryMonitorRepository,
    InMemoryQueueClient,
    LocalLoggingNotifier,
    MonitorRepository,
    NotificationPublisher,
    QueueClient,
)
from app.config import settings

repository: MonitorRepository
queue: QueueClient
notifier: NotificationPublisher

if settings.aws_runtime_enabled:
    from app.backends import DynamoDBMonitorRepository, SNSNotifier, SQSQueueClient

    repository = DynamoDBMonitorRepository(
        settings.monitors_table or "",
        settings.check_results_table or "",
        settings.aws_region or "",
        settings.result_ttl_days,
    )
    queue = SQSQueueClient(settings.queue_url or "", settings.aws_region or "")
    notifier = SNSNotifier(settings.alerts_topic_arn or "", settings.aws_region or "")
else:
    repository = InMemoryMonitorRepository()
    queue = InMemoryQueueClient()
    notifier = LocalLoggingNotifier()
