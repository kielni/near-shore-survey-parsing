"""Fill in the IAM policy files with the names in local.env.

The root user pastes the finished policies from aws/policies/ into the IAM
console; see aws/README.md.
"""

from pathlib import Path
from string import Template

from dotenv import dotenv_values


def write_policies() -> None:
    """Write each policy file, with the names from local.env, to aws/policies/.

    Stops with a KeyError if local.env lacks a name that a policy uses.
    """
    aws_dir = Path(__file__).parent
    settings: dict[str, str | None] = dotenv_values(aws_dir.parent / "local.env")
    out_dir = aws_dir / "policies"
    out_dir.mkdir(exist_ok=True)
    for name in ("user-policy.json", "boundary-policy.json"):
        template = Template((aws_dir / name).read_text())
        (out_dir / name).write_text(template.substitute(settings))
        print(f"wrote {out_dir / name}")


if __name__ == "__main__":
    write_policies()
