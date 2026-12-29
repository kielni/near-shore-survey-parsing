"""Test the daily run from start to finish.

Uses a real scan and the response OpenAI gave for it (tests/data/), so only
the calls to outside services are replaced.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock

import app
import pytest
import transcribe
import util
from fronds.rows import COLUMNS
from openai.types.responses import Response

DATA = Path("tests/data")

PARAMETERS = {
    "OPENAI_API_KEY": "key",
    "GOOGLE_SERVICE_ACCOUNT": "{}",
    "SLACK_WEBHOOK_URL": "https://slack.example",
    "S3_BUCKET": "bucket",
    "FRONDS_SCAN_FOLDER_ID": "folder",
    "FRONDS_SPREADSHEET_ID": "spreadsheet",
    "FRONDS_RESULTS_SHEET": "fronds",
}


def read_parameter(Name: str, WithDecryption: bool) -> dict[str, dict[str, str]]:
    """Return a setting in the shape Parameter Store does."""
    return {"Parameter": {"Value": PARAMETERS[Name.removeprefix("/survey-parser/")]}}


def test_parse_all(monkeypatch: pytest.MonkeyPatch) -> None:
    """A new scan goes from Drive through OpenAI to S3, Sheets and Slack."""
    responses = json.loads((DATA / "responses.json").read_text())
    aws, openai, slack = MagicMock(), MagicMock(), MagicMock()
    aws.get_parameter.side_effect = read_parameter
    openai.responses.create.side_effect = [Response.construct(**r) for r in responses]
    slack.return_value.is_error = False

    # Drive holds one scan already in the parsed worksheet, and a new one.
    drive = MagicMock()
    drive_files = drive.files.return_value
    drive_files.list.return_value.execute.return_value = {
        "files": [{"id": "old", "name": "old.pdf"}, {"id": "new", "name": "scan.pdf"}]
    }
    pdf = (DATA / "scan.pdf").read_bytes()
    drive_files.get_media.return_value.execute.return_value = pdf

    # The results worksheet has 10 rows, so the new ones start at row 11.
    sheets, results, parsed = MagicMock(), MagicMock(), MagicMock()
    worksheets = {"fronds": results, "parsed": parsed}
    sheets.open_by_key.return_value.worksheet.side_effect = worksheets.get
    results.col_values.return_value = ["plant"] * 10
    parsed.col_values.return_value = ["file_id", "old"]
    results.row_count = parsed.row_count = 1000

    monkeypatch.setattr(app.boto3, "client", MagicMock(return_value=aws))
    monkeypatch.setattr(transcribe, "OpenAI", MagicMock(return_value=openai))
    monkeypatch.setattr(app.httpx, "post", slack)
    monkeypatch.setattr(util, "Credentials", MagicMock())
    monkeypatch.setattr(util, "build", MagicMock(return_value=drive))
    monkeypatch.setattr(util.gspread, "authorize", MagicMock(return_value=sheets))

    app.parse_all()

    # Drive: looks in the scans folder and downloads only the new scan.
    assert "'folder' in parents" in drive_files.list.call_args.kwargs["q"]
    drive_files.get_media.assert_called_once()
    assert drive_files.get_media.call_args.kwargs["fileId"] == "new"
    # OpenAI and S3: one request per page, and the whole responses saved.
    assert openai.responses.create.call_count == len(responses)
    assert aws.put_object.call_args.kwargs["Bucket"] == "bucket"
    assert json.loads(aws.put_object.call_args.kwargs["Body"]) == responses
    # Sheets: adds 33 rows (32 fronds, and a plant with no lengths), highlights
    # uncertain cells such as plant 7's time, and records the scan.
    sheets.open_by_key.assert_called_with("spreadsheet")
    results.update.assert_called_once()
    rows, start = results.update.call_args.args
    assert start == "A11"
    assert len(rows) == 33
    assert all(len(row) == len(COLUMNS) for row in rows)
    # The model read this date as "2026 12-14".
    assert {row[COLUMNS.index("date")] for row in rows} == {"20261214"}
    highlights = results.batch_format.call_args.args[0]
    assert "K27" in [highlight["range"] for highlight in highlights]
    parsed.update.assert_called_once()
    (line,), start = parsed.update.call_args.args
    assert start == "A3"
    assert line[:2] == ["new", "scan.pdf"]
    # Slack: one summary.
    slack.assert_called_once()
