"""Camada de segurança do agente.

Reúne as regras que não dependem do LLM:
- allowlist de dispositivos e tópicos MQTT;
- números autorizados;
- limite de mensagens por minuto;
- confirmação de ações sensíveis;
- log de auditoria.
"""

import json
import re
import threading
import time
import unicodedata
from collections import defaultdict, deque
from datetime import datetime

import config

# Allowlist: o agente só controla estes dispositivos e só publica nestes tópicos.
DISPOSITIVOS = {
    "ventilador": {
        "entity_id": "switch.ventilador",
        "topico": "casa/ventilador/set",
        "sensivel": False,
        "exibir": "Ventilador",
        "rotulo": "o ventilador",
        "feminino": False,
    },
    "lampada": {
        "entity_id": "switch.lampada",
        "topico": "casa/lampada/set",
        "sensivel": False,
        "exibir": "Lâmpada",
        "rotulo": "a lâmpada",
        "feminino": True,
    },
    "bomba": {
        "entity_id": "switch.bomba",
        "topico": "casa/bomba/set",
        "sensivel": True,
        "exibir": "Bomba",
        "rotulo": "a bomba",
        "feminino": True,
    },
}
TOPICOS_PERMITIDOS = {d["topico"] for d in DISPOSITIVOS.values()}


def estado_texto(chave, ligado):
    """'ligado' ou 'ligada', conforme o nome do dispositivo."""
    final = "a" if DISPOSITIVOS[chave]["feminino"] else "o"
    return ("ligad" if ligado else "desligad") + final


APELIDOS = {
    "luz": "lampada",
    "lampada": "lampada",
    "ventilador": "ventilador",
    "ventoinha": "ventilador",
    "bomba": "bomba",
    "bomba d'agua": "bomba",
    "bomba de agua": "bomba",
    "irrigacao": "bomba",
}

SENSORES = {
    "temperatura": "sensor.temperatura_sala",
    "umidade": "sensor.umidade_sala",
}
UNIDADES = {"temperatura": "°C", "umidade": "%"}


def sem_acento(texto):
    normalizado = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in normalizado if not unicodedata.combining(c))


def resolver_dispositivo(nome):
    """Converte o nome dito pelo usuário na chave da allowlist, ou None."""
    chave = sem_acento(nome).lower().strip()
    return APELIDOS.get(chave)


def normalizar_numero(numero):
    return re.sub(r"\D", "", str(numero))


def variantes_numero(numero):
    """Celulares do Brasil podem aparecer com ou sem o nono dígito no WhatsApp."""
    n = normalizar_numero(numero)
    variantes = {n}
    if n.startswith("55") and len(n) == 13 and n[4] == "9":
        variantes.add(n[:4] + n[5:])
    elif n.startswith("55") and len(n) == 12:
        variantes.add(n[:4] + "9" + n[4:])
    return variantes


def mascarar(numero):
    n = normalizar_numero(numero)
    return f"{n[:4]}****{n[-4:]}" if len(n) > 8 else "****"


class Seguranca:
    def __init__(self, autorizados=None, limite=None, confirmacao_segundos=None):
        lista = config.NUMEROS_AUTORIZADOS if autorizados is None else autorizados
        self._autorizados = set()
        for numero in lista:
            self._autorizados |= variantes_numero(numero)
        self.limite = limite or config.LIMITE_MSGS_POR_MINUTO
        self.confirmacao_segundos = confirmacao_segundos or config.CONFIRMACAO_SEGUNDOS
        self._janelas = defaultdict(deque)
        self._ja_avisados = set()
        self._pendentes = {}
        self._trava = threading.Lock()

    def autorizado(self, numero):
        return bool(variantes_numero(numero) & self._autorizados)

    def dentro_do_limite(self, numero):
        """Devolve (permitido, avisar). Avisa só na primeira mensagem bloqueada."""
        agora = time.monotonic()
        with self._trava:
            janela = self._janelas[numero]
            while janela and agora - janela[0] > 60:
                janela.popleft()
            if len(janela) >= self.limite:
                avisar = numero not in self._ja_avisados
                self._ja_avisados.add(numero)
                return False, avisar
            janela.append(agora)
            self._ja_avisados.discard(numero)
            return True, False

    def guardar_pendente(self, numero, acao):
        with self._trava:
            self._pendentes[numero] = (acao, time.monotonic() + self.confirmacao_segundos)

    def pegar_pendente(self, numero):
        """Remove e devolve (acao, expirada). Sem pendência: (None, False)."""
        with self._trava:
            item = self._pendentes.pop(numero, None)
        if item is None:
            return None, False
        acao, expira_em = item
        if time.monotonic() > expira_em:
            return None, True
        return acao, False


class Auditoria:
    """Grava uma linha JSON por evento em agent/logs/auditoria.jsonl."""

    def __init__(self, pasta=None):
        pasta = pasta or config.PASTA_LOGS
        pasta.mkdir(parents=True, exist_ok=True)
        self.arquivo = pasta / "auditoria.jsonl"
        self._trava = threading.Lock()

    def registrar(self, **dados):
        registro = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), **dados}
        linha = json.dumps(registro, ensure_ascii=False, default=str)
        with self._trava, self.arquivo.open("a", encoding="utf-8") as arquivo:
            arquivo.write(linha + "\n")
