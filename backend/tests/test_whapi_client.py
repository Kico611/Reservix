import unittest
from unittest.mock import patch, AsyncMock

from integrations.whatsapp.whapi_client import (
    posalji_tekst_poruku
)


class TestWhapiClient(unittest.IsolatedAsyncioTestCase):

    @patch.dict("os.environ", {"WHAPI_TOKEN": "test-token"})
    @patch("integrations.whatsapp.whapi_client.httpx.AsyncClient")
    async def test_successful_message(self, mock_client):

        client = mock_client.return_value.__aenter__.return_value

        client.post = AsyncMock()
        client.post.return_value.status_code = 200

        result = await posalji_tekst_poruku(
            "38760000000",
            "Test poruka"
        )

        self.assertTrue(result)
        client.post.assert_awaited_once()
    @patch.dict("os.environ", {"WHAPI_TOKEN": "test-token"})
    @patch("integrations.whatsapp.whapi_client.httpx.AsyncClient")
    async def test_failed_message(self, mock_client):

        client = mock_client.return_value.__aenter__.return_value

        client.post = AsyncMock()
        client.post.return_value.status_code = 400
        client.post.return_value.text = "Bad Request"

        result = await posalji_tekst_poruku(
            "38760000000",
            "Test poruka"
        )

        self.assertFalse(result)

    @patch.dict("os.environ", {"WHAPI_TOKEN": "test-token"})
    @patch("integrations.whatsapp.whapi_client.httpx.AsyncClient")
    async def test_invalid_phone_number(self, mock_client):

        result = await posalji_tekst_poruku(
            "abc",
            "Test poruka"
        )

        self.assertFalse(result)
        mock_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()