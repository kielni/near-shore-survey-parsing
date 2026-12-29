"""Output model for one page of a frond sheet, as the LLM transcribes it.

Every value is a string as written on the sheet ("E.3", "2.5*", "-", "29ft"),
empty if blank; rows.py applies the conventions. What each field holds is
explained in prompt.txt.

Strict structured output needs every field required and no extra fields,
hence no defaults and extra="forbid".
"""

from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class FrondRow(BaseModel):
    """One plant row of the table."""

    model_config = ConfigDict(extra="forbid")

    rep: str
    depth: str
    time: str
    stipes: str
    ylw: str
    wht: str
    blk: str
    blue: str
    pink: str
    frond_lengths: list[str]
    row_text: str
    uncertain: list[str]


class FrondPage(BaseModel):
    """One page of a frond sheet."""

    model_config = ConfigDict(extra="forbid")
    # A class attribute, not a field, so it isn't part of the output schema.
    prompt: ClassVar[str] = Path(__file__).with_name("prompt.txt").read_text()

    obsbud: str
    site: str
    date: str
    depth_units: str
    rows: list[FrondRow]
    notes: list[str]
