"""Simulador da casa do projeto TCIOT.

Publica temperatura e umidade da sala no MQTT e simula três dispositivos:
ventilador, lâmpada e bomba. Os dispositivos mudam o clima simulado:
o ventilador esfria a sala e a bomba aumenta a umidade.

Cenários: normal, onda_calor, queda_umidade e falha.
Troque o cenário pelo argumento --cenario ou pelo tópico casa/simulador/cenario/set
(o painel do Home Assistant tem um seletor para isso).
"""

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

TOPICO_CLIMA = "casa/sala/clima"
TOPICO_STATUS = "casa/sala/clima/status"
TOPICO_CENARIO = "casa/simulador/cenario"
TOPICO_CENARIO_SET = "casa/simulador/cenario/set"
DISPOSITIVOS = ("ventilador", "lampada", "bomba")

# cenário: (temperatura alvo em °C, umidade alvo em %)
CENARIOS = {
    "normal": (26.0, 60.0),
    "onda_calor": (34.0, 45.0),
    "queda_umidade": (27.0, 30.0),
    "falha": (None, None),
}

RESFRIAMENTO_VENTILADOR = 6.0  # graus a menos com o ventilador ligado
UMIDADE_BOMBA = 20.0  # pontos de umidade a mais com a bomba ligada
VELOCIDADE = 0.08  # fração da distância até o alvo percorrida a cada leitura


class Casa:
    """Estado da casa simulada."""

    def __init__(self, cenario):
        self.cenario = cenario
        self.temperatura = 26.0
        self.umidade = 60.0
        self.dispositivos = {nome: False for nome in DISPOSITIVOS}

    def passo(self):
        """Avança a simulação. Devolve a leitura ou None no cenário de falha."""
        temp_alvo, umid_alvo = CENARIOS[self.cenario]
        if temp_alvo is None:
            return None
        if self.dispositivos["ventilador"]:
            temp_alvo -= RESFRIAMENTO_VENTILADOR
        if self.dispositivos["bomba"]:
            umid_alvo = min(95.0, umid_alvo + UMIDADE_BOMBA)
        self.temperatura += (temp_alvo - self.temperatura) * VELOCIDADE + random.gauss(0, 0.08)
        self.umidade += (umid_alvo - self.umidade) * VELOCIDADE + random.gauss(0, 0.3)
        self.umidade = max(0.0, min(100.0, self.umidade))
        return {"temperatura": round(self.temperatura, 1), "umidade": round(self.umidade, 1)}


def publicar_estado_inicial(cliente, casa):
    cliente.publish(TOPICO_CENARIO, casa.cenario, qos=1, retain=True)
    cliente.publish(TOPICO_STATUS, "offline" if casa.cenario == "falha" else "online", qos=1, retain=True)
    for nome, ligado in casa.dispositivos.items():
        cliente.publish(f"casa/{nome}/state", "ON" if ligado else "OFF", qos=1, retain=True)


def main():
    parser = argparse.ArgumentParser(description="Simulador de sensor e dispositivos do TCIOT")
    parser.add_argument("--cenario", choices=list(CENARIOS), default=os.getenv("CENARIO_INICIAL", "normal"))
    parser.add_argument("--intervalo", type=float, default=float(os.getenv("INTERVALO_SEGUNDOS", "5")))
    args = parser.parse_args()

    casa = Casa(args.cenario)
    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"tciot-simulador-{random.randint(1000, 9999)}")
    if os.getenv("MQTT_USER"):
        cliente.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD", ""))
    # Se o simulador cair, o broker avisa o Home Assistant que o sensor ficou offline.
    cliente.will_set(TOPICO_STATUS, "offline", qos=1, retain=True)

    def ao_conectar(cli, _userdata, _flags, reason_code, _props):
        if reason_code.is_failure:
            print(f"O broker recusou a conexão: {reason_code}. Confira MQTT_USER e MQTT_PASSWORD no .env.")
            return
        print("Conectado ao broker MQTT.")
        cli.subscribe([(TOPICO_CENARIO_SET, 1)] + [(f"casa/{nome}/set", 1) for nome in DISPOSITIVOS])
        publicar_estado_inicial(cli, casa)

    def ao_receber(cli, _userdata, msg):
        texto = msg.payload.decode("utf-8", errors="ignore").strip()
        if msg.topic == TOPICO_CENARIO_SET:
            if texto not in CENARIOS:
                print(f"Cenário desconhecido ignorado: {texto!r}")
                return
            casa.cenario = texto
            print(f"Cenário alterado para: {texto}")
            cli.publish(TOPICO_CENARIO, texto, qos=1, retain=True)
            cli.publish(TOPICO_STATUS, "offline" if texto == "falha" else "online", qos=1, retain=True)
            return
        nome = msg.topic.split("/")[1]
        comando = texto.upper()
        if nome in casa.dispositivos and comando in ("ON", "OFF"):
            casa.dispositivos[nome] = comando == "ON"
            cli.publish(f"casa/{nome}/state", comando, qos=1, retain=True)
            print(f"Dispositivo {nome}: {comando}")

    cliente.on_connect = ao_conectar
    cliente.on_message = ao_receber

    host = os.getenv("MQTT_HOST", "localhost")
    porta = int(os.getenv("MQTT_PORT", "1883"))
    try:
        cliente.connect(host, porta, keepalive=30)
    except OSError as erro:
        sys.exit(f"Não consegui conectar no broker {host}:{porta}: {erro}")
    cliente.loop_start()

    print(f"Simulador rodando no cenário {casa.cenario}, uma leitura a cada {args.intervalo} s. Ctrl+C para sair.")
    try:
        while True:
            leitura = casa.passo()
            if leitura is not None and cliente.is_connected():
                cliente.publish(TOPICO_CLIMA, json.dumps(leitura), qos=0)
                print(f"[{casa.cenario}] {leitura['temperatura']} °C | {leitura['umidade']} %")
            time.sleep(args.intervalo)
    except KeyboardInterrupt:
        print("Encerrando o simulador.")
    finally:
        cliente.publish(TOPICO_STATUS, "offline", qos=1, retain=True).wait_for_publish(timeout=2)
        cliente.loop_stop()
        cliente.disconnect()


if __name__ == "__main__":
    main()
