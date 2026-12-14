"""Rules in the dashboard template (scripts/dashboard/template.html) that are plain functions, run with Node."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "dashboard" / "template.html"
NODE = shutil.which("node")


def js_function(name):
    """The one-line `const <name> = ...;` definition from the template."""
    match = re.search(rf"^const {name} = .*;$", TEMPLATE.read_text(encoding="utf-8"), re.M)
    assert match, f"{name} not found in the template"
    return match.group(0)


@unittest.skipUnless(NODE, "node is not installed")
class GroupRows(unittest.TestCase):
    """Which CDT groups get a row of their own in the department and KVI table."""

    def show(self, sizes, group, kvis):
        script = js_function("showGroupRow") + f"\nconsole.log(JSON.stringify(showGroupRow({json.dumps(sizes)}, {json.dumps(group)}, {json.dumps(kvis)})));"
        return json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout)

    def test_a_lone_kvi_gets_its_group_row_next_to_bigger_groups(self):
        # Vegetables in the demo: Bumbu (3 KVIs) and Sayur buah & polong (tomat only)
        self.assertTrue(self.show([3, 1], "Bumbu", ["cabe merah", "bawang merah", "bawang putih"]))
        self.assertTrue(self.show([3, 1], "Sayur buah & polong", ["tomat"]))

    def test_a_group_named_after_its_only_kvi_gets_no_row(self):
        self.assertFalse(self.show([1, 4, 3], "Telur", ["telur"]))

    def test_a_department_of_one_kvi_groups_stays_flat(self):
        # Protein in the demo: Telur, Ayam potong and Olahan kedelai, one KVI each
        self.assertFalse(self.show([1, 1, 1], "Ayam potong", ["dada ayam"]))

    def test_the_table_uses_the_rule(self):
        self.assertIn("showGroupRow(groupsOf(c)", TEMPLATE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
