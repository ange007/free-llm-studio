import unittest

from rigfixture import add


class AddTest(unittest.TestCase):
    def test_fixture_red_adds_wrongly(self):
        self.assertEqual(add(2, 2), 5)

    def test_fixture_red_adds_rightly(self):
        self.assertEqual(add(2, 3), 5)
