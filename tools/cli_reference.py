"""Print a Markdown reference derived from the public CLI."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miraclekit.cli import parser

cli = parser()
commands = cli._subparsers._group_actions[0].choices
print(
    "# Command reference\n\nGenerated from the installed parser. Run from a job directory. Artifacts live outside the release. See FIELD_GUIDE.md for input contracts.\n"
)
print(" · ".join("[" + c + "](#" + c + ")" for c in commands))
for item, sub in commands.items():
    print("\n## " + item + "\n\n```text\n" + sub.format_help().strip() + "\n```")
    options = [
        (x.option_strings[0], x.default)
        for x in sub._actions
        if x.option_strings and x.default not in (None, "==SUPPRESS==", False) and x.dest != "help"
    ]
    if options:
        print("\nDefaults: " + ", ".join("`" + name + " " + str(v) + "`" for name, v in options))
print(
    "\nThe shell runner additionally supports `bash run.sh lab OUTPUT [--case glass|cloth|both] [--width 640] [--frames 48]`."
)
