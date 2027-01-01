import csv
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from csv_a_sql import a_sql  # noqa: E402

CSV = """timestamp,source,term,tna
2026-12-14T14:54:16+00:00,BYMA,1D,23.8176
2026-12-14T14:54:16+00:00,BYMA,1D,23.8176
2026-12-14T14:54:16+00:00,BYMA,90D,30
2026-12-14T14:54:16,BYMA,7D,24
2026-12-14T14:54:16+00:00,BYMA,7D,abc
2026-12-14T14:54:16+00:00,BY'MA,30D,25
2026-12-14T14:54:16+00:00,BYMA,30D,25.6643
"""


class CsvASql(unittest.TestCase):
    def test_filtra_y_arma_insert(self):
        sql = a_sql(csv.DictReader(io.StringIO(CSV)))
        self.assertIn("insert into public.tasas", sql)
        self.assertEqual(sql.count("('2026-12-14T14:54:16+00:00'"), 2)
        self.assertIn("'1D', 23.8176, 'BYMA'", sql)
        self.assertIn("'30D', 25.6643, 'BYMA'", sql)
        self.assertNotIn("90D", sql)
        self.assertNotIn("BY'MA", sql)
        self.assertTrue(sql.rstrip().endswith("do nothing;"))

    def test_sin_filas(self):
        sql = a_sql(csv.DictReader(io.StringIO("timestamp,source,term,tna\n")))
        self.assertTrue(sql.startswith("--"))


if __name__ == "__main__":
    unittest.main()
