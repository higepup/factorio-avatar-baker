# SPDX-License-Identifier: GPL-3.0-or-later
"""A gate in front of a child command, for render_panel_check.py: waits until the file
``<gate>`` exists, then runs the command and exits with its code. So the test decides when
the fit checker may start, and can look at the panel before any fit result can exist.

Usage: python gate_child.py <gate> <command...>
"""

import subprocess
import sys
import time
from pathlib import Path


def main():
    gate, command = Path(sys.argv[1]), sys.argv[2:]
    while not gate.exists():
        time.sleep(0.05)
    sys.exit(subprocess.call(command))


if __name__ == "__main__":
    main()
