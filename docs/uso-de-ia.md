# Uso de ferramentas de IA

Mantemos este registro porque a sistemática de avaliação de IMD0907 - Tecnologias de
Comunicação para Internet das Coisas pede que cada grupo informe as ferramentas de IA que
usou e as tarefas em que foram aplicadas. Somos responsáveis por todo o conteúdo.
Revisamos tudo o que a IA produziu.

## Ferramentas

| Ferramenta | Para que usamos |
|---|---|
| Assistente de programação com IA | Implementação do simulador, da configuração do Home Assistant, do bot, do agente e dos scripts de comparação. Apoio na revisão de textos e na organização dos testes. |

## Registro

| Sprint | Parte | Como verificamos |
|---|---|---|
| 1 | `docker-compose.yml`, `mosquitto/config/mosquitto.conf` e a integração MQTT do Home Assistant | Subimos os dois containers, criamos o usuário do broker e conferimos as entidades na API do HA |
| 1 | `sensor/virtual_sensor.py` e os quatro cenários | Rodamos o simulador, trocamos de cenário pelo painel e pelo MQTT e conferimos as leituras no HA |
| 1 | `homeassistant/configuration.yaml`, `dashboard.yaml` e as entidades MQTT | Passamos o `check_config`, abrimos as duas abas do painel e conferimos os gráficos e os controles |
| 2 | `bot/index.js`, `bot/package.json`, `bot/package-lock.json` e `bot/teste.js` | Conectamos o WhatsApp real, enviamos e recebemos mensagens, reiniciamos o bot sem pedir QR e conferimos que uma mensagem de um número fora da lista foi ignorada |
| 2 | Ajuste do LID no `bot/index.js` | Testamos com o número real, conferimos a conversão do LID no terminal e o envio para os dois números |
| 2 | `homeassistant/automations.yaml` (30 °C, falha do sensor e limite da bomba) | Disparamos os cenários e conferimos os alertas no WhatsApp e no log do HA |
| 3 | `agent/agent.py`, `agent/tools.py`, `agent/security.py` e `agent/llm.py` | Testamos as cinco ferramentas, a confirmação da bomba, a allowlist, o limite por minuto, o fallback e o log de auditoria |
| 3 | Mensagens de ajuda e respostas do agente | Revisamos os textos e testamos os comandos com o LLM ligado e fora do ar |
| 4 | `agent/comparar_modelos.py` e a análise comparativa gerada por ele | Rodamos 13 pedidos x 3 repetições e conferimos a tabela de acertos e tempos |
| 4 | Rascunhos de `README.md`, `docs/arquitetura.md` e `docs/documento_final.md` | Revisamos os textos e conferimos os dados contra o sistema rodando |
| 4 | Ajustes finais no `README.md`, em `docs/arquitetura.md`, nas descrições de `homeassistant/automations.yaml` e no `.gitignore` | Passamos o `check_config`, recarregamos as automações e conferimos os textos contra o sistema |
| 4 | `docs/documento_final.pdf` e prints em `docs/img/` | Conferimos as três páginas do PDF, o diagrama renderizado e as duas abas do painel |
| 4 | Roteiro interno do vídeo (não versionado) | Revisamos o roteiro antes da gravação |

## Decisões do grupo

Decidimos sem IA: o escopo do projeto, a escolha do Home Assistant, Mosquitto, Python e Node.js, os quatro cenários do simulador, as regras de segurança (números autorizados, confirmação da bomba, limite de 10 min e allowlist), os dois desafios criativos e a gravação do vídeo. O assistente apoiou a implementação e os rascunhos. Revisamos e testamos tudo.
