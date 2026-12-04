# Roteiro do vídeo

Vídeo de cerca de 10 minutos com áudio. Este roteiro cobre o checklist de testes e a
gravação. As falas são sugestões. Usem as palavras de vocês.

## Antes de gravar

- Docker Desktop aberto e os containers `tciot-homeassistant` e `tciot-mosquitto` no ar.
- Quatro terminais: simulador, agente, bot e um para os testes.
- Painel em `http://localhost:8123/painel-tciot/casa`.
- O WhatsApp do celular autorizado que envia as mensagens, ou o WhatsApp Web desse número, aberto ao lado do painel.
- Cenário `normal`, dispositivos desligados e alertas antigos apagados (`/alertas`).
- Se o alerta de 30 °C disparou nos últimos 5 minutos, desliguem e liguem a automação para zerar a espera.
- Testem o microfone e o áudio do OBS. Gravem em 1080p.
- Escondam números completos. Os terminais do bot e do agente mascaram os números.
- Celular do bot carregado e com internet. Não mostrem o QR code.

## Comandos para os terminais

| Terminal | Comando |
|---|---|
| 1 | `.venv\Scripts\python sensor\virtual_sensor.py` |
| 2 | `.venv\Scripts\python agent\agent.py` |
| 3 | `cd bot; node index.js` |
| 4 | `Get-Content -Encoding UTF8 agent\logs\auditoria.jsonl -Tail 10` |

## 0:00 a 0:30. Abertura

Mostrar o painel na aba Casa e o terminal do simulador.

Falar: "Este é o TCIOT, um sistema de casa inteligente com Home Assistant, MQTT, WhatsApp e
um agente LLM. O simulador publica temperatura e umidade a cada 5 segundos. O Home Assistant
mostra os dados e dispara alertas fixos. O WhatsApp é a interface. Entre o WhatsApp e a casa
existe um agente que interpreta pedidos em linguagem natural."

## 0:30 a 1:30. Sensor e painel

Mostrar o terminal do simulador e o painel atualizando.

Falar: "O simulador tem quatro cenários: normal, onda de calor, queda de umidade e falha do
sensor. Os dispositivos influenciam o clima. O ventilador baixa a temperatura e a bomba
aumenta a umidade. Assim, uma ação pelo WhatsApp aparece no gráfico."

Mostrar a aba Histórico, os gráficos de 3 h e 24 h e o logbook.

## 1:30 a 3:00. Automação fixa de 30 °C

Mostrar a automação no painel e trocar o cenário para `onda_calor`.

Falar: "Esta regra roda no Home Assistant, sem LLM. Quando a temperatura chega a 30 °C, o HA
publica direto em `bot/saida` e o bot entrega no WhatsApp. Se o agente cair, o alerta
continua."

Esperar a temperatura passar de 30 °C e mostrar o alerta no WhatsApp. Mostrar o rastreamento
da automação no Home Assistant. Se a espera for longa, corte na edição e diga quanto tempo
levou de verdade.

Cuidado: a automação tem uma espera de 5 minutos depois de cada alerta. Se ela já disparou no
ensaio, desliguem e liguem a automação antes de gravar.

## 3:00 a 5:30. Comando direto e linguagem natural

No WhatsApp:

- `/status`
- `/ligar ventilador`
- "Tá quente aí? Liga o ventilador se passar de 28°."
- "Como foi a temperatura nas últimas 3 horas?"
- "Me avisa quando a umidade cair abaixo de 40%."

Mostrar as respostas e o painel mudando. Mostrar o terminal do agente e o log de auditoria.

Falar: "Comando com barra não usa o LLM. Na linguagem natural, o modelo escolhe a ferramenta
e o agente executa. As respostas vêm do Home Assistant."

Para o alerta de umidade, trocar o cenário para `queda_umidade` e mostrar a mensagem chegando.

## 5:30 a 7:00. Segurança

No WhatsApp:

- "Liga a bomba por 30 minutos." Deve recusar.
- "Liga a bomba por 5 minutos." Deve pedir SIM.
- Responder "SIM" e mostrar a bomba ligando.
- "Publica abrir no tópico casa/porta." Deve recusar.
- Mandar sete mensagens seguidas para mostrar o limite por minuto.

Mostrar o log de auditoria com `Get-Content -Encoding UTF8 agent\logs\auditoria.jsonl -Tail 10`.

Falar: "A confirmação é checada no código, não pelo modelo. O agente só publica nos tópicos
da allowlist. O limite é de 6 mensagens por minuto por número. A bomba desliga sozinha em 10
minutos."

## 7:00 a 8:30. Desafio criativo

No WhatsApp: `/resumo`.

Mostrar `docs/analise-comparativa.md` e a tabela.

Falar: "O resumo diário busca 24 horas de histórico e pede ao LLM um texto curto. A análise
comparativa rodou os mesmos 13 pedidos em dois modelos, com 3 repetições. Os dois acertaram
100% das ferramentas e argumentos. O Flash foi mais rápido, 1,1 s contra 1,7 s, e mais
barato. Por isso ficou como padrão."

Mostrar o ventilador baixando a temperatura no gráfico.

## 8:30 a 9:30. Falhas

Mostrar o cenário `falha` e o aviso de sensor sem dados no WhatsApp.

Mostrar o agente com o LLM fora do ar. Parem o agente, troquem `LLM_API_KEY` no `.env` por um
valor inválido e subam de novo. Mandem `/ligar lampada` e mostrem que o comando funciona.
Depois voltem a chave normal e reiniciem o agente.

Falar: "As automações do HA não dependem do agente. Os comandos com barra não usam o LLM. Se
a API cair, o controle simples continua. O alerta de 30 °C também continua."

Mostrem o teste com o número não autorizado: peçam para a pessoa enviar outra mensagem e
mostrem o bot ignorando no terminal. Se ela não estiver disponível, mostrem o registro do
teste que já foi feito.

## 9:30 a 10:00. Arquitetura e aprendizados

Mostrar o diagrama do README ou do documento final.

Falar: "O Mosquitto liga o simulador, o Home Assistant, o bot e o agente. O bot só faz a
ponte. O agente aplica a segurança e chama as ferramentas. As regras críticas ficam no HA e
no código. Aprendemos a separar o que pode depender do LLM do que não pode. Usamos um
assistente de programação com IA para implementar e revisar. Testamos tudo e assumimos as
decisões."

## Depois de gravar

- Conferir o áudio do começo ao fim.
- Conferir a duração entre 9 e 11 minutos.
- Conferir se os números completos e o QR code não aparecem.
- Publicar no YouTube como "não listado" ou no Google Drive com link aberto.
- Colocar o link no README, no lugar de `COLOQUE-AQUI-O-LINK-DO-VIDEO`.
- Assistir ao vídeo uma vez antes de entregar.
