"""FastAPI application: the monitor API, health endpoints and dashboard.

Run with `python -m app.api`.
"""

from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import uuid4

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator

from app import runtime
from app.backends import InMemoryQueueClient, MonitorRepository, NotificationPublisher, QueueClient
from app.config import configure_logging, settings
from app.models import CheckJob, CheckResult, Monitor, validate_target_url
from app.worker import CheckClient, HttpChecker, WorkerService

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


class MonitorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str
    expected_status: int = Field(default=200, ge=100, le=599)
    timeout_seconds: int = Field(default=5, ge=1, le=30)
    failure_threshold: int = Field(default=3, ge=1, le=10)
    enabled: bool = True

    @field_validator("url")
    @classmethod
    def safe_url(cls, value: str) -> str:
        return validate_target_url(value)


class MonitorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    url: str | None = None
    expected_status: int | None = Field(default=None, ge=100, le=599)
    timeout_seconds: int | None = Field(default=None, ge=1, le=30)
    failure_threshold: int | None = Field(default=None, ge=1, le=10)
    enabled: bool | None = None

    @field_validator("*", mode="before")
    @classmethod
    def reject_null(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("must not be null")
        return value

    @field_validator("url")
    @classmethod
    def safe_url(cls, value: str | None) -> str | None:
        return validate_target_url(value) if value is not None else value


class ManualCheckResponse(BaseModel):
    job_id: str
    monitor_id: str
    status: str = "accepted"
    note: str = "Check job queued."


def get_repository(request: Request) -> MonitorRepository:
    return request.app.state.repository


def get_queue(request: Request) -> QueueClient:
    return request.app.state.queue


def get_notifier(request: Request) -> NotificationPublisher:
    return request.app.state.notifier


def get_checker(request: Request) -> CheckClient:
    return request.app.state.checker


RepositoryDep = Annotated[MonitorRepository, Depends(get_repository)]
QueueDep = Annotated[QueueClient, Depends(get_queue)]
NotifierDep = Annotated[NotificationPublisher, Depends(get_notifier)]
CheckerDep = Annotated[CheckClient, Depends(get_checker)]


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, repository: RepositoryDep):
    monitors = await repository.list_monitors()
    return templates.TemplateResponse(
        request, "dashboard.html", {"monitors": monitors, "today": datetime.now(UTC).date()}
    )


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(repository: RepositoryDep) -> dict[str, str]:
    if not await repository.ready():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="repository not ready")
    return {"status": "ready"}


@router.get("/version")
async def version() -> dict[str, str]:
    return {"name": settings.app_name, "version": settings.app_version}


@router.post("/api/v1/monitors", response_model=Monitor, status_code=status.HTTP_201_CREATED)
async def create_monitor(payload: MonitorCreate, repository: RepositoryDep):
    return await repository.create(Monitor(**payload.model_dump()))


@router.get("/api/v1/monitors", response_model=list[Monitor])
async def list_monitors(repository: RepositoryDep):
    return await repository.list_monitors()


@router.get("/api/v1/monitors/{monitor_id}", response_model=Monitor)
async def get_monitor(monitor_id: str, repository: RepositoryDep):
    monitor = await repository.get(monitor_id)
    if monitor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="monitor not found")
    return monitor


@router.patch("/api/v1/monitors/{monitor_id}", response_model=Monitor)
async def update_monitor(
    monitor_id: str,
    payload: MonitorUpdate,
    repository: RepositoryDep,
):
    changes = payload.model_dump(exclude_unset=True)
    monitor = await repository.update(monitor_id, changes)
    if monitor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="monitor not found")
    return monitor


@router.delete("/api/v1/monitors/{monitor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_monitor(monitor_id: str, repository: RepositoryDep):
    if not await repository.delete(monitor_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="monitor not found")


@router.post(
    "/api/v1/monitors/{monitor_id}/check",
    response_model=ManualCheckResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def request_manual_check(
    monitor_id: str,
    repository: RepositoryDep,
    queue: QueueDep,
    notifier: NotifierDep,
    checker: CheckerDep,
):
    monitor = await repository.get(monitor_id)
    if monitor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="monitor not found")
    job_id = str(uuid4())
    await queue.send_check_job(CheckJob(job_id=job_id, monitor_id=monitor_id))
    note = "Check job queued."
    if isinstance(queue, InMemoryQueueClient):
        await WorkerService(repository, queue, checker, notifier).process_next()
        note = "Check job processed."
    return ManualCheckResponse(job_id=job_id, monitor_id=monitor_id, note=note)


@router.get("/api/v1/monitors/{monitor_id}/results", response_model=list[CheckResult])
async def list_results(
    monitor_id: str,
    repository: RepositoryDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    if await repository.get(monitor_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="monitor not found")
    return await repository.list_results(monitor_id, limit)


def create_app(
    repository: MonitorRepository | None = None,
    queue: QueueClient | None = None,
    notifier: NotificationPublisher | None = None,
    checker: CheckClient | None = None,
) -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="Site Monitor",
        description=(
            "Lightweight HTTP endpoint monitoring application for websites, APIs, "
            "health-check endpoints, and HTTP-accessible services."
        ),
        version=settings.app_version,
    )
    app.state.repository = repository if repository is not None else runtime.repository
    app.state.queue = queue if queue is not None else runtime.queue
    app.state.notifier = notifier if notifier is not None else runtime.notifier
    app.state.checker = checker if checker is not None else HttpChecker()
    app.include_router(router)
    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run("app.api:app", host="0.0.0.0", port=8000)
