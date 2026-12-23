import unittest
from unittest.mock import patch

from core.config import (
    get_whapi_token,
    get_my_whatsapp_number
)


class TestConfig(unittest.TestCase):

    @patch.dict("os.environ", {
        "WHAPI_TOKEN": "test-token"
    })
    def test_whapi_token(self):
        self.assertEqual(
            get_whapi_token(),
            "test-token"
        )

    @patch.dict("os.environ", {
        "MY_WHATSAPP_NUMBER": "38760000000"
    })
    def test_whatsapp_number(self):
        self.assertEqual(
            get_my_whatsapp_number(),
            "38760000000"
        )

    @patch.dict("os.environ", {
        "MY_WHATSAPP_NUMBER": ""
    })
    def test_missing_whatsapp_number(self):
        with self.assertRaises(ValueError):
            get_my_whatsapp_number()


if __name__ == "__main__":
    unittest.main()