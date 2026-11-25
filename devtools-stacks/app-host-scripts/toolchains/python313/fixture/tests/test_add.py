import unittest

from rigfixture import add


class AddTest(unittest.TestCase):          # a TestCase: pytest and unittest both run it
    def test_fixture_green_adds(self) -> None:
        self.assertEqual(add(2, 3), 5)
