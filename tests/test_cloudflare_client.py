"""
🏛️ Shekinah AI Portal — Тесты Cloudflare AI Gateway
Проверка клиента Cloudflare Workers AI с изоляцией сетевых вызовов и мокированием.
"""

import os
import unittest
from unittest.mock import patch, MagicMock
from providers import cloudflare_client


class TestCloudflareClient(unittest.TestCase):
    """Тестирование клиента Cloudflare Workers AI."""

    def test_missing_api_key(self):
        """Проверка безопасного поведения при отсутствии API-ключа."""
        with patch.dict(os.environ, {}, clear=True):
            self.assertIn("Ошибка", cloudflare_client.ask_cloudflare("Привет"))
            stream_res = list(cloudflare_client.stream_cloudflare(
                [{"role": "user", "content": "Привет"}], 
                "@cf/meta/llama-3.3-70b-instruct-fp8-fast", 
                0.7, 
                2048
            ))
            self.assertTrue(any("Ошибка" in chunk for chunk in stream_res))
            self.assertEqual(cloudflare_client.list_available_cloudflare_models(), [])

    def test_missing_account_id(self):
        """Проверка безопасного поведения при отсутствии Account ID."""
        with patch.dict(os.environ, {"CLOUDFLARE_API_KEY": "test_key"}, clear=True):
            self.assertIn("Ошибка", cloudflare_client.ask_cloudflare("Привет"))
            stream_res = list(cloudflare_client.stream_cloudflare(
                [{"role": "user", "content": "Привет"}], 
                "@cf/meta/llama-3.3-70b-instruct-fp8-fast", 
                0.7, 
                2048
            ))
            self.assertTrue(any("Ошибка" in chunk for chunk in stream_res))
            self.assertEqual(cloudflare_client.list_available_cloudflare_models(), [])

    @patch("providers.cloudflare_client.requests")
    def test_ask_cloudflare_success(self, mock_requests):
        """Проверка успешной генерации ответа Cloudflare."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "result": {"response": "Благодать Господа с вами через облака."}
        }
        mock_requests.post.return_value = mock_response

        with patch.dict(os.environ, {
            "CLOUDFLARE_API_KEY": "test_key",
            "CLOUDFLARE_ACCOUNT_ID": "test_account_id"
        }):
            answer = cloudflare_client.ask_cloudflare(
                "Молитва", 
                model_name="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                system_prompt="Ты мудрец"
            )
            self.assertEqual(answer, "Благодать Господа с вами через облака.")
            mock_requests.post.assert_called_once()

    @patch("providers.cloudflare_client.requests")
    def test_ask_cloudflare_error_response(self, mock_requests):
        """Проверка обработки ошибки от Cloudflare API."""
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.json.return_value = {
            "errors": [{"message": "Invalid API key"}]
        }
        mock_requests.post.return_value = mock_response

        with patch.dict(os.environ, {
            "CLOUDFLARE_API_KEY": "test_key",
            "CLOUDFLARE_ACCOUNT_ID": "test_account_id"
        }):
            answer = cloudflare_client.ask_cloudflare("Привет")
            self.assertIn("Ошибка Cloudflare AI", answer)
            self.assertIn("Invalid API key", answer)

    @patch("providers.cloudflare_client.requests")
    def test_stream_cloudflare_success(self, mock_requests):
        """Проверка потоковой генерации Cloudflare."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.iter_lines.return_value = [
            b'data: {"result": {"response": "Svet "}}',
            b'data: {"result": {"response": "i Istina."}}',
            b'data: [DONE]'
        ]
        mock_requests.post.return_value = mock_response

        with patch.dict(os.environ, {
            "CLOUDFLARE_API_KEY": "test_key",
            "CLOUDFLARE_ACCOUNT_ID": "test_account_id"
        }):
            chunks = list(cloudflare_client.stream_cloudflare(
                [{"role": "user", "content": "Navstav"}],
                "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                0.7,
                2048,
                "Ty mudrets"
            ))
            self.assertEqual("".join(chunks), "Svet i Istina.")

    @patch("providers.cloudflare_client.requests")
    def test_list_available_cloudflare_models(self, mock_requests):
        """Проверка получения списка моделей от Cloudflare."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "result": [
                {"id": "@cf/meta/llama-3.3-70b-instruct-fp8-fast"},
                {"id": "@cf/google/gemini-3.5-flash"},
                {"id": "@cf/mistralai/mistral-small-3.1-24b-instruct"}
            ]
        }
        mock_requests.get.return_value = mock_response

        with patch.dict(os.environ, {
            "CLOUDFLARE_API_KEY": "test_key",
            "CLOUDFLARE_ACCOUNT_ID": "test_account_id"
        }):
            models = cloudflare_client.list_available_cloudflare_models()
            self.assertIn("@cf/meta/llama-3.3-70b-instruct-fp8-fast", models)
            self.assertIn("@cf/google/gemini-3.5-flash", models)
            self.assertIn("@cf/mistralai/mistral-small-3.1-24b-instruct", models)

    @patch("providers.cloudflare_client.requests")
    def test_list_available_cloudflare_models_as_dict(self, mock_requests):
        """Проверка обработки ответа в виде словаря моделей."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "result": {
                "@cf/meta/llama-3.3-70b-instruct-fp8-fast": {"name": "Llama 3.3"},
                "@cf/google/gemini-3.5-flash": {"name": "Gemini 3.5"}
            }
        }
        mock_requests.get.return_value = mock_response

        with patch.dict(os.environ, {
            "CLOUDFLARE_API_KEY": "test_key",
            "CLOUDFLARE_ACCOUNT_ID": "test_account_id"
        }):
            models = cloudflare_client.list_available_cloudflare_models()
            self.assertIn("@cf/meta/llama-3.3-70b-instruct-fp8-fast", models)
            self.assertIn("@cf/google/gemini-3.5-flash", models)

    @patch("providers.cloudflare_client.requests")
    def test_list_available_cloudflare_models_error(self, mock_requests):
        """Проверка обработки ошибки при получении списка моделей."""
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_requests.get.return_value = mock_response

        with patch.dict(os.environ, {
            "CLOUDFLARE_API_KEY": "test_key",
            "CLOUDFLARE_ACCOUNT_ID": "test_account_id"
        }):
            models = cloudflare_client.list_available_cloudflare_models()
            self.assertEqual(models, [])


if __name__ == "__main__":
    unittest.main()