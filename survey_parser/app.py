"""Parse new survey scans from Google Drive into Google Sheets.

Run once a day as a Lambda function.
  - find the scans that aren't in the spreadsheet's parsed worksheet
  - transcribe with OpenAI
  - save OpenAI's responses to S3
  - append the rows to the results worksheet
  - add the scan to the parsed worksheet
  - post a summary to Slack

The parser leaves a failed scan out of the parsed worksheet, so the next
run tries it again.

Run locally:

    uv run python app.py
"""

import json
import logging
from datetime import datetime
from typing import Any

import boto3
import httpx
from fronds.rows import ParsedScan, build_rows
from fronds.schema import FrondPage
from openai import OpenAIError
from openai.types.responses import Response
from pydantic import ValidationError
from transcribe import render_pages, transcribe_page
from util import (
    DriveFile,
    append_rows,
    get_parameter,
    list_pdfs,
    open_drive,
    open_spreadsheet,
)

log = logging.getLogger(__name__)
logging.getLogger().setLevel(logging.INFO)
# httpx logs every URL at INFO; don't want to log the Slack webhook URL
logging.getLogger("httpx").setLevel(logging.WARNING)


PARSED_WORKSHEET = "parsed"
# max Lambda run time is 15 minutes; parse only this PDFs per run
MAX_SCANS = 10


class ScanError(Exception):
    """A scan that can't be parsed, with the reason in words for the lab."""


def find_new_scans() -> list[DriveFile]:
    """Return the scans in the Drive folder that have not been parsed."""
    # load already parsed file ids
    spreadsheet = open_spreadsheet(get_parameter("FRONDS_SPREADSHEET_ID"))
    worksheet = spreadsheet.worksheet(PARSED_WORKSHEET)
    parsed_ids = {str(file_id) for file_id in worksheet.col_values(1)[1:]}

    folder_id = get_parameter("FRONDS_SCAN_FOLDER_ID")
    scans = [scan for scan in list_pdfs(folder_id) if scan.id not in parsed_ids]
    log.info(f"found {len(scans)} new scans to parse")
    return scans


def parse_scan(scan: DriveFile, schema: type[FrondPage]) -> list[FrondPage]:
    """Download a scan, transcribe it with OpenAI and return its pages.

    Save the complete responses to S3 before checking them against the
    schema, so a response that fails the check is kept.
    """
    log.info(f"downloading {scan} for parsing")
    pdf = (
        open_drive().files().get_media(fileId=scan.id, supportsAllDrives=True).execute()
    )
    responses: list[Response] = []
    try:
        pdf_pages = render_pages(pdf)
        for idx, png in enumerate(pdf_pages):
            log.info(f"transcribe page {idx + 1}/{len(pdf_pages)}")
            responses.append(transcribe_page(png, schema))
    except OpenAIError as error:
        log.error(f"{scan.name}: {error}")
        raise ScanError("OpenAI didn't answer") from error
    key = f"openai/{scan.id}.json"
    boto3.client("s3").put_object(
        Bucket=get_parameter("S3_BUCKET"),
        Key=key,
        Body=json.dumps([response.to_dict(mode="json") for response in responses]),
        ContentType="application/json",
    )
    log.info(f"uploaded results to {key}")
    try:
        pages = [schema.model_validate_json(r.output_text) for r in responses]
        log.info(f"parsed {len(pages)} into schema")
    except ValidationError as error:
        log.error(f"{scan}: {error}")
        raise ScanError("OpenAI's answer was incomplete") from error
    return pages


def save_results(
    results: ParsedScan,
) -> None:
    """Add parsed results to the spreadsheet."""
    spreadsheet = open_spreadsheet(get_parameter("FRONDS_SPREADSHEET_ID"))
    worksheet = spreadsheet.worksheet(get_parameter("FRONDS_RESULTS_SHEET"))
    append_rows(worksheet, results.rows, results.uncertain_cells)

    worksheet = spreadsheet.worksheet(PARSED_WORKSHEET)
    source = results.source
    now = datetime.now().isoformat()
    line: list[str | float] = [source.id, source.name, now, len(results.rows)]
    append_rows(worksheet, [line], [])


def post_summary(messages: list[str]) -> None:
    """Post the run's summary to the Slack channel behind a webhook URL."""
    if not messages:
        messages = ["No new scans"]
    response = httpx.post(
        get_parameter("SLACK_WEBHOOK_URL"), json={"text": "\n".join(messages)}
    )
    # Not raise_for_status: its message includes the URL, which is a secret.
    if response.is_error:
        log.error(f"Slack returned {response.status_code}: {response.text}")


def parse_all() -> None:
    """Parse the new frond scans and post a summary to Slack."""
    scans = find_new_scans()
    messages: list[str] = []
    for scan in scans[:MAX_SCANS]:
        try:
            results = build_rows(scan, parse_scan(scan, FrondPage))
            log.info(f"parsed {len(results.rows)} rows from {scan.name}")
            if not results.rows:
                raise ScanError("no plants were found on the sheet")
            save_results(results)
            messages.append(results.summary())
        except ScanError as error:
            messages.append(f"{scan.name}: {error}")
        except Exception:
            log.exception(f"{scan.name}: unexpected error")
            messages.append(f"{scan.name}: unexpected error; check logs")
    post_summary(messages)


def handler(event: dict[str, Any], context: Any) -> None:
    """Run the parser; Lambda calls this on the daily schedule."""
    parse_all()


def e2e():
    scans = find_new_scans()
    print(scans)
    scan = scans[0]
    results = build_rows(scan, parse_scan(scan, FrondPage))
    save_results(results)
    print(results.summary())


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(message)s")

    # parse_all()
    e2e()
