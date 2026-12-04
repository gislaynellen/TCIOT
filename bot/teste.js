// Teste do bot sem o agente.
// Publica uma mensagem em bot/saida (o bot envia para os números autorizados)
// e mostra por 60 segundos tudo o que chega em bot/entrada.
// Uso: node teste.js [texto da mensagem]

const path = require('path');
require('dotenv').config({ path: path.join(__dirname, '..', '.env') });
const mqtt = require('mqtt');

const texto = process.argv.slice(2).join(' ') || 'Teste do bot TCIOT: se esta mensagem chegou, a saída funciona.';

const cliente = mqtt.connect(`mqtt://${process.env.MQTT_HOST || 'localhost'}:${process.env.MQTT_PORT || 1883}`, {
  username: process.env.MQTT_USER || undefined,
  password: process.env.MQTT_PASSWORD || undefined,
});

cliente.on('connect', () => {
  cliente.subscribe('bot/entrada');
  cliente.publish('bot/saida', JSON.stringify({ para: 'todos', texto }), { qos: 1 });
  console.log('Mensagem publicada em bot/saida.');
  console.log('Agora mande uma mensagem para o bot pelo WhatsApp. Ouvindo bot/entrada por 60 s...');
  setTimeout(() => cliente.end(false, {}, () => process.exit(0)), 60000);
});
cliente.on('message', (topico, payload) => console.log(`[${topico}] ${payload.toString()}`));
cliente.on('error', (erro) => {
  console.error('Erro no MQTT:', erro.message);
  process.exit(1);
});
