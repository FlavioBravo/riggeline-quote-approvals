# Ridgeline Quote Approvals Test for Forward Deploy Engineer Position

## Repository

This project is the local working copy. Add the public GitHub URL here when it is published. This is a Full Stack Labs test.

## How to Run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
```

Start the stock mock with failures turned off for a deterministic demo. The default failure rate is 10 percent, which the client retries.

```bash
MOCK_FAILURE_RATE=0 python data-pack_platform/mock_stock_api.py
```

In a second shell, start the API and process the sample drafts:

```bash
source .venv/bin/activate
uvicorn src.main:app --reload
curl -X POST http://127.0.0.1:8000/quotes/process-samples
```

That writes `outputs/routing_results.json`. Review calls send `X-User-Id` (`S01` is a specialist, `U01` is the West regional manager, `U04` is the Central backup, `U05` is the VP).

```bash
curl http://127.0.0.1:8000/quotes -H "X-User-Id: S01"
curl -X POST http://127.0.0.1:8000/quotes/DQ-24101/approve -H "X-User-Id: S01"
```

Run the tests:

```bash
pytest
```

Copy `.env.example` to `.env` only when you need to override a setting. The example file lists names and leaves the values empty. Defaults point at the local SQLite file, `http://localhost:8080`, and Monday 12 October 2026 09:30 Central.

## Approach

Draft quotes are ingested from `data-pack_platform/draft_quotes.json`. Production would accept the same payload from the extraction service.

Pricing reads the nightly reporting export, loaded into SQLite at startup. A line uses the customer's contract price when `valid_from` <= today <= `valid_to`. Otherwise it uses list price. An expired contract still uses list price and adds a specialist flag. The draft's `proposed_discount_pct` is applied on top of that unit price. Nothing in this service writes to SAP. `submit_quote()` always refuses.

The decision that matters most: approval uses **effective discount**, `1 - (net total / list total)`, not the proposed percent. A contract price below list makes the effective discount larger than the discount the specialist typed, so a quote can move from specialist-only to a manager or the VP. On the sample file, DQ-24103 is proposed at 22 percent and prices out at 26.22 percent, so it goes to the VP. DQ-24106 is only 5 percent off, but the net total is $47,652, so it needs the Central manager, who is out on 12 October, and the backup `U04` approves.

Stock is read with `GET /v1/stock` on the local mock (`data-pack_platform/mock_stock_api.py`). The service does not read `stock_fixture.json` itself.

Routing rules live in `config/approval_rules.yml` and are read on every pass. People, regions, and out-of-office dates stay in the approver export. A specialist signs off on every non-duplicate quote. Above the specialist cap, or at a net total of $25,000 or more, the quote also goes to the customer's regional manager. Above 25 percent it goes to the VP of Sales, even when the total is also large. If that person is out today, the route uses `backup_approver_id`.

Duplicates are the same `rfq_id` and the same part, quantity, and unit within 24 hours. The later draft is `duplicate` and does not open a second approval.

Stubs, and what production would do:

- SAP writes are refused. Production keeps reading a replica or the nightly export and still does not write to SAP from this service. A person sends the quote after approval.
- The stock API is the local mock. Production points `STOCK_API_URL` at Ridgeline's hourly API.
- Draft extraction is the sample file.
- `REFERENCE_TIME` is fixed at `2026-10-12T09:30:00-05:00`. Production uses the current time.
- `PATCH /quotes/{draft_id}` returns 501. An edit would reprice, recheck stock, reroute, and write an audit row with before and after values.
- A status check stops a second decision in this one process. Production would add a row lock so two workers cannot approve the same quote.
- Identity is the `X-User-Id` header. Production would use the company identity provider and the same role rules.

## Reliability

Stock calls use a 2 second timeout, 3 attempts, and backoff that starts at 0.5 seconds. Those values are in the rules file. Timeouts and HTTP 503 responses are retried. When the attempts are used up, the quote is flagged `stock unavailable after retries` and routing continues. Quantities are not guessed.

A part missing from the stock API, or zero in every warehouse, is a specialist flag, not a hard stop. A stock reading older than 24 hours is flagged. The reporting export is flagged when it is older than 36 hours. The sample export is about 31.5 hours old, so it is still fresh. The sample clock is what makes the Central manager's out-of-office dates and the contract dates deterministic.

A duplicate does not create an approval request. Approve and reject check the current step: a quote specialist can only take the specialist step, and only `approver_id` can take the manager or VP step. A quote that is already approved, rejected, or a duplicate cannot be decided again.

Every route, approve, and reject writes an audit row with who, what, when, and the workflow status before and after.

## Production

```mermaid
flowchart TB
  sap[SAP]
  reporting[(ReportingReplica)]
  stockApi[HourlyStockAPI]
  extraction[ExtractionService]
  approval[QuoteApprovalService]
  rulesFile[ApprovalRules]
  store[(QuotesAndAudit)]
  specialist[QuoteSpecialist]
  manager[ManagerOrVP]

  sap -->|nightly read-only export| reporting
  sap -->|hourly snapshot| stockApi
  extraction -->|draft quotes| approval
  reporting -->|read| approval
  stockApi -->|read with retry| approval
  rulesFile --> approval
  approval --> store
  specialist -->|approve or reject| approval
  manager -->|approve or reject| approval
```

There is no arrow from the approval service back to SAP. SAP remains the system of record. This service reads the nightly replica and the hourly stock API, and it keeps its own quote and audit database.

-  Deploy the service next to the replica and the stock API, on Ridgeline's network. The sample runs as one process plus the mock. Production would be two or more instances behind a load balancer, with the quote database on Postgres and the rules in a table. The container gets the stock URL and the replica connection from the environment. It does not get SAP write credentials.
- Monitor the time from created_at on the draft to the final approval, and the age of the queue for each approver. That is the 4 to 6 hour wait this service is meant to shrink. Also monitor stock retries, quotes flagged unavailable, the share of specialist_only against approver_required, and failed decisions (403 and 409).
- Change a threshold in config/approval_rules.yaml and run the process again. Change who is out by updating approvers.csv on the next nightly export. A long-running worker in production would reload that file or a versioned rules table when it changes, with an effective date, and would not wait for a code release.
- With two more weeks: real SSO, an edit that reprices and reroutes, a notification when a quote sits with a manager, a versioned rules table with an effective date, and the outbox for any downstream system that must hear the decision. The screen and the message to the customer stay outside this service, after the person has approved.
