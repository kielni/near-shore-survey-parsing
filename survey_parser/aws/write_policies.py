"""Fill in the IAM policy files with the names in local.env.

The root user pastes the finished policies from aws/policies/ into the IAM
console; see aws/README.md.
"""

from pathlib import Path
from string import Template

from dotenv import dotenv_values


def write_policies() -> None:
    """Write each policy file, with the names from local.env, to aws/policies/.

    Each file is named after the policy that the root user creates from it,
    such as <FUNCTION_NAME>-boundary.json. Stops with a KeyError if local.env
    lacks a name that a policy uses.
    """
    aws_dir = Path(__file__).parent
    settings: dict[str, str | None] = dotenv_values(aws_dir.parent / "local.env")
    out_dir = aws_dir / "policies"
    out_dir.mkdir(exist_ok=True)
    for template_name, kind in (
        ("user-policy.json", "user"),
        ("boundary-policy.json", "boundary"),
    ):
        template = Template((aws_dir / template_name).read_text())
        policy_name = f"{settings['FUNCTION_NAME']}-{kind}"
        (out_dir / f"{policy_name}.json").write_text(template.substitute(settings))
        print(f"wrote {out_dir / policy_name}.json: create it as policy {policy_name}")


if __name__ == "__main__":
    write_policies()
