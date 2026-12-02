"""Ferramentas (tools) que o LLM pode chamar.

Só as funções do dicionário REGISTRO podem ser executadas. Cada uma valida
os próprios argumentos, então um pedido estranho do modelo vira erro, não ação.
"""

import inspect
import json
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests

import config
from security import (
    DISPOSITIVOS,
    SENSORES,
    TOPICOS_PERMITIDOS,
    UNIDADES,
    estado_texto,
    resolver_dispositivo,
    sem_acento,
)


class ErroFerramenta(Exception):
    """Erro que pode ser explicado ao usuário."""


class HomeAssistant:
    """Cliente mínimo da API REST do Home Assistant."""

    def __init__(self, url=None, token=None):
        self.url = (url or config.HA_URL).rstrip("/")
        self.sessao = requests.Session()
        self.sessao.headers.update({"Authorization": f"Bearer {token or config.HA_TOKEN}"})

    def _get(self, caminho, **kwargs):
        try:
            resposta = self.sessao.get(f"{self.url}{caminho}", timeout=15, **kwargs)
        except requests.RequestException as erro:
            raise ErroFerramenta(f"Não consegui falar com o Home Assistant em {self.url}.") from erro
        if resposta.status_code == 401:
            raise ErroFerramenta("O Home Assistant recusou o token. Confira HA_TOKEN no .env.")
        if resposta.status_code == 404:
            raise ErroFerramenta("Essa entidade não existe no Home Assistant.")
        if not resposta.ok:
            raise ErroFerramenta(f"O Home Assistant respondeu com erro {resposta.status_code}.")
        return resposta.json()

    def estado(self, entity_id):
        return self._get(f"/api/states/{entity_id}")

    def historico(self, entity_id, horas):
        fim = datetime.now(timezone.utc)
        inicio = fim - timedelta(hours=horas)
        dados = self._get(
            f"/api/history/period/{quote(inicio.isoformat())}",
            params={
                "filter_entity_id": entity_id,
                "end_time": fim.isoformat(),
                "minimal_response": "",
                "no_attributes": "",
            },
        )
        return dados[0] if dados else []


class Contexto:
    """O que uma ferramenta pode usar durante um pedido."""

    def __init__(self, numero, chat, seguranca, alertas, ha, publicar_mqtt=None, agendar_desligamento=None):
        self.numero = numero
        self.chat = chat
        self.seguranca = seguranca
        self.alertas = alertas
        self.ha = ha
        self._publicar_mqtt = publicar_mqtt
        self._agendar = agendar_desligamento

    def publicar(self, topico, payload):
        # Allowlist de tópicos: nada fora dos tópicos de comando declarados.
        if topico not in TOPICOS_PERMITIDOS:
            raise ErroFerramenta("Tópico MQTT não permitido.")
        if self._publicar_mqtt is None:
            raise ErroFerramenta("MQTT indisponível.")
        self._publicar_mqtt(topico, payload)

    def agendar_desligamento(self, chave, minutos):
        if self._agendar:
            self._agendar(chave, minutos, self.numero, self.chat)


class Alertas:
    """Alertas personalizados, salvos em agent/dados/alertas.json."""

    MAX_POR_PESSOA = 10

    def __init__(self, arquivo=None):
        self.arquivo = arquivo or (config.PASTA_DADOS / "alertas.json")
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self._trava = threading.Lock()
        self._itens = self._carregar()

    def _carregar(self):
        try:
            return json.loads(self.arquivo.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return []

    def _salvar(self):
        self.arquivo.write_text(json.dumps(self._itens, ensure_ascii=False, indent=2), encoding="utf-8")

    def adicionar(self, numero, chat, sensor, condicao, valor):
        with self._trava:
            if sum(1 for a in self._itens if a["numero"] == numero) >= self.MAX_POR_PESSOA:
                raise ErroFerramenta(f"Limite de {self.MAX_POR_PESSOA} alertas por pessoa.")
            alerta = {
                "id": max((a["id"] for a in self._itens), default=0) + 1,
                "numero": numero,
                "chat": chat,
                "sensor": sensor,
                "condicao": condicao,
                "valor": valor,
                "criado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
            self._itens.append(alerta)
            self._salvar()
            return alerta

    def do_numero(self, numero):
        with self._trava:
            return [a for a in self._itens if a["numero"] == numero]

    def verificar(self, leitura):
        """Devolve os alertas disparados pela leitura e apaga cada um deles."""
        disparados, restantes = [], []
        with self._trava:
            for alerta in self._itens:
                valor = leitura.get(alerta["sensor"])
                passou = valor is not None and (
                    (alerta["condicao"] == "acima" and valor > alerta["valor"])
                    or (alerta["condicao"] == "abaixo" and valor < alerta["valor"])
                )
                if passou:
                    disparados.append({**alerta, "lido": valor})
                else:
                    restantes.append(alerta)
            if disparados:
                self._itens = restantes
                self._salvar()
        return disparados


def descrever_alerta(alerta):
    return f"{alerta['sensor']} {alerta['condicao']} de {alerta['valor']:g} {UNIDADES[alerta['sensor']]}"


# ---------------------------------------------------------------- ferramentas


def ler_sensor(ctx, nome="todos"):
    nomes = list(SENSORES) if nome == "todos" else [nome]
    resultado = {}
    for sensor in nomes:
        if sensor not in SENSORES:
            raise ErroFerramenta("Sensor desconhecido. Use temperatura, umidade ou todos.")
        estado = ctx.ha.estado(SENSORES[sensor])
        try:
            valor = float(estado["state"])
        except (KeyError, ValueError):
            valor = None
        resultado[sensor] = {
            "valor": valor,
            "unidade": UNIDADES[sensor],
            "disponivel": valor is not None,
            "atualizado_em": estado.get("last_updated"),
        }
    return resultado


def consultar_historico(ctx, sensor, horas=3):
    if sensor not in SENSORES:
        raise ErroFerramenta("Sensor desconhecido. Use temperatura ou umidade.")
    horas = float(horas)
    if not 0 < horas <= 48:
        raise ErroFerramenta("Escolha um período entre 1 e 48 horas.")
    valores = []
    for item in ctx.ha.historico(SENSORES[sensor], horas):
        try:
            valores.append(float(item["state"]))
        except (KeyError, ValueError):
            continue
    if not valores:
        return {"sensor": sensor, "horas": horas, "amostras": 0, "mensagem": "Sem dados nesse período."}
    fatia = max(1, len(valores) // 5)
    variacao = round(sum(valores[-fatia:]) / fatia - sum(valores[:fatia]) / fatia, 1)
    limiar = 0.5 if sensor == "temperatura" else 2.0
    if abs(variacao) < limiar:
        tendencia = "estável"
    else:
        tendencia = "subindo" if variacao > 0 else "descendo"
    return {
        "sensor": sensor,
        "horas": horas,
        "amostras": len(valores),
        "media": round(sum(valores) / len(valores), 1),
        "minimo": min(valores),
        "maximo": max(valores),
        "atual": valores[-1],
        "variacao": variacao,
        "tendencia": tendencia,
        "unidade": UNIDADES[sensor],
    }


def controlar_dispositivo(ctx, nome, acao, minutos=None):
    chave = resolver_dispositivo(nome)
    if chave is None:
        raise ErroFerramenta("Dispositivo não permitido. Opções: ventilador, lampada, bomba.")
    acao = sem_acento(acao).lower().strip()
    if acao not in ("ligar", "desligar"):
        raise ErroFerramenta("Ação inválida. Use ligar ou desligar.")
    dispositivo = DISPOSITIVOS[chave]
    if chave == "bomba" and acao == "ligar":
        minutos = int(minutos or config.BOMBA_MAX_MINUTOS)
        if not 1 <= minutos <= config.BOMBA_MAX_MINUTOS:
            return {
                "status": "recusado",
                "motivo": f"A bomba só pode ficar ligada de 1 a {config.BOMBA_MAX_MINUTOS} minutos.",
            }
    if dispositivo["sensivel"] and acao == "ligar":
        ctx.seguranca.guardar_pendente(ctx.numero, {"nome": chave, "acao": acao, "minutos": minutos})
        return {
            "status": "aguardando_confirmacao",
            "pergunta": f"Confirma ligar {dispositivo['rotulo']} por {minutos} min? Responda SIM.",
        }
    return executar_acao(ctx, chave, acao, minutos)


def executar_acao(ctx, chave, acao, minutos=None):
    """Executa uma ação já validada (e confirmada, se for sensível)."""
    dispositivo = DISPOSITIVOS[chave]
    ctx.publicar(dispositivo["topico"], "ON" if acao == "ligar" else "OFF")
    resultado = {
        "status": "ok",
        "dispositivo": chave,
        "estado": estado_texto(chave, acao == "ligar"),
    }
    if chave == "bomba" and acao == "ligar" and minutos:
        ctx.agendar_desligamento(chave, minutos)
        resultado["desliga_em_minutos"] = minutos
    return resultado


def criar_alerta(ctx, sensor, condicao, valor):
    if sensor not in SENSORES:
        raise ErroFerramenta("Sensor desconhecido. Use temperatura ou umidade.")
    condicao = sem_acento(condicao).lower().strip()
    if condicao not in ("acima", "abaixo"):
        raise ErroFerramenta("Condição inválida. Use acima ou abaixo.")
    valor = float(valor)
    minimo, maximo = (-10, 60) if sensor == "temperatura" else (0, 100)
    if not minimo <= valor <= maximo:
        raise ErroFerramenta(f"Valor fora da faixa para {sensor}: de {minimo} a {maximo}.")
    alerta = ctx.alertas.adicionar(ctx.numero, ctx.chat, sensor, condicao, valor)
    return {
        "status": "ok",
        "id": alerta["id"],
        "descricao": descrever_alerta(alerta),
        "observacao": "O alerta dispara uma vez e depois é apagado.",
    }


def listar_dispositivos(ctx):
    itens = []
    for chave, dispositivo in DISPOSITIVOS.items():
        try:
            estado = ctx.ha.estado(dispositivo["entity_id"])["state"]
        except ErroFerramenta:
            estado = "desconhecido"
        itens.append({
            "nome": chave,
            "estado": estado_texto(chave, estado == "on") if estado in ("on", "off") else estado,
            "precisa_confirmacao": dispositivo["sensivel"],
        })
    return {"dispositivos": itens}


REGISTRO = {
    "ler_sensor": ler_sensor,
    "consultar_historico": consultar_historico,
    "controlar_dispositivo": controlar_dispositivo,
    "criar_alerta": criar_alerta,
    "listar_dispositivos": listar_dispositivos,
}

ESQUEMAS = [
    {
        "type": "function",
        "function": {
            "name": "ler_sensor",
            "description": "Lê o valor atual de temperatura e umidade da sala no Home Assistant.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nome": {"type": "string", "enum": ["temperatura", "umidade", "todos"]},
                },
                "required": ["nome"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_historico",
            "description": "Resume um sensor nas últimas horas: média, mínimo, máximo e tendência.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sensor": {"type": "string", "enum": ["temperatura", "umidade"]},
                    "horas": {"type": "number", "minimum": 1, "maximum": 48},
                },
                "required": ["sensor", "horas"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_dispositivo",
            "description": (
                "Liga ou desliga um dispositivo da casa. "
                "Ligar a bomba exige confirmação do usuário e tem tempo máximo."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "nome": {"type": "string", "enum": list(DISPOSITIVOS)},
                    "acao": {"type": "string", "enum": ["ligar", "desligar"]},
                    "minutos": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": config.BOMBA_MAX_MINUTOS,
                        "description": "Só para a bomba: por quantos minutos ela fica ligada.",
                    },
                },
                "required": ["nome", "acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_alerta",
            "description": "Cria um aviso personalizado: manda mensagem quando o sensor passar do limite.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sensor": {"type": "string", "enum": ["temperatura", "umidade"]},
                    "condicao": {"type": "string", "enum": ["acima", "abaixo"]},
                    "valor": {"type": "number"},
                },
                "required": ["sensor", "condicao", "valor"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "listar_dispositivos",
            "description": "Lista os dispositivos da casa e o estado atual de cada um.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


def executar_ferramenta(ctx, nome, argumentos_json):
    """Ponto único de execução. Ferramenta fora do REGISTRO não roda."""
    funcao = REGISTRO.get(nome)
    if funcao is None:
        return {"erro": f"Ferramenta não permitida: {nome}"}
    try:
        argumentos = json.loads(argumentos_json or "{}")
    except json.JSONDecodeError:
        return {"erro": "Argumentos em formato inválido."}
    if not isinstance(argumentos, dict):
        return {"erro": "Argumentos em formato inválido."}
    aceitos = set(inspect.signature(funcao).parameters) - {"ctx"}
    argumentos = {chave: valor for chave, valor in argumentos.items() if chave in aceitos}
    try:
        return funcao(ctx, **argumentos)
    except ErroFerramenta as erro:
        return {"erro": str(erro)}
    except (TypeError, ValueError):
        return {"erro": "Parâmetros ausentes ou inválidos para esta ferramenta."}
