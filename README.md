# TCIOT: casa inteligente com Home Assistant, MQTT, WhatsApp e agente LLM

Projeto da Unidade III de IMD0907, Tecnologias de Comunicação para Internet das Coisas.
Dupla: Gislayne Ellen e Luana Karolina.

Vídeo de apresentação: https://youtu.be/aReTDsN7ZjQ?feature=shared

Documento final: [docs/documento_final.pdf](docs/documento_final.pdf)

## O que o sistema faz

- Um simulador publica temperatura e umidade da sala no MQTT, com quatro cenários: normal, onda de calor, queda de umidade e falha do sensor.
- O Home Assistant mostra os dados num painel com indicadores, gráficos, histórico e controles.
- Uma automação fixa, sem LLM, manda alerta no WhatsApp quando a temperatura chega a 30 °C.
- Pelo WhatsApp dá para controlar ventilador, lâmpada e bomba com comandos simples, como `/ligar ventilador`, ou em linguagem natural.
- Um agente LLM com cinco ferramentas interpreta os pedidos, consulta o Home Assistant e age dentro das regras de segurança.

## Painel

![Aba Casa do painel TCIOT](docs/img/painel-casa.png)

![Aba Histórico do painel TCIOT](docs/img/painel-historico.png)

## Arquitetura

```mermaid
flowchart LR
    SIM[Simulador Python<br/>sensor e dispositivos] -- casa/sala/clima --> MQ[(Mosquitto)]
    MQ <--> HA[Home Assistant<br/>painel, histórico, automações]
    WA[WhatsApp] <--> BOT[Bot Node.js]
    BOT -- bot/entrada --> MQ
    MQ -- bot/saida --> BOT
    MQ <--> AG[Agente Python<br/>segurança e ferramentas]
    AG -- API REST --> HA
    AG -- HTTPS --> LLM[API do LLM]
```

Detalhes em [docs/arquitetura.md](docs/arquitetura.md).

## Requisitos

- Windows 10 ou 11 com Docker Desktop. No Linux ou macOS, use Docker e os comandos equivalentes.
- Python 3.12 ou mais novo
- Node.js 20 ou mais novo
- Um celular com chip e conta de WhatsApp secundária para o bot
- Chave de uma API de LLM no padrão Chat Completions, ou um modelo local (Ollama ou LM Studio)

## Instalação

1. Copie `.env.example` para `.env` e preencha os valores.
2. Crie a senha do broker (a mesma de `MQTT_PASSWORD`):
   `docker compose run --rm mosquitto mosquitto_passwd -b -c /mosquitto/config/passwd tciot SUA_SENHA`
3. Suba o Home Assistant e o broker: `docker compose up -d`
4. Abra http://localhost:8123, crie o usuário, adicione a integração MQTT (broker `mosquitto`, porta 1883, usuário `tciot`) e gere um token de longa duração para `HA_TOKEN` no `.env`.
5. Instale as dependências:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd bot; npm install; cd ..
```

Os comandos são de PowerShell no Windows. No Linux ou macOS, use `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt` e `cd bot && npm install`.

Depois de criar o usuário e a integração MQTT, o painel e as automações já vêm da pasta `homeassistant/`. O `configuration.yaml` carrega os dois automaticamente.

## Como rodar

Cada programa num terminal, a partir da raiz do repositório:

| Programa | Comando |
|---|---|
| Simulador | `.venv\Scripts\python sensor\virtual_sensor.py` |
| Agente | `.venv\Scripts\python agent\agent.py` |
| Bot | `cd bot; node index.js` |

Os comandos são de PowerShell. No Linux ou macOS, troque `.venv\Scripts\python` por `.venv/bin/python` e `cd bot; node index.js` por `cd bot && node index.js`.

Para testar o agente sem WhatsApp: `.venv\Scripts\python agent\conversar.py`.

O terminal do bot mostra as mensagens recebidas e enviadas, com o número mascarado. O terminal do agente mostra as respostas. As ferramentas escolhidas e os resultados ficam em `agent/logs/auditoria.jsonl`.

Para testar, mande a mensagem de outro número autorizado. O bot ignora mensagens enviadas pela própria conta (`fromMe`).

## Exemplos de uso pelo WhatsApp

| Mensagem | O que acontece |
|---|---|
| `/status` | Mostra temperatura, umidade e estado dos dispositivos, sem usar o LLM |
| `/ligar ventilador` | Liga o ventilador, sem usar o LLM |
| `/desligar ventilador` | Desliga o ventilador, sem usar o LLM |
| `/alertas` | Lista os alertas personalizados do número |
| `/ajuda` | Lista os comandos disponíveis |
| Tá quente aí? Liga o ventilador se passar de 28°. | O agente lê o sensor e só liga se a temperatura passar de 28 °C |
| Como foi a temperatura nas últimas 3 horas? | Média, mínima, máxima e tendência, a partir do histórico do Home Assistant |
| Me avisa quando a umidade cair abaixo de 40%. | Cria um alerta personalizado |
| Liga a bomba por 5 minutos | Pede confirmação. Só liga depois de um SIM e desliga sozinha |
| `/resumo` | Resumo do dia escrito pelo LLM |

## Segurança

| Medida | Como fizemos |
|---|---|
| Números autorizados | O bot e o agente ignoram números fora de `NUMEROS_AUTORIZADOS`. O bot só envia para esses números |
| Allowlist de ações | O agente só executa as cinco ferramentas declaradas e só publica nos tópicos de comando dos três dispositivos |
| Confirmação | Ligar a bomba exige responder SIM em até 60 s. A confirmação é verificada no código, não pelo LLM |
| Limites | Bomba ligada por no máximo 10 min (no agente e numa automação fixa do HA) e 6 mensagens por minuto por número |
| Log de auditoria | `agent/logs/auditoria.jsonl` guarda quem pediu, o que o agente entendeu e o que foi executado |
| Fallback | As automações do HA não dependem do agente. Os comandos com `/` funcionam mesmo com o LLM fora do ar |

Testamos a lista com o número real de outra pessoa: a mensagem foi ignorada e não chegou ao agente.

O log de auditoria guarda o número completo de quem pediu. Ele fica fora do Git e não deve ser mostrado sem máscara.

Senhas, tokens e chaves ficam só no `.env`, que não é versionado. A sessão do WhatsApp (`.wwebjs_auth`) também não.

## Estrutura

```
.
├── docker-compose.yml          # Home Assistant + Mosquitto
├── mosquitto/config/           # configuração do broker
├── homeassistant/              # configuração, automações e painel do HA
├── sensor/virtual_sensor.py    # simulador de sensor e dispositivos
├── bot/                        # ponte WhatsApp e MQTT (Node.js)
├── agent/                      # agente LLM, ferramentas e segurança (Python)
└── docs/                       # arquitetura, documento final, análise comparativa e registro de IA
```

## Uso de IA

O registro das partes feitas com apoio de assistente de programação com IA está em [docs/uso-de-ia.md](docs/uso-de-ia.md).
