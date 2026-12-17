import unittest

from finance import db


class DbCase(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init(self.conn)
        self.addCleanup(self.conn.close)
