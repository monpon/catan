import re
import unittest
from pathlib import Path

from hexhold.engine import TRIBES
from hexhold.server import SPRITES, sprite_sheet

RENDER = (Path(__file__).parent.parent / "hexhold" / "static" / "render.js").read_text()


class SpriteTests(unittest.TestCase):
    def setUp(self):
        self.names = {f.stem for f in SPRITES.rglob("*.svg")}

    def test_sheet_has_every_file_once(self):
        sheet = sprite_sheet()
        ids = re.findall(r'<g id="spr-([^"]+)" data-vb="([-\d. ]+)"', sheet)
        self.assertEqual(len(ids), len(list(SPRITES.rglob("*.svg"))))
        self.assertEqual({i for i, _ in ids}, self.names)
        self.assertNotIn("<svg xmlns", sheet[10:])  # file wrappers are stripped
        self.assertNotIn("<!--", sheet)

    def test_files_are_valid_svg_with_viewbox(self):
        import xml.etree.ElementTree as ET
        for f in SPRITES.rglob("*.svg"):
            root = ET.parse(f).getroot()
            self.assertTrue(root.tag.endswith("svg"), f)
            self.assertEqual(len(root.get("viewBox").split()), 4, f)

    def test_every_tribe_has_both_buildings(self):
        for t in TRIBES:
            for kind in ("settlement", "city"):
                self.assertIn(f"{t}-{kind}", self.names)

    def test_every_terrain_prop_exists(self):
        block = RENDER[RENDER.index("const VARIANTS"):RENDER.index("function pickVariants")]
        for m in re.finditer(r'\["([a-z-]+)", -?[\d.]+, -?[\d.]+, [\d.]+(?:, (?:true|false))?(?:, "([^"]+)")?\]', block):
            name = m.group(1) + (f"-{m.group(2)}" if m.group(2) else "")
            self.assertIn(name, self.names, f"render.js uses a prop with no sprite file: {name}")

    def test_pieces_and_icons_exist(self):
        for name in re.findall(r'sprite\([^,]+, "([a-z0-9-]+)",', RENDER):
            self.assertIn(name, self.names)
        for lv in (1, 2, 3):
            self.assertIn(f"knight-{lv}", self.names)
            self.assertIn(f"knight-{lv}-idle", self.names)
        for r in ("wood", "brick", "sheep", "wheat", "ore", "paper", "cloth", "coin"):
            self.assertIn(f"res-{r}", self.names)


if __name__ == "__main__":
    unittest.main()
