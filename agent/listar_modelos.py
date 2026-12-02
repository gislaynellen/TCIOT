"""Lista os modelos disponíveis na API configurada em LLM_BASE_URL.

Use o nome que aparecer aqui em LLM_MODEL (e LLM_MODEL_B, para a análise comparativa).
"""

import sys

from openai import OpenAI, OpenAIError

import config

try:
    cliente = OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY or "sem-chave", timeout=20)
    for modelo in cliente.models.list():
        print(modelo.id)
except OpenAIError as erro:
    sys.exit(f"Não consegui listar os modelos em {config.LLM_BASE_URL}: {erro}")
