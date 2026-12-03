# TCIOT: casa inteligente com agente LLM

IMD0907, Tecnologias de Comunicação para Internet das Coisas. Unidade III.
Gislayne Ellen e Luana Karolina. Dezembro de 2026.

> Rascunho. Revisem cada frase, troquem pelo jeito de vocês escreverem e preencham os trechos entre colchetes. Apaguem este aviso antes de entregar.

## 1. O que construímos

Construímos um sistema de monitoramento e controle de uma casa simulada. Um simulador publica temperatura e umidade no MQTT. O Home Assistant mostra os dados e dispara alertas fixos. O WhatsApp é a interface com o usuário. Entre o WhatsApp e a casa existe um agente LLM que entende pedidos em linguagem natural e usa ferramentas para ler sensores e acionar dispositivos, sempre dentro de regras de segurança que não dependem do modelo.

## 2. Arquitetura

```mermaid
flowchart LR
    SIM[Simulador Python] -- casa/sala/clima --> MQ[(Mosquitto)]
    MQ <--> HA[Home Assistant]
    WA[WhatsApp] <--> BOT[Bot Node.js]
    BOT -- bot/entrada --> MQ
    MQ -- bot/saida --> BOT
    MQ <--> AG[Agente Python]
    AG -- API REST --> HA
    AG -- HTTPS --> LLM[API do LLM]
```

O broker Mosquitto liga todos os componentes. O bot só faz a ponte entre WhatsApp e os tópicos `bot/entrada` e `bot/saida`. O agente escuta `bot/entrada`, aplica a segurança, conversa com o LLM e responde em `bot/saida`. O Home Assistant publica direto em `bot/saida` quando uma automação fixa dispara.

O simulador tem quatro cenários: normal, onda de calor, queda de umidade e falha do sensor. Os dispositivos influenciam o clima simulado: o ventilador baixa a temperatura e a bomba aumenta a umidade. Assim, uma ação pedida pelo WhatsApp aparece nos gráficos do painel.

## 3. Ferramentas do agente

| Ferramenta | O que faz | Fonte dos dados |
|---|---|---|
| `ler_sensor(nome)` | Temperatura e umidade atuais | API REST do HA |
| `consultar_historico(sensor, horas)` | Média, mínimo, máximo e tendência no período | Histórico do HA |
| `controlar_dispositivo(nome, acao, minutos)` | Liga ou desliga ventilador, lâmpada ou bomba | Publica no MQTT |
| `criar_alerta(sensor, condicao, valor)` | Aviso personalizado, disparado uma vez | Leituras do MQTT |
| `listar_dispositivos()` | Estado atual de cada dispositivo | API REST do HA |

Cada ferramenta valida os próprios argumentos. Um pedido estranho do modelo vira uma mensagem de erro, não uma ação.

## 4. Segurança

| Medida | Decisão |
|---|---|
| Números autorizados | Lista no `.env`. O bot descarta mensagens de outros números e o agente confere de novo. O bot também só envia mensagens para números da lista |
| Allowlist de ações | O agente só executa ferramentas do registro e só publica nos tópicos `casa/ventilador/set`, `casa/lampada/set` e `casa/bomba/set` |
| Confirmação | Ligar a bomba cria uma ação pendente. Só um SIM do mesmo número em até 60 s executa. A verificação é feita no código |
| Limites | Bomba por no máximo 10 min, com desligamento automático no agente e uma automação fixa no HA. Até 6 mensagens por minuto por número. Mensagens de até 500 caracteres |
| Log de auditoria | Uma linha JSON por evento com quem pediu, o texto, as ferramentas que o LLM escolheu e o resultado |
| Fallback | As automações do HA não dependem do agente. Os comandos com `/` não usam o LLM e continuam funcionando se a API cair |

[Expliquem aqui uma decisão de segurança que vocês discutiram, por exemplo por que a confirmação fica no código e não no prompt.]

## 5. Desafio criativo

Implementamos dois desafios:

- **Resumo diário inteligente.** Às 18h o agente busca 24 horas de histórico no HA e pede ao LLM um resumo curto com recomendação. Sem LLM, envia um resumo com os números. O comando `/resumo` gera o resumo na hora.
- **Análise comparativa.** O script `agent/comparar_modelos.py` manda os mesmos 13 pedidos para dois modelos e mede a escolha da ferramenta, os argumentos e o tempo de resposta.

| Modelo | Ferramenta certa | Ferramenta e argumentos certos | Tempo médio |
|---|---|---|---|
| `deepseek-flash` | 100% | 100% | 1,1 s |
| `deepseek-v4-pro` | 100% | 100% | 1,7 s |

[Escrevam duas ou três frases sobre o que a tabela mostrou. Sugestão: os dois modelos acertaram todos os pedidos e recusaram os pedidos fora do escopo. O Flash foi mais rápido e mais barato, então ficou como modelo padrão; o Pro ficou para a orquestração e as tarefas mais complexas.]

## 6. Testes e limitações

Testamos cada requisito com um checklist próprio: cenários do simulador, alerta de 30 °C, comandos simples, as três mensagens de exemplo do enunciado, confirmação da bomba, recusas, limite por minuto, falha do sensor e falha do LLM.

Limitações:

- O sensor é simulado. Um sensor físico (ESP32 com DHT22) poderia publicar no mesmo tópico sem mudar o resto do sistema.
- A biblioteca whatsapp-web.js não é oficial e pode parar de funcionar quando o WhatsApp Web muda.
- [Outras limitações que vocês encontrarem.]

## 7. Uso responsável de IA

[Parágrafo escrito por vocês, com a verdade sobre o que foi feito. Modelo: "Usamos um assistente de programação com IA para ... . Revisamos e testamos ... . Fizemos sem IA ... ." O registro detalhado está em docs/uso-de-ia.md.]
