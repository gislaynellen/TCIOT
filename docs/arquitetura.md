# Arquitetura do TCIOT

## Visão geral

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

Todos os componentes conversam pelo broker Mosquitto. O agente também lê o Home Assistant pela API REST, para responder com os dados que o HA registrou.

## Componentes

| Componente | Tecnologia | Papel |
|---|---|---|
| Simulador | Python, paho-mqtt | Publica temperatura e umidade a cada 5 s e simula ventilador, lâmpada e bomba |
| Broker | Mosquitto 2 em Docker | Entrega as mensagens, com usuário e senha |
| Home Assistant | Docker | Entidades MQTT, painel, histórico e automações fixas |
| Bot | Node.js, whatsapp-web.js | Ponte entre WhatsApp e MQTT, sem lógica de decisão |
| Agente | Python, API de LLM no padrão Chat Completions | Segurança, comandos simples, LLM com ferramentas, alertas e resumo diário |

## Tópicos MQTT

| Tópico | Publica | Escuta | Conteúdo |
|---|---|---|---|
| `casa/sala/clima` | simulador | HA, agente | `{"temperatura": 27.3, "umidade": 55.1}` |
| `casa/sala/clima/status` | simulador | HA | `online` ou `offline` (retido) |
| `casa/simulador/cenario/set` | HA | simulador | `normal`, `onda_calor`, `queda_umidade` ou `falha` |
| `casa/simulador/cenario` | simulador | HA | cenário atual (retido) |
| `casa/<dispositivo>/set` | HA, agente | simulador | `ON` ou `OFF` |
| `casa/<dispositivo>/state` | simulador | HA, agente | `ON` ou `OFF` (retido) |
| `bot/entrada` | bot | agente | `{"id", "de", "chat", "texto", "ts"}` |
| `bot/saida` | agente, HA | bot | `{"para": número ou "todos", "chat" (opcional), "texto"}` |
| `bot/status`, `agente/status` | bot, agente | HA | `online` ou `offline` (retido) |

Dispositivos: `ventilador`, `lampada` e `bomba`.

## Fluxos

**Telemetria.** O simulador publica em `casa/sala/clima`. O HA atualiza `sensor.temperatura_sala` e `sensor.umidade_sala` e guarda o histórico. O agente usa as mesmas leituras para verificar os alertas personalizados.

**Alerta fixo.** A automação do HA percebe a temperatura em 30 °C ou mais e publica em `bot/saida` com `"para": "todos"`. O bot entrega aos números autorizados. Esse caminho não passa pelo agente nem pelo LLM.

**Comando simples.** Uma mensagem como `/ligar ventilador` chega em `bot/entrada`. O agente aplica as verificações de segurança e publica `ON` em `casa/ventilador/set`. O LLM não participa.

**Linguagem natural.** O agente aplica as verificações de segurança e manda a mensagem ao LLM junto com a lista de ferramentas. O LLM escolhe as ferramentas. O agente valida e executa cada uma, devolve os resultados ao LLM e publica a resposta final em `bot/saida`.

## Decisões

- **Regras críticas no HA.** O alerta de 30 °C, o alerta de sensor sem dados e o tempo máximo da bomba são automações do HA. Continuam valendo se o agente ou o LLM caírem.
- **Leitura pelo HA, comando pelo MQTT.** As ferramentas de leitura usam a API REST do HA, para que as respostas venham dos dados reais registrados. Os comandos saem por MQTT, só para os três tópicos da allowlist.
- **Confirmação no código.** A ferramenta da bomba não liga nada: ela guarda uma ação pendente. Só a resposta SIM do mesmo número, em até 60 s, executa a ação. O LLM não consegue confirmar sozinho.
- **Bot sem decisão.** O bot só filtra números e repassa mensagens. Toda regra fica no agente e no HA.
- **LID do WhatsApp.** Alguns remetentes chegam com um identificador LID em vez do telefone. O bot converte o LID no telefone real antes de comparar com `NUMEROS_AUTORIZADOS`. A conversão fica em cache para não repetir a consulta.
- **Docker.** HA e Mosquitto sobem com um comando e a configuração do HA fica versionada no repositório.

