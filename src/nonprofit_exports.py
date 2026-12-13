"""A small donor-report export service using Infrai storage and PDF generation."""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any, Callable


class InfraiError(RuntimeError):
    """A business response from Infrai that the caller should surface."""

    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.status = status


class InfraiClient:
    def __init__(self, key: str, base_url: str | None = None, opener: Callable[..., Any] | None = None):
        self.key = key
        if base_url is None:
            base_url = "https://api.infrai.cc/v1"
        self.base_url = base_url.rstrip("/")
        self.opener = opener or urllib.request.urlopen

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
        )
        for attempt in range(4):
            try:
                response = self.opener(request)
                status = getattr(response, "status", 200)
                raw = response.read()
            except urllib.error.HTTPError as error:
                status = error.code
                raw = error.read()
                if status >= 500 or status == 429:
                    if attempt < 3:
                        retry_after = error.headers.get("Retry-After")
                        time.sleep(float(retry_after) if retry_after else 2**attempt)
                        continue
                raise InfraiError("HTTP_ERROR", raw.decode("utf-8", "replace"), status)
            envelope = json.loads(raw.decode("utf-8"))
            if not envelope.get("ok"):
                detail = envelope.get("error") or {"message": "request rejected"}
                raise InfraiError(detail.get("code", "REQUEST_REJECTED"), detail, status)
            return envelope.get("data")
        raise RuntimeError("request retry budget exhausted")

    def create_bucket(self, name: str) -> Any:
        return self.call("POST", "/storage/bucket/create", {"name": name})

    def presign(self, bucket: str, key: str, body: dict[str, Any]) -> Any:
        return self.call("POST", f"/storage/object/presign/{bucket}/{key}", body)

    def generate_pdf(self, markdown: str, page_size: str = "A4") -> Any:
        return self.call("POST", "/pdf/generate", {
            "markdown": markdown,
            "page_size": page_size,
            "orientation": "portrait",
            "store": True,
        })


@dataclass(frozen=True)
class DonorReceipt:
    donor_name: str
    amount_cents: int
    received_on: str


@dataclass(frozen=True)
class VolunteerReminder:
    volunteer_name: str
    shift: str
    due_on: str


@dataclass(frozen=True)
class CampaignReport:
    campaign: str
    donors: int
    amount_cents: int


@dataclass(frozen=True)
class ExportRequest:
    export_name: str
    receipts: tuple[DonorReceipt, ...] = ()
    reminders: tuple[VolunteerReminder, ...] = ()
    campaigns: tuple[CampaignReport, ...] = ()


def choose_export(request: ExportRequest) -> str:
    """Choose the useful report shape: a campaign report has priority when present."""
    if request.campaigns:
        return "campaign-report"
    if request.receipts:
        return "donor-receipts"
    if request.reminders:
        return "volunteer-reminders"
    raise ValueError("an export needs at least one report row")


def csv_bytes(request: ExportRequest) -> bytes:
    kind = choose_export(request)
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    if kind == "campaign-report":
        writer.writerow(["campaign", "donors", "amount_cents"])
        writer.writerows((row.campaign, row.donors, row.amount_cents) for row in request.campaigns)
    elif kind == "donor-receipts":
        writer.writerow(["donor_name", "amount_cents", "received_on"])
        writer.writerows((row.donor_name, row.amount_cents, row.received_on) for row in request.receipts)
    else:
        writer.writerow(["volunteer_name", "shift", "due_on"])
        writer.writerows((row.volunteer_name, row.shift, row.due_on) for row in request.reminders)
    return output.getvalue().encode("utf-8")


def run_export(request: ExportRequest, client: InfraiClient, bucket: str = "nonprofit-exports") -> dict[str, Any]:
    client.create_bucket(bucket)
    key = f"{request.export_name}.csv"
    csv_data = csv_bytes(request)
    upload = client.presign(bucket, key, {
        "op": "put",
        "expires_seconds": 600,
        "content_type": "text/csv",
        "idempotency_key": f"export-{request.export_name}",
    })
    put_request = urllib.request.Request(
        upload["url"], data=csv_data, method="PUT", headers={"Content-Type": "text/csv"}
    )
    client.opener(put_request).read()
    row_count = csv_data.count(b"\n")
    markdown = f"# {request.export_name}\n\nRows: {row_count}\n"
    document = client.generate_pdf(markdown)
    download = client.presign(bucket, key, {
        "op": "get",
        "expires_seconds": 600,
        "response_disposition": f'attachment; filename="{key}"',
        "idempotency_key": f"download-{request.export_name}",
    })
    return {"kind": choose_export(request), "download_url": download["url"], "document": document}


def sample_request() -> ExportRequest:
    return ExportRequest(
        export_name="spring-campaign",
        campaigns=(CampaignReport("Spring appeal", 12, 185000),),
    )


if __name__ == "__main__":
    api_key = os.environ["INFRAI_API_KEY"]
    result = run_export(sample_request(), InfraiClient(api_key))
    print(json.dumps(result, indent=2))
