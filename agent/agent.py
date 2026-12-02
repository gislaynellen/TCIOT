"""Agente LLM do projeto TCIOT.

Escuta bot/entrada, aplica a camada de segurança e responde em bot/saida.
Mensagens que começam com "/" são comandos simples e não usam o LLM:
elas continuam funcionando quando o modelo está fora do ar (fallback).
"""

import json
import queue
import random
import sys
import threading
import time
from datetime import datetime

import paho.mqtt.client as mqtt

import config
from llm import Assistente, LLMIndisponivel
from security import (
    DISPOSITIVOS,
    UNIDADES,
    Auditoria,
    Seguranca,
    estado_texto,
    mascarar,
    normalizar_numero,
    sem_acento,
)
from tools import (
    Alertas,
    Contexto,
    ErroFerramenta,
    HomeAssistant,
    consultar_historico,
    controlar_dispositivo,
    descrever_alerta,
    executar_acao,
)

TOPICO_ENTRADA = "bot/entrada"
TOPICO_SAIDA = "bot/saida"
TOPICO_CLIMA = "casa/sala/clima"
TOPICO_STATUS = "agente/status"

CONFIRMA = {"sim", "s", "confirmo", "confirma", "pode"}
NEGA = {"nao", "n", "cancela", "cancelar"}

AJUDA = (
    "Comandos simples (funcionam mesmo sem a IA):\n"
    "/status\n"
    "/ligar ventilador | lampada | bomba [minutos]\n"
    "/desligar ventilador | lampada | bomba\n"
    "/alertas\n"
    "/resumo\n"
    "/ajuda\n"
    "Você também pode escrever normalmente, por exemplo: "
    "\"Tá quente aí? Liga o ventilador se passar de 28°.\""
)


class Agente:
    def __init__(self):
        self.seguranca = Seguranca()
        self.auditoria = Auditoria()
        self.alertas = Alertas()
        self.ha = HomeAssistant()
        self.assistente = Assistente()
        self.ultima_leitura = {}
        self.estados = {}
        self._timers = {}
        self._fila = queue.Queue()
        self.mqtt = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"tciot-agente-{random.randint(1000, 9999)}")
        if config.MQTT_USER:
            self.mqtt.username_pw_set(config.MQTT_USER, config.MQTT_PASSWORD)
        self.mqtt.will_set(TOPICO_STATUS, "offline", qos=1, retain=True)
        self.mqtt.on_connect = self._ao_conectar
        self.mqtt.on_message = self._ao_receber

    # ------------------------------------------------------------- MQTT

    def _ao_conectar(self, cliente, _userdata, _flags, reason_code, _props):
        if reason_code.is_failure:
            print(f"O broker recusou a conexão: {reason_code}. Confira MQTT_USER e MQTT_PASSWORD no .env.")
            return
        cliente.subscribe([(TOPICO_ENTRADA, 1), (TOPICO_CLIMA, 0), ("casa/+/state", 1)])
        cliente.publish(TOPICO_STATUS, "online", qos=1, retain=True)
        print("Agente conectado ao MQTT, ouvindo bot/entrada.")

    def _ao_receber(self, _cliente, _userdata, msg):
        if msg.topic == TOPICO_ENTRADA:
            # O LLM pode demorar: a mensagem vai para uma fila tratada em outra thread.
            self._fila.put(msg.payload)
        elif msg.topic == TOPICO_CLIMA:
            try:
                leitura = json.loads(msg.payload)
            except ValueError:
                return
            self.ultima_leitura = {**leitura, "recebido_em": time.time()}
            for alerta in self.alertas.verificar(leitura):
                self._avisar_alerta(alerta)
        elif msg.topic.endswith("/state"):
            self.estados[msg.topic.split("/")[1]] = msg.payload.decode(errors="ignore")

    def responder(self, numero, chat, texto):
        payload = {"para": numero, "texto": texto}
        if chat:
            payload["chat"] = chat
        self.mqtt.publish(TOPICO_SAIDA, json.dumps(payload, ensure_ascii=False), qos=1)
        print(f"-> {mascarar(numero)}: {texto[:90]!r}")

    def _publicar_comando(self, topico, payload):
        self.mqtt.publish(topico, payload, qos=1)

    def _contexto(self, numero, chat):
        return Contexto(
            numero,
            chat,
            self.seguranca,
            self.alertas,
            self.ha,
            publicar_mqtt=self._publicar_comando,
            agendar_desligamento=self.agendar_desligamento,
        )

    # ------------------------------------------------------------- fluxo

    def _trabalhador(self):
        while True:
            payload = self._fila.get()
            try:
                self.processar(payload)
            except Exception as erro:  # o agente não pode cair por causa de uma mensagem
                print(f"Erro inesperado: {erro!r}")
                self.auditoria.registrar(tipo="erro_interno", erro=repr(erro))

    def processar(self, payload):
        try:
            dados = json.loads(payload)
            numero = normalizar_numero(dados.get("de", ""))
            texto = str(dados.get("texto", "")).strip()
            chat = dados.get("chat")
        except (ValueError, AttributeError):
            return
        if not numero or not texto:
            return

        # 1. Números autorizados: os outros são ignorados, sem resposta.
        if not self.seguranca.autorizado(numero):
            self.auditoria.registrar(tipo="bloqueado", de=numero, texto=texto, motivo="número não autorizado")
            print(f"Ignorado: {mascarar(numero)} não está autorizado.")
            return

        # 2. Limite de mensagens por minuto.
        permitido, avisar = self.seguranca.dentro_do_limite(numero)
        if not permitido:
            self.auditoria.registrar(tipo="bloqueado", de=numero, texto=texto, motivo="limite por minuto")
            if avisar:
                self.responder(numero, chat, f"Muitas mensagens em pouco tempo. Espere um minuto (limite: {self.seguranca.limite} por minuto).")
            return

        if len(texto) > 500:
            self.responder(numero, chat, "Mensagem muito longa. Use até 500 caracteres.")
            return

        ctx = self._contexto(numero, chat)
        normalizado = sem_acento(texto).lower().strip(" .!?")

        # 3. Confirmação de ação sensível pendente.
        acao, expirada = self.seguranca.pegar_pendente(numero)
        if acao or expirada:
            if normalizado in CONFIRMA:
                self._confirmar(ctx, texto, acao)
                return
            if normalizado in NEGA:
                self.auditoria.registrar(tipo="confirmacao", de=numero, texto=texto, executado="cancelado")
                self.responder(numero, chat, "Tudo bem, cancelei.")
                return
            # Qualquer outra mensagem cancela a pendência e segue o fluxo normal.

        # 4. Comandos simples (sem LLM) ou conversa com o LLM.
        if texto.startswith("/"):
            self.comando(ctx, texto)
        else:
            self.conversar(ctx, texto)

    def _confirmar(self, ctx, texto, acao):
        if acao is None:
            resposta = "A confirmação expirou. Faça o pedido de novo."
            executado = "expirado"
        else:
            executado = executar_acao(ctx, acao["nome"], acao["acao"], acao.get("minutos"))
            resposta = self._texto_resultado(executado)
        self.auditoria.registrar(tipo="confirmacao", de=ctx.numero, texto=texto, entendimento=acao, executado=executado, resposta=resposta)
        self.responder(ctx.numero, ctx.chat, resposta)

    def comando(self, ctx, texto):
        partes = sem_acento(texto).lower().split()
        nome, argumentos = partes[0], partes[1:]
        executado = None
        if nome in ("/ligar", "/desligar"):
            if not argumentos:
                resposta = "Diga qual dispositivo. Exemplo: /ligar ventilador"
            else:
                acao = "ligar" if nome == "/ligar" else "desligar"
                minutos = int(argumentos[1]) if len(argumentos) > 1 and argumentos[1].isdigit() else None
                try:
                    executado = controlar_dispositivo(ctx, argumentos[0], acao, minutos)
                except ErroFerramenta as erro:
                    executado = {"erro": str(erro)}
                resposta = self._texto_resultado(executado)
        elif nome == "/status":
            resposta = self._texto_status()
        elif nome == "/alertas":
            alertas = self.alertas.do_numero(ctx.numero)
            if alertas:
                resposta = "Seus alertas:\n" + "\n".join(f"#{a['id']}: {descrever_alerta(a)}" for a in alertas)
            else:
                resposta = "Você não tem alertas ativos."
        elif nome == "/resumo":
            resposta = self.resumo_do_dia()
        elif nome == "/ajuda":
            resposta = AJUDA
        else:
            resposta = "Comando desconhecido.\n" + AJUDA
        self.auditoria.registrar(tipo="comando", de=ctx.numero, texto=texto, executado=executado, resposta=resposta)
        self.responder(ctx.numero, ctx.chat, resposta)

    def conversar(self, ctx, texto):
        inicio = time.monotonic()
        try:
            resposta, chamadas = self.assistente.responder(ctx, texto)
            tipo = "llm"
        except LLMIndisponivel as erro:
            print(f"LLM indisponível: {erro}")
            resposta = (
                "Não consegui falar com o modelo de IA agora. Os alertas automáticos continuam ativos.\n" + AJUDA
            )
            chamadas, tipo = [], "llm_falhou"
        self.auditoria.registrar(
            tipo=tipo,
            de=ctx.numero,
            texto=texto,
            entendimento=[{"ferramenta": c["ferramenta"], "argumentos": c["argumentos"]} for c in chamadas],
            executado=[c["resultado"] for c in chamadas],
            resposta=resposta,
            duracao_s=round(time.monotonic() - inicio, 2),
        )
        self.responder(ctx.numero, ctx.chat, resposta)

    # ------------------------------------------------------------- textos

    def _texto_resultado(self, resultado):
        status = resultado.get("status")
        if status == "ok":
            dispositivo = DISPOSITIVOS[resultado["dispositivo"]]
            texto = f"Pronto: {dispositivo['rotulo']} está {resultado['estado']}."
            if resultado.get("desliga_em_minutos"):
                texto += f" Ela desliga sozinha em {resultado['desliga_em_minutos']} min."
            return texto
        if status == "aguardando_confirmacao":
            return resultado["pergunta"]
        if status == "recusado":
            return f"Não posso fazer isso: {resultado['motivo']}"
        return f"Não deu certo: {resultado.get('erro', 'erro desconhecido')}"

    def _texto_status(self):
        leitura = self.ultima_leitura
        if leitura and time.time() - leitura["recebido_em"] < 60:
            clima = f"Temperatura: {leitura['temperatura']} °C\nUmidade: {leitura['umidade']} %"
        else:
            clima = "Sensor sem dados no último minuto."
        aparelhos = "\n".join(
            f"{d['exibir']}: {estado_texto(chave, self.estados.get(chave) == 'ON')}"
            for chave, d in DISPOSITIVOS.items()
        )
        return f"{clima}\n{aparelhos}"

    def _avisar_alerta(self, alerta):
        unidade = UNIDADES[alerta["sensor"]]
        verbo = "passou de" if alerta["condicao"] == "acima" else "ficou abaixo de"
        texto = (
            f"🔔 Seu alerta: a {alerta['sensor']} {verbo} {alerta['valor']:g} {unidade}. "
            f"Agora está em {alerta['lido']} {unidade}."
        )
        self.auditoria.registrar(tipo="alerta_personalizado", de=alerta["numero"], executado=alerta, resposta=texto)
        self.responder(alerta["numero"], alerta.get("chat"), texto)

    # ------------------------------------------------------------- bomba e resumo

    def agendar_desligamento(self, chave, minutos, numero, chat):
        anterior = self._timers.pop(chave, None)
        if anterior:
            anterior.cancel()

        def desligar():
            self._publicar_comando(DISPOSITIVOS[chave]["topico"], "OFF")
            self.auditoria.registrar(tipo="desligamento_automatico", dispositivo=chave, minutos=minutos)
            self.responder(numero, chat, f"Desliguei {DISPOSITIVOS[chave]['rotulo']} depois de {minutos} min, como combinado.")

        timer = threading.Timer(minutos * 60, desligar)
        timer.daemon = True
        timer.start()
        self._timers[chave] = timer

    def resumo_do_dia(self):
        ctx = self._contexto("sistema", None)
        dados = {}
        for sensor in ("temperatura", "umidade"):
            try:
                dados[sensor] = consultar_historico(ctx, sensor, 24)
            except ErroFerramenta as erro:
                dados[sensor] = {"erro": str(erro)}
        try:
            texto = self.assistente.escrever_resumo(dados)
            if texto:
                return texto
        except LLMIndisponivel:
            pass
        # Sem LLM: resumo simples, montado com os números.
        linhas = []
        for sensor, d in dados.items():
            if d.get("amostras"):
                linhas.append(
                    f"{sensor.capitalize()}: média {d['media']}{d['unidade']}, mínima {d['minimo']}{d['unidade']}, "
                    f"máxima {d['maximo']}{d['unidade']}, {d['tendencia']}."
                )
            else:
                linhas.append(f"{sensor.capitalize()}: sem dados.")
        return "\n".join(linhas)

    def _agendador_resumo(self):
        if not config.RESUMO_DIARIO_HORA:
            return
        hora, minuto = (int(parte) for parte in config.RESUMO_DIARIO_HORA.split(":"))
        ultimo_dia = None
        while True:
            agora = datetime.now()
            if (agora.hour, agora.minute) == (hora, minuto) and agora.date() != ultimo_dia:
                ultimo_dia = agora.date()
                texto = "📊 Resumo do dia\n" + self.resumo_do_dia()
                self.mqtt.publish(TOPICO_SAIDA, json.dumps({"para": "todos", "texto": texto}, ensure_ascii=False), qos=1)
                self.auditoria.registrar(tipo="resumo_diario", resposta=texto)
            time.sleep(20)

    # ------------------------------------------------------------- início

    def iniciar(self):
        print(f"Modelo: {config.LLM_MODEL} em {config.LLM_BASE_URL}")
        print(f"Números autorizados: {', '.join(mascarar(n) for n in config.NUMEROS_AUTORIZADOS) or 'nenhum'}")
        if not config.NUMEROS_AUTORIZADOS:
            print("Atenção: NUMEROS_AUTORIZADOS está vazio no .env. Todas as mensagens serão ignoradas.")
        if not config.HA_TOKEN:
            print("Atenção: HA_TOKEN está vazio. As ferramentas que leem o Home Assistant vão falhar.")
        threading.Thread(target=self._trabalhador, daemon=True).start()
        threading.Thread(target=self._agendador_resumo, daemon=True).start()
        try:
            self.mqtt.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
        except OSError as erro:
            sys.exit(f"Não consegui conectar no broker {config.MQTT_HOST}:{config.MQTT_PORT}: {erro}")
        self.mqtt.loop_start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("Encerrando o agente.")
        finally:
            self.mqtt.publish(TOPICO_STATUS, "offline", qos=1, retain=True).wait_for_publish(timeout=2)
            self.mqtt.loop_stop()
            self.mqtt.disconnect()


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    Agente().iniciar()
