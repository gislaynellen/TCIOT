"""Configuração do agente. Os valores vêm do arquivo .env na raiz do repositório."""

import os
from pathlib import Path

from dotenv import load_dotenv

PASTA_AGENTE = Path(__file__).resolve().parent
RAIZ = PASTA_AGENTE.parent
load_dotenv(RAIZ / ".env")


def _lista(nome):
    return [item.strip() for item in os.getenv(nome, "").split(",") if item.strip()]


MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")

HA_URL = os.getenv("HA_URL", "http://localhost:8123").rstrip("/")
HA_TOKEN = os.getenv("HA_TOKEN", "")

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-flash")
LLM_MODEL_B = os.getenv("LLM_MODEL_B", "")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))

NUMEROS_AUTORIZADOS = _lista("NUMEROS_AUTORIZADOS")
LIMITE_MSGS_POR_MINUTO = int(os.getenv("LIMITE_MSGS_POR_MINUTO", "6"))
BOMBA_MAX_MINUTOS = int(os.getenv("BOMBA_MAX_MINUTOS", "10"))
CONFIRMACAO_SEGUNDOS = int(os.getenv("CONFIRMACAO_SEGUNDOS", "60"))
RESUMO_DIARIO_HORA = os.getenv("RESUMO_DIARIO_HORA", "18:00").strip()

PASTA_DADOS = PASTA_AGENTE / "dados"
PASTA_LOGS = PASTA_AGENTE / "logs"
