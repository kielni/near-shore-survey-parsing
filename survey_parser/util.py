"""Read settings, scans from Google Drive, and read and append to Google Sheets."""

import json
import logging
from functools import lru_cache
from typing import Any, NamedTuple

import boto3
import gspread
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from gspread.utils import ValueInputOption, rowcol_to_a1
from gspread.worksheet import CellFormat

MODEL = "gpt-6-sol"

log = logging.getLogger(__name__)


class DriveFile(NamedTuple):
    """A file in Google Drive."""

    id: str
    name: str


@lru_cache
def get_parameter(name: str) -> str:
    """Return one of the parser's settings from Parameter Store."""
    result = boto3.client("ssm").get_parameter(
        Name=f"/survey-parser/{name}", WithDecryption=True
    )
    return result["Parameter"]["Value"]


def open_drive() -> Any:
    """Return a Google Drive client, signed in as the service account."""
    credentials = Credentials.from_service_account_info(
        json.loads(get_parameter("GOOGLE_SERVICE_ACCOUNT")),
        scopes=["https://www.googleapis.com/auth/drive.readonly"],
    )
    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def list_pdfs(folder_id: str) -> list[DriveFile]:
    """Return the PDFs in a Drive folder, oldest first."""
    drive = open_drive()
    result: Any = (
        drive.files()
        .list(
            q=f"'{folder_id}' in parents and mimeType = 'application/pdf'"
            " and trashed = false",
            orderBy="createdTime",
            pageSize=1000,
            fields="files(id, name)",
            # Needed to see files if the folder is on a shared drive.
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    return [DriveFile(file["id"], file["name"]) for file in result["files"]]


def open_spreadsheet(spreadsheet_id: str) -> gspread.Spreadsheet:
    """Return a spreadsheet, signed in as the service account."""
    credentials = Credentials.from_service_account_info(
        json.loads(get_parameter("GOOGLE_SERVICE_ACCOUNT")),
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    return gspread.authorize(credentials).open_by_key(spreadsheet_id)


def append_rows(
    worksheet: gspread.Worksheet,
    rows: list[list[str | float]],
    uncertain_cells: list[tuple[int, int]],
) -> None:
    """Write rows after the last filled cell in column A; highlight uncertain cells.

    uncertain_cells lists the cells to highlight, as indexes into
    rows: (2, 5) is rows[2][5]. Values are written as they are (RAW), so
    Sheets doesn't convert dates and times.
    """
    first_row = len(worksheet.col_values(1)) + 1
    missing = first_row + len(rows) - 1 - worksheet.row_count
    if missing > 0:
        # Sheets refuses to write past the last row of the grid.
        worksheet.add_rows(missing)
    worksheet.update(rows, f"A{first_row}", value_input_option=ValueInputOption.raw)
    log.info(f"wrote {len(rows)} to {worksheet.title} from row {first_row}")

    formats: list[CellFormat] = [
        {
            "range": rowcol_to_a1(first_row + row, column + 1),
            # Light yellow.
            "format": {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.8}},
        }
        for row, column in uncertain_cells
    ]
    if formats:
        worksheet.batch_format(formats)
