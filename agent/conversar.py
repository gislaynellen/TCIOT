"""Conversa com o agente pelo terminal, sem WhatsApp.

Publica em bot/entrada como se fosse o bot e mostra tudo o que chega em bot/saida,
inclusive os alertas automáticos do Home Assistant.
Uso: python agent/conversar.py [--de 5584999999999]
"""

import argparse
import json
import random
import sys
import time

import paho.mqtt.client as mqtt

import config


def main():
    padrao = config.NUMEROS_AUTORIZADOS[0] if config.NUMEROS_AUTORIZADOS else "5500000000000"
    parser = argparse.ArgumentParser(description="Conversa com o agente pelo terminal")
    parser.add_argument("--de", default=padrao, help="número que finge mandar as mensagens")
    args = parser.parse_args()

    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"tciot-terminal-{random.randint(1000, 9999)}")
    if config.MQTT_USER:
        cliente.username_pw_set(config.MQTT_USER, config.MQTT_PASSWORD)

    def ao_conectar(cli, _userdata, _flags, reason_code, _props):
        if reason_code.is_failure:
            print(f"O broker recusou a conexão: {reason_code}")
            return
        cli.subscribe("bot/saida", qos=1)

    def ao_receber(_cli, _userdata, msg):
        try:
            dados = json.loads(msg.payload)
        except ValueError:
            return
        print(f"\n[bot/saida para {dados.get('para')}]\n{dados.get('texto')}\n> ", end="", flush=True)

    cliente.on_connect = ao_conectar
    cliente.on_message = ao_receber
    try:
        cliente.connect(config.MQTT_HOST, config.MQTT_PORT)
    except OSError as erro:
        sys.exit(f"Não consegui conectar no broker {config.MQTT_HOST}:{config.MQTT_PORT}: {erro}")
    cliente.loop_start()
    print(f"Conectado. Escrevendo como {args.de}. Digite uma mensagem e tecle Enter. Ctrl+C para sair.")
    try:
        while True:
            texto = input("> ").strip()
            if texto:
                mensagem = {"id": f"terminal-{time.time()}", "de": args.de, "texto": texto, "ts": int(time.time())}
                cliente.publish("bot/entrada", json.dumps(mensagem, ensure_ascii=False), qos=1)
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        cliente.loop_stop()
        cliente.disconnect()


if __name__ == "__main__":
    main()
