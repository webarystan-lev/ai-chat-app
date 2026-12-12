import os
import json
from dotenv import load_dotenv
from typing import Generator, List, Dict, Optional
from providers.security import sanitize_markdown
import requests

# Загружаем ключи из .env
load_dotenv()


def _extract_model_name(model_id: str) -> str:
    """
    Извлекает чистое имя модели из Cloudflare ID.
    Примеры:
    - @cf/meta/llama-3.3-70b-instruct-fp8-fast -> meta/llama-3.3-70b-instruct-fp8-fast
    - llama-3.3-70b-instruct -> llama-3.3-70b-instruct
    - @cf/google/gemini-3.5-flash -> google/gemini-3.5-flash
    """
    if model_id.startswith("@cf/"):
        return model_id[4:]  # Убираем @cf/
    return model_id


def _get_cloudflare_api_url(account_id: str, model_name: str, stream: bool = False) -> str:
    """
    Формирует правильный URL для Cloudflare Workers AI API.
    Использует прямой Workers AI API (не AI Gateway), который не требует настройки гейтвея.
    """
    clean_model_name = _extract_model_name(model_name)
    
    # Прямой Workers AI API endpoint
    if stream:
        return f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{clean_model_name}/stream"
    else:
        return f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{clean_model_name}"


def ask_cloudflare(prompt: str, model_name: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast", system_prompt: Optional[str] = None) -> str:
    """
    Отправляет запрос к Cloudflare Workers AI и возвращает ответ (синхронно).
    Использует REST API Cloudflare AI Gateway.
    """
    api_key = os.getenv("CLOUDFLARE_API_KEY")
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    
    if not api_key:
        return "Ошибка: не найден CLOUDFLARE_API_KEY в .env"
    
    if not account_id:
        return "Ошибка: не найден CLOUDFLARE_ACCOUNT_ID в .env"
    
    try:
        url = _get_cloudflare_api_url(account_id, model_name, stream=False)
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        # Cloudflare AI ожидает messages в формате {"role": "user", "content": "..."}
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        payload = {
            "messages": messages
        }
        
        response = requests.post(url, headers=headers, json=payload, timeout=60)
        
        if response.status_code == 200:
            data = response.json()
            # Cloudflare может возвращать результат в разных форматах
            if "result" in data:
                result = data["result"]
                # Формат 1: {"result": {"response": "text"}}
                if isinstance(result, dict) and "response" in result:
                    return sanitize_markdown(result["response"])
                # Формат 2: {"result": "text"}
                elif isinstance(result, str):
                    return sanitize_markdown(result)
                # Формат 3: {"result": ["text"]}
                elif isinstance(result, list) and len(result) > 0:
                    return sanitize_markdown(str(result[0]))
                else:
                    return sanitize_markdown(str(result))
            # Формат 4: {"response": "text"}
            elif "response" in data:
                return sanitize_markdown(data["response"])
        else:
            error_data = response.json() if response.text else {}
            error_msg = error_data.get("errors", [{}])[0].get("message", f"HTTP {response.status_code}") if error_data else f"HTTP {response.status_code}"
            return f"Ошибка Cloudflare AI: {error_msg}"
            
    except Exception as e:
        return f"Ошибка генерации Cloudflare: {str(e)}"


def stream_cloudflare(messages: List[Dict[str, str]], model_name: str, temperature: float, max_tokens: int, system_prompt: Optional[str] = None) -> Generator[str, None, None]:
    """
    Отправляет историю сообщений к Cloudflare Workers AI и транслирует ответ в реальном времени.
    Cloudflare AI поддерживает streaming через Server-Sent Events (SSE).
    """
    api_key = os.getenv("CLOUDFLARE_API_KEY")
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    
    if not api_key:
        yield "Ошибка: не найден CLOUDFLARE_API_KEY в .env"
        return
    
    if not account_id:
        yield "Ошибка: не найден CLOUDFLARE_ACCOUNT_ID в .env"
        return
    
    try:
        # Cloudflare AI streaming endpoint
        url = _get_cloudflare_api_url(account_id, model_name, stream=True)
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        # Формируем сообщения для Cloudflare
        cf_messages = []
        for msg in messages:
            role = msg["role"]
            content = msg.get("content", "")
            
            # Cloudflare поддерживает system role
            if role == "system":
                cf_messages.append({"role": "system", "content": content})
            elif role == "user":
                cf_messages.append({"role": "user", "content": content})
            elif role == "assistant":
                cf_messages.append({"role": "assistant", "content": content})
        
        # Добавляем системный промпт, если он есть и его нет в сообщениях
        if system_prompt and not any(msg.get("role") == "system" for msg in messages):
            cf_messages.insert(0, {"role": "system", "content": system_prompt})
        
        payload = {
            "messages": cf_messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        response = requests.post(url, headers=headers, json=payload, stream=True, timeout=60)
        
        if response.status_code != 200:
            error_data = response.json() if response.text else {}
            error_msg = error_data.get("errors", [{}])[0].get("message", f"HTTP {response.status_code}") if error_data else f"HTTP {response.status_code}"
            yield f"Ошибка Cloudflare AI: {error_msg}"
            return
        
        # Cloudflare возвращает поток в формате SSE
        for line in response.iter_lines():
            if line:
                decoded_line = line.decode('utf-8')
                if decoded_line.startswith('data: '):
                    json_str = decoded_line[6:].strip()
                    if json_str != '[DONE]':
                        try:
                            data = json.loads(json_str)
                            # Поддерживаем разные форматы потоковых ответов
                            if "result" in data:
                                result = data["result"]
                                # Формат: {"result": {"response": "chunk"}}
                                if isinstance(result, dict) and "response" in result:
                                    chunk = result["response"]
                                    if chunk:
                                        yield chunk
                                # Формат: {"result": "chunk"}
                                elif isinstance(result, str) and result:
                                    yield result
                            # Формат: {"response": "chunk"}
                            elif "response" in data and isinstance(data["response"], str):
                                chunk = data["response"]
                                if chunk:
                                    yield chunk
                        except json.JSONDecodeError:
                            continue
                            
    except Exception as e:
        yield f"\n[Ошибка генерации Cloudflare: {str(e)}]"


def list_available_cloudflare_models() -> List[str]:
    """
    Получает список доступных моделей от Cloudflare Workers AI.
    Использует API для получения списка моделей из аккаунта.
    """
    api_key = os.getenv("CLOUDFLARE_API_KEY")
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    
    if not api_key or not account_id:
        return []
    
    try:
        # Для получения списка моделей используем Workers AI API
        url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/models"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        response = requests.get(url, headers=headers, timeout=30)
        
        if response.status_code == 200:
            data = response.json()
            if "result" in data and isinstance(data["result"], list):
                # Возвращаем IDs моделей
                return [model.get("id", "") for model in data["result"] if model.get("id")]
            elif "result" in data and isinstance(data["result"], dict):
                # Возвращаем ключи словаря
                return list(data["result"].keys())
        return []
        
    except Exception:
        return []
