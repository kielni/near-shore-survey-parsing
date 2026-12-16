"""Convert the model's transcription of a frond sheet to spreadsheet rows.

The model transcribes each cell as written; this module applies the sheet's
conventions ("E" is 11, "*" marks a broken stipe, dashes are 0) and builds
one row per frond, in the layout of the lab's fronds_pull_down_long worksheet.

A cell is uncertain, and highlighted in the results worksheet, if the model
lists its field as uncertain, if the conversion had to guess, or if the
cell has text but no value could be read from it.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import date
from difflib import get_close_matches

from util import MODEL, DriveFile

from fronds.schema import FrondPage, FrondRow

log = logging.getLogger(__name__)

# Columns of the results worksheet, in order.
COLUMNS = [
    "name_of_data_enterer",
    "site",
    "site_type",
    "zone",
    "date",
    "observer",
    "buddy",
    "depth_units",
    "plant_ID",
    "depth",
    "time",
    "total_frond",
    "number_grn",
    "number_ylw",
    "number_wht",
    "number_blk",
    "number_blue",
    "frond",
    "frond_length",
    "damaged_stipe",
    "notes",
]


@dataclass
class Site:
    """A survey site. The type and zone aren't on the form."""

    code: str
    site_type: str
    zone: str


SITES = [
    Site("BR01D", "BAR", "Deep"),
    Site("KF01DC", "FOR", "Shallow"),
    Site("KF01S", "FOR", "Shallow"),
    Site("KF02D", "FOR", "Deep"),
    Site("KF02S", "FOR", "Shallow"),
    Site("KF03S", "FOR", "Shallow"),
    Site("NABR01", "FOR", "Shallow"),
    Site("NABR02", "FOR", "Shallow"),
    Site("SQPT01", "FOR", "Shallow"),
    Site("SQPT02", "FOR", "Shallow"),
]

# Spellings of the same tag color. Any other color keeps its own spelling.
TAG_COLOR_ALIASES = {
    "green": "grn",
    "yellow": "ylw",
    "white": "wht",
    "black": "blk",
    "bk": "blk",
}


@dataclass
class Cell:
    """One spreadsheet value and whether it is uncertain."""

    value: str | float | None = None
    uncertain: bool = False

    def text(self) -> str:
        """Return the value as written to the spreadsheet (7.0 as "7")."""
        if self.value is None:
            return ""
        return self.value if isinstance(self.value, str) else f"{self.value:g}"


@dataclass
class ParsedScan:
    """The spreadsheet rows for one scan.

    source is the scan's file in Google Drive.
    uncertain_cells lists the cells to highlight, as indexes into
    rows: (2, 5) is rows[2][5]. unwritten_colors are the tag colors with
    counts on the sheet but no column in the results worksheet. plants is
    the number of plants written.
    """

    source: DriveFile
    rows: list[list[str]] = field(default_factory=list)
    uncertain_cells: list[tuple[int, int]] = field(default_factory=list)
    unwritten_colors: set[str] = field(default_factory=set)
    plants: int = 0

    def summary(self) -> str:
        """Return the scan's name and plant and row counts, as a line for Slack."""
        summary = f"{self.source.name}: {self.plants} plants, {len(self.rows)} rows"
        if self.unwritten_colors:
            colors = ", ".join(sorted(self.unwritten_colors))
            summary += f"; tag counts not written, no column for: {colors}"
        return summary


def parse_number(text: str) -> tuple[float | None, bool]:
    """Read a number using the sheet conventions.

    Returns the value and whether it was a guess. "-", "Ø" and "0" are 0;
    "E" is 11, alone or as the integer part ("E.3" and "E3" are 11.3).
    """
    text = text.strip().replace(",", ".").replace("..", ".")
    if not text:
        return None, False
    if text in {"-", "–", "—", "Ø", "ø", "Φ", "φ", "O", "o"}:
        return 0.0, False
    if text.upper() == "E":
        return 11.0, False
    guess = False
    # 0 read as the letter O inside a number ("E.O" for E.0).
    if re.fullmatch(r"[\dEeOo.]+", text) and re.search(r"[Oo]", text):
        text = re.sub(r"[Oo]", "0", text)
        guess = True
    match = re.fullmatch(r"[Ee]\.?(\d)", text)
    if match:
        return 11 + int(match.group(1)) / 10, guess
    try:
        return float(text), guess
    except ValueError:
        return None, False


def read_cell(text: str, value: str | float | None, uncertain: bool) -> Cell:
    """Return a cell, also uncertain if it has text but no value."""
    return Cell(value, uncertain or (value is None and text.strip() != ""))


def parse_count(text: str, uncertain: bool) -> Cell:
    """Read a whole number, such as a stipe or tag count."""
    value, guess = parse_number(text)
    if value is not None and not value.is_integer():
        value = None
    return read_cell(text, value, uncertain or guess)


def parse_rep(text: str, uncertain: bool) -> Cell:
    """Read a plant ID, ignoring a tick mark read as a letter ("J 1")."""
    cell = parse_count(text, uncertain)
    numbers = re.findall(r"\d+", text)
    if cell.value is None and len(numbers) == 1:
        return Cell(float(numbers[0]), True)
    return cell


def parse_length(text: str, uncertain: bool) -> tuple[Cell, Cell]:
    """Read a frond length in meters and whether its stipe is damaged.

    "*" anywhere marks a damaged stipe. A leading or trailing "x" or "+" is
    probably a misread "*", so it counts too, as a guess. A length over 31
    with no decimal point lost it ("150" is 15.0), also a guess.
    """
    if not text.strip():
        return Cell(), Cell()
    damaged = "*" in text
    number = text.replace("*", "").strip()
    guess = False
    if re.fullmatch(r"[xX+].+|.+[xX+]", number):
        damaged = True
        guess = True
        number = number.strip("xX+ ")
    value, number_guess = parse_number(number)
    guess = guess or number_guess
    if value is not None and "." not in number and value > 31:
        value = float(f"{number[:-1]}.{number[-1]}")
        guess = True
    uncertain = uncertain or guess
    damaged_cell = Cell("yes" if damaged else "no", uncertain)
    return read_cell(text, value, uncertain), damaged_cell


def parse_depth(text: str, uncertain: bool) -> tuple[Cell, Cell]:
    """Read a depth, and the unit if one is written with it ("29ft")."""
    text = text.strip()
    unit = Cell()
    value, guess = parse_number(re.sub(r"[A-Za-z]+$", "", text))
    uncertain = uncertain or guess
    if re.search(r"f(ee)?t", text, re.IGNORECASE):
        unit = Cell("Feet", uncertain)
    elif re.search(r"\d\s*m$", text, re.IGNORECASE):
        unit = Cell("Meters", uncertain)
    return read_cell(text, value, uncertain), unit


def parse_time(text: str) -> str | None:
    """Read a 24-hour time ("1045", "945", "12:21") as HH:MM.

    Elapsed times ("27 min") and anything else unreadable give None.
    """
    match = re.fullmatch(r"(\d{1,2}):?(\d{2})", text.strip())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def parse_date(text: str) -> str | None:
    """Read a date ("260729", "20260729", "8/26/26", "7/20/2026") as YYYYMMDD."""
    text = text.strip()
    if re.fullmatch(r"[\d.\s]+", text):
        text = re.sub(r"[.\s]", "", text)
    if re.fullmatch(r"\d{6}", text):
        year, month, day = f"20{text[:2]}", text[2:4], text[4:]
    elif re.fullmatch(r"\d{8}", text):
        year, month, day = text[:4], text[4:6], text[6:]
    elif match := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", text):
        month, day, year = match.groups()
        year = year if len(year) == 4 else f"20{year}"
    else:
        return None
    try:
        return date(int(year), int(month), int(day)).strftime("%Y%m%d")
    except ValueError:
        return None


def parse_site(text: str) -> tuple[str | None, bool]:
    """Read a site code such as SQPT01, KF01S or BR01D.

    Returns the code and whether it was a guess. Letters read in place of
    digits are corrected ("BROID" is BR01D), then the code is matched to the
    closest known site. A well-formed code close to no known site is kept,
    as a guess, since it may be a new site.
    """
    text = re.sub(r"\s", "", text).upper()
    guess = False
    match = re.fullmatch(r"([A-Z]{2,4}?)([0-9OILZ]{2})([SD]?)", text)
    if match:
        letters, digits, zone = match.groups()
        fixed = digits.translate(str.maketrans("OILZ", "0112"))
        text = f"{letters}{fixed}{zone}"
        guess = fixed != digits
    codes = [site.code for site in SITES]
    if text in codes:
        return text, guess
    # A cutoff of 0.6 accepts about two wrong characters in a 5-6 letter code.
    close = get_close_matches(text, codes, n=1, cutoff=0.6)
    if close:
        return close[0], True
    return (text, True) if match else (None, False)


def read_site(page: FrondPage) -> Cell:
    """Read a page's site, from the OBS/BUD box if the SITE box has none.

    Names in the OBS/BUD box can look like a misread code, so a code found
    there needs at least one digit.
    """
    texts = [page.site]
    texts += [t for t in re.split(r"[/,;\s]+", page.obsbud) if re.search(r"\d", t)]
    for text in texts:
        site, guess = parse_site(text)
        if site is not None:
            return Cell(site, guess)
    return Cell(None, True)


def page_cells(page: FrondPage) -> dict[str, Cell]:
    """Return the cells every row of a page shares, read from its header.

    A site or date that can't be read stays blank and is uncertain.
    """
    site = read_site(page)
    details = next((s for s in SITES if s.code == site.value), Site("", "", ""))
    survey_date = parse_date(page.date)
    return {
        "site": site,
        "site_type": Cell(details.site_type),
        "zone": Cell(details.zone),
        "date": Cell(survey_date, survey_date is None),
    }


def circled_unit(text: str) -> str | None:
    """Return the depth unit circled in the page header, if any."""
    name = text.strip().lower()
    if name in {"meters", "m"}:
        return "Meters"
    if name in {"feet", "ft"}:
        return "Feet"
    return None


def tag_column(header: str) -> str:
    """Return the results column for a tag color header ("#Blk": number_blk)."""
    name = header.lower().replace("#", "").replace(" ", "")
    return f"number_{TAG_COLOR_ALIASES.get(name, name)}"


def is_free_text(text: str) -> bool:
    """Return True if a cell holds words rather than a value ("DEAD")."""
    units = {"m", "ft", "feet", "min", "mins"}
    return any(word.lower() not in units for word in re.findall(r"[A-Za-z]{2,}", text))


def plant_texts(plant: FrondRow, tag_columns: list[str]) -> list[tuple[str, str, bool]]:
    """Return a plant's cells in sheet order, as (column, text, uncertain).

    Frond lengths are named F1 to F12; other cells by their results column.
    """
    if len(plant.frond_lengths) > 12:
        log.warning(f"plant {plant.rep}: {len(plant.frond_lengths)} lengths, kept 12")
    # (column, text, names the model may use for the field in uncertain)
    cells = [
        ("plant_ID", plant.rep, {"rep"}),
        ("depth", plant.depth, {"depth"}),
        ("time", plant.time, {"time"}),
        ("total_frond", plant.stipes, {"stipes"}),
    ]
    cells += [
        (tag_column(header), text, {"tags", header})
        for header, text in zip(tag_columns, plant.tags)
    ]
    cells += [
        (f"F{n}", text, {"frond_lengths"})
        for n, text in enumerate(plant.frond_lengths[:12], start=1)
    ]
    uncertain = set(plant.uncertain)
    return [(column, text, bool(names & uncertain)) for column, text, names in cells]


def plant_rows(plant: FrondRow, page: FrondPage) -> list[dict[str, Cell]]:
    """Return one plant as rows of cells by column, one row per frond.

    Cells holding words go to notes instead of being read as values. A plant
    with no lengths gets one row with the frond columns blank.
    """
    cells: dict[str, Cell] = {}
    fronds: list[dict[str, Cell]] = []
    words: list[str] = []
    for column, text, uncertain in plant_texts(plant, page.tag_columns):
        if is_free_text(text):
            words.append(text.strip())
        elif column == "plant_ID":
            cells[column] = parse_rep(text, uncertain)
        elif column == "depth":
            cells[column], cells["depth_units"] = parse_depth(text, uncertain)
        elif column == "time":
            cells[column] = read_cell(text, parse_time(text), uncertain)
        elif column.startswith("F"):
            length, damaged = parse_length(text, uncertain)
            if damaged.value is not None:
                fronds.append(
                    {
                        "frond": Cell(column.removeprefix("F")),
                        "frond_length": length,
                        "damaged_stipe": damaged,
                    }
                )
        else:
            cells[column] = parse_count(text, uncertain)
    # A unit written in the row wins; otherwise the unit circled on the page.
    depth = cells.get("depth", Cell())
    if depth.value is not None and cells["depth_units"].value is None:
        cells["depth_units"] = Cell(circled_unit(page.depth_units))
    if plant.row_text.strip():
        words.append(plant.row_text.strip())
    cells["notes"] = Cell(" ".join(words))
    return [cells | frond for frond in fronds] or [cells]


def has_data(plant: FrondRow) -> bool:
    """Return True if anything is written in the plant's row."""
    texts = [plant.rep, plant.depth, plant.time, plant.stipes, plant.row_text]
    return any(text.strip() for text in texts + plant.tags + plant.frond_lengths)


def build_rows(source: DriveFile, pages: list[FrondPage]) -> ParsedScan:
    """Return a sheet's spreadsheet rows, in page and row order.

    Each page has its own header, so its rows take their site and date from
    it. Observer and buddy stay blank. A page's notes go on its first row.
    """
    result = ParsedScan(source)
    for page in pages:
        first_row = len(result.rows)
        shared = {"name_of_data_enterer": Cell(MODEL)} | page_cells(page)
        for plant in page.rows:
            if not has_data(plant):
                continue
            result.plants += 1
            for header, count in zip(page.tag_columns, plant.tags):
                if count.strip() and tag_column(header) not in COLUMNS:
                    result.unwritten_colors.add(header)
            for plant_row in plant_rows(plant, page):
                cells = shared | plant_row
                row = [cells.get(column, Cell()) for column in COLUMNS]
                result.uncertain_cells += [
                    (len(result.rows), n)
                    for n, cell in enumerate(row)
                    if cell.uncertain
                ]
                result.rows.append([cell.text() for cell in row])
        if page.notes and len(result.rows) > first_row:
            row_text = result.rows[first_row]
            column = COLUMNS.index("notes")
            row_text[column] = "; ".join(filter(None, [row_text[column], *page.notes]))
    return result
