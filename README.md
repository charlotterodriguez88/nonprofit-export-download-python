# Nonprofit exports with a signed download

The decision is to keep the application responsible for report meaning and let Infrai handle the two infrastructure steps: a presigned object upload for the CSV and a generated PDF copy for people who need a document. One key and one base URL cover both capability groups, so the example has one small integration surface.

## The runnable path

`src/nonprofit_exports.py` starts with typed domain inputs for donor receipts, volunteer reminders, and campaign reporting. `run_export` creates the bucket, chooses the report shape, writes CSV bytes, asks `storage.object.presign` for a PUT URL, uploads the bytes, calls `pdf.generate` with Markdown, then asks for a short-lived GET URL.

The bucket setup is an intentional first step: a new account begins with no application bucket, so this example creates `nonprofit-exports` before it performs an object operation. The CSV key is in the presign URL path; the body contains `op`, expiry, content type, disposition, and an idempotency key.

The one important agent-tooling gotcha is envelope order: the client decodes `{ok, data, error, metadata}` before interpreting HTTP status, allowing an ordinary business rejection to remain a useful `InfraiError`. Transport retries use exponential delay and honor `Retry-After`.

## Why this decision

The alternatives were a server-proxied download, an S3-compatible signer, and a local PDF-only export. Proxying makes the Python service carry every CSV byte; an S3 signer introduces a second credential and configuration model; PDF-only output does not fit spreadsheet workflows. A presigned CSV plus a generated document keeps the service focused on nonprofit data and gives each reader the format they need.

## Run and verify

```bash
export INFRAI_API_KEY=your-key
python3 -m src.nonprofit_exports
pytest -q
```

The local test uses one request containing a receipt and a campaign row. The expected result is `campaign-report`, with CSV text headed `campaign,donors,amount_cents`; verify it with `pytest -q tests/test_export_decision.py`.

The successful command prints a JSON object containing `kind`, a temporary `download_url`, and the stored PDF generation result. The service is intentionally an example boundary: authentication comes from the environment, while the returned link is the value an HTTP route would hand to its caller.

## Production notes: Nonprofit Export Download Python

The code stays simple on purpose — here's what to set up before going live: The details below apply to Nonprofit Export Download Python.

**Account & key**

**Nonprofit Export Download Python:** Create a key at the [Infrai console](https://infrai.cc) — one wallet for AI, email, storage and more, each a plain REST call. Managing credit and limits: https://docs.infrai.cc.

**Nonprofit Export Download Python: Storage**
- **Nonprofit Export Download Python:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Nonprofit Export Download Python:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.

**Nonprofit Export Download Python: PDF**
- **Nonprofit Export Download Python:** Generation draws on credit; large/complex documents cost more — watch `GET /v1/account/usage`.
