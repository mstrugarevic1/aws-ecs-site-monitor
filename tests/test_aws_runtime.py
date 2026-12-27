"""Tests for the DynamoDB, SQS and SNS backends, using a fake boto3."""

import importlib
import json
import logging
import sys
import types
from datetime import UTC, datetime
from typing import Any, cast

from app.config import Settings
from app.models import CheckJob, CheckResult, Monitor, MonitorStatus


class FakeAWSClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.messages: list[dict] = []

    def send_message(self, **kwargs) -> None:
        self.calls.append(("send_message", kwargs))

    def receive_message(self, **kwargs) -> dict:
        self.calls.append(("receive_message", kwargs))
        return {"Messages": self.messages}

    def delete_message(self, **kwargs) -> None:
        self.calls.append(("delete_message", kwargs))

    def change_message_visibility(self, **kwargs) -> None:
        self.calls.append(("change_message_visibility", kwargs))

    def publish(self, **kwargs) -> None:
        self.calls.append(("publish", kwargs))


def import_aws_runtime(fake_client: FakeAWSClient):
    boto3 = types.ModuleType("boto3")

    def client(*args: object, **kwargs: object) -> FakeAWSClient:
        return fake_client

    def resource(*args: object, **kwargs: object) -> None:
        return None

    cast(Any, boto3).client = client
    cast(Any, boto3).resource = resource
    dynamodb = types.ModuleType("boto3.dynamodb")
    conditions = types.ModuleType("boto3.dynamodb.conditions")

    def key(name: str) -> types.SimpleNamespace:
        return types.SimpleNamespace(eq=lambda value: (name, value))

    cast(Any, conditions).Key = key
    sys.modules["boto3"] = boto3
    sys.modules["boto3.dynamodb"] = dynamodb
    sys.modules["boto3.dynamodb.conditions"] = conditions
    return importlib.import_module("app.backends")


def test_settings_enable_aws_runtime_only_when_all_values_exist() -> None:
    assert not Settings().aws_runtime_enabled
    assert Settings(
        AWS_REGION="us-east-1",
        MONITORS_TABLE="monitors",
        CHECK_RESULTS_TABLE="results",
        QUEUE_URL="https://sqs.example/queue",
        ALERTS_TOPIC_ARN="arn:aws:sns:us-east-1:123:alerts",
    ).aws_runtime_enabled


async def test_sqs_queue_client_maps_jobs_and_receipts() -> None:
    fake = FakeAWSClient()
    runtime = import_aws_runtime(fake)
    client = runtime.SQSQueueClient("queue-url", "us-east-1")
    job = CheckJob(job_id="job-1", monitor_id="monitor-1")

    await client.send_check_job(job)
    fake.messages.append(
        {
            "ReceiptHandle": "receipt-1",
            "Body": job.model_dump_json(),
            "Attributes": {"ApproximateReceiveCount": "2"},
        }
    )
    message = await client.receive_one()
    await client.delete("receipt-1")
    await client.release("receipt-2")

    assert json.loads(fake.calls[0][1]["MessageBody"]) == {"job_id": "job-1", "monitor_id": "monitor-1"}
    assert message is not None
    assert message.receipt_handle == "receipt-1"
    assert message.receive_count == 2
    assert fake.calls[-2] == ("delete_message", {"QueueUrl": "queue-url", "ReceiptHandle": "receipt-1"})
    assert fake.calls[-1][1]["VisibilityTimeout"] == 0
    assert fake.calls[1][1]["WaitTimeSeconds"] == 10


async def test_sqs_invalid_body_is_logged_and_left_in_queue(caplog) -> None:
    fake = FakeAWSClient()
    client = import_aws_runtime(fake).SQSQueueClient("queue-url", "us-east-1")
    fake.messages.append({"MessageId": "message-1", "ReceiptHandle": "receipt-1", "Body": '{"secret": "value"}'})

    with caplog.at_level(logging.ERROR):
        assert await client.receive_one() is None

    assert [name for name, _ in fake.calls] == ["receive_message"]
    assert "message-1" in caplog.text
    assert "secret" not in caplog.text


async def test_sns_notifier_publishes_monitor_event() -> None:
    fake = FakeAWSClient()
    runtime = import_aws_runtime(fake)
    notifier = runtime.SNSNotifier("topic-arn", "us-east-1")

    await notifier.alert(
        Monitor(
            monitor_id="monitor-1",
            name="Example",
            url="https://example.com/health",
            expected_status=200,
            timeout_seconds=5,
            failure_threshold=3,
        )
    )

    assert fake.calls[0][0] == "publish"
    assert fake.calls[0][1]["TopicArn"] == "topic-arn"
    assert json.loads(fake.calls[0][1]["Message"])["event"] == "alert"


async def test_sns_subject_is_short_single_line_ascii() -> None:
    fake = FakeAWSClient()
    notifier = import_aws_runtime(fake).SNSNotifier("topic-arn", "us-east-1")
    name = ("Caf\u00e9\n\x07 " + "x" * 100)[:100]

    await notifier.recovery(make_monitor(name=name))

    subject = fake.calls[0][1]["Subject"]
    assert subject.startswith("Monitor recovery: Caf")
    assert len(subject) < 100
    assert all(" " <= char <= "~" for char in subject)
    assert json.loads(fake.calls[0][1]["Message"])["monitor"]["name"] == name


def make_monitor(monitor_id: str = "monitor-1", name: str = "Example") -> Monitor:
    return Monitor(
        monitor_id=monitor_id,
        name=name,
        url="https://example.com/health",
        expected_status=200,
        timeout_seconds=5,
        failure_threshold=3,
    )


def make_result(job_id: str) -> CheckResult:
    return CheckResult(
        monitor_id="monitor-1", checked_at=datetime(2026, 1, 1, tzinfo=UTC), job_id=job_id, status=MonitorStatus.up
    )


class FakeTable:
    """Returns one item per page, like a DynamoDB table with a very small page size."""

    def __init__(self, items: list[dict]) -> None:
        self.items = items
        self.calls: list[dict] = []
        self.deleted: list[dict] = []

    def scan(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        index = kwargs.get("ExclusiveStartKey", 0)
        response: dict[str, Any] = {"Items": self.items[index : index + 1]}
        if index + 1 < len(self.items):
            response["LastEvaluatedKey"] = index + 1
        return response

    query = scan

    def get_item(self, **kwargs) -> dict:
        return {}

    def delete_item(self, **kwargs) -> None:
        self.deleted.append(kwargs["Key"])


def make_repository(monitors: FakeTable, results: FakeTable):
    repository = import_aws_runtime(FakeAWSClient()).DynamoDBMonitorRepository
    instance = repository.__new__(repository)
    instance.monitors = monitors
    instance.results = results
    instance.result_ttl_days = 7
    return instance


async def test_dynamodb_list_monitors_reads_all_pages() -> None:
    table = FakeTable([make_monitor(f"monitor-{index}").model_dump(mode="json") for index in range(3)])

    monitors = await make_repository(table, FakeTable([])).list_monitors()

    assert [monitor.monitor_id for monitor in monitors] == ["monitor-0", "monitor-1", "monitor-2"]


async def test_dynamodb_delete_removes_results_from_all_pages() -> None:
    keys = [{"monitor_id": "monitor-1", "checked_at": f"2026-01-01T00:00:0{index}Z"} for index in range(3)]
    results = FakeTable(keys)

    await make_repository(FakeTable([]), results).delete("monitor-1")

    assert results.deleted == keys


async def test_dynamodb_result_exists_reads_only_job_id_from_all_pages() -> None:
    results = FakeTable([{"job_id": "job-1"}, {"job_id": "job-2"}])
    repository = make_repository(FakeTable([]), results)

    assert await repository.result_exists("monitor-1", "job-2") is True
    assert await repository.result_exists("monitor-1", "job-3") is False
    assert all(call["ProjectionExpression"] == "job_id" for call in results.calls)


async def test_dynamodb_list_results_stops_at_limit() -> None:
    results = FakeTable([make_result(f"job-{index}").model_dump(mode="json") for index in range(4)])

    listed = await make_repository(FakeTable([]), results).list_results("monitor-1", limit=2)

    assert [result.job_id for result in listed] == ["job-0", "job-1"]
    assert len(results.calls) == 2
