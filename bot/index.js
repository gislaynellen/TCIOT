// Ponte entre WhatsApp e MQTT do projeto TCIOT.
// O bot não decide nada. Ele só:
//   1. ignora números fora de NUMEROS_AUTORIZADOS;
//   2. repassa as mensagens recebidas para o tópico bot/entrada;
//   3. envia pelo WhatsApp o que chega no tópico bot/saida.

const path = require('path');
require('dotenv').config({ path: path.join(__dirname, '..', '.env') });

const mqtt = require('mqtt');
const qrcode = require('qrcode-terminal');
const { Client, LocalAuth } = require('whatsapp-web.js');

const TOPICO_ENTRADA = 'bot/entrada';
const TOPICO_SAIDA = 'bot/saida';
const TOPICO_STATUS = 'bot/status';

const soDigitos = (valor) => String(valor || '').replace(/\D/g, '');

// Celulares do Brasil podem aparecer com ou sem o nono dígito no WhatsApp.
function variantes(numero) {
  const n = soDigitos(numero);
  const lista = [n];
  if (n.startsWith('55') && n.length === 13 && n[4] === '9') lista.push(n.slice(0, 4) + n.slice(5));
  if (n.startsWith('55') && n.length === 12) lista.push(n.slice(0, 4) + '9' + n.slice(4));
  return lista;
}

const AUTORIZADOS = (process.env.NUMEROS_AUTORIZADOS || '').split(',').map(soDigitos).filter(Boolean);
const permitidos = new Set(AUTORIZADOS.flatMap(variantes));
const autorizado = (numero) => variantes(numero).some((v) => permitidos.has(v));
const mascarar = (numero) => {
  const d = soDigitos(numero);
  return d.length > 8 ? `${d.slice(0, 4)}****${d.slice(-4)}` : '****';
};

if (AUTORIZADOS.length === 0) {
  console.warn('Atenção: NUMEROS_AUTORIZADOS está vazio no .env. Nenhuma mensagem será repassada.');
}

// ---------------------------------------------------------------- MQTT

const mq = mqtt.connect(`mqtt://${process.env.MQTT_HOST || 'localhost'}:${process.env.MQTT_PORT || 1883}`, {
  username: process.env.MQTT_USER || undefined,
  password: process.env.MQTT_PASSWORD || undefined,
  clientId: `tciot-bot-${Math.random().toString(16).slice(2, 8)}`,
  will: { topic: TOPICO_STATUS, payload: 'offline', qos: 1, retain: true },
});

let whatsappPronto = false;
const filaDeSaida = []; // mensagens que chegaram antes do WhatsApp ficar pronto

mq.on('connect', () => {
  console.log('MQTT conectado.');
  mq.subscribe(TOPICO_SAIDA, { qos: 1 });
  mq.publish(TOPICO_STATUS, whatsappPronto ? 'online' : 'offline', { qos: 1, retain: true });
});
mq.on('error', (erro) => console.error('Erro no MQTT:', erro.message));

mq.on('message', async (topico, payload) => {
  if (topico !== TOPICO_SAIDA) return;
  let dados;
  try {
    dados = JSON.parse(payload.toString());
  } catch {
    console.warn('bot/saida recebeu algo que não é JSON. Ignorado.');
    return;
  }
  if (!whatsappPronto) {
    filaDeSaida.push(dados);
    return;
  }
  await enviar(dados);
});

// ---------------------------------------------------------------- WhatsApp

const wa = new Client({
  authStrategy: new LocalAuth({ dataPath: path.join(__dirname, '.wwebjs_auth') }),
  puppeteer: { headless: true, args: ['--no-sandbox', '--disable-setuid-sandbox'] },
});

wa.on('qr', (qr) => {
  console.log('Escaneie o QR code com o WhatsApp do número do bot (Aparelhos conectados > Conectar um aparelho):');
  qrcode.generate(qr, { small: true });
});
wa.on('authenticated', () => console.log('WhatsApp autenticado.'));
wa.on('auth_failure', (motivo) => console.error('Falha na autenticação do WhatsApp:', motivo));
wa.on('ready', async () => {
  whatsappPronto = true;
  console.log(`WhatsApp pronto. Números autorizados: ${AUTORIZADOS.map(mascarar).join(', ') || 'nenhum'}`);
  mq.publish(TOPICO_STATUS, 'online', { qos: 1, retain: true });
  while (filaDeSaida.length) await enviar(filaDeSaida.shift());
});
wa.on('disconnected', (motivo) => {
  whatsappPronto = false;
  console.warn('WhatsApp desconectado:', motivo);
  mq.publish(TOPICO_STATUS, 'offline', { qos: 1, retain: true });
});

// O WhatsApp passou a usar LIDs (@lid) para esconder o telefone. O LID não serve
// para autorizar ninguém: precisamos converter para o número real uma única vez.
const telefonesPorLid = new Map();

async function telefoneDoLid(lid) {
  if (telefonesPorLid.has(lid)) return telefonesPorLid.get(lid);
  try {
    const [par] = await wa.getContactLidAndPhone([lid]);
    const telefone = par && par.pn ? soDigitos(String(par.pn).split('@')[0]) : '';
    if (telefone) {
      telefonesPorLid.set(lid, telefone);
      return telefone;
    }
  } catch (erro) {
    console.error('Não foi possível converter o LID em telefone:', erro.message);
  }
  return '';
}

async function numeroDoRemetente(msg) {
  const jid = String(msg.from || '');
  if (jid.endsWith('@lid')) {
    const telefone = await telefoneDoLid(jid);
    if (telefone) return telefone;
  }
  try {
    const contato = await msg.getContact();
    if (contato && contato.number) return soDigitos(contato.number);
  } catch {
    // Sem contato: usa o id da conversa.
  }
  return soDigitos(jid.split('@')[0]);
}

wa.on('message', async (msg) => {
  try {
    if (msg.fromMe || msg.isStatus || msg.from === 'status@broadcast' || msg.from.endsWith('@g.us')) return;
    const numero = await numeroDoRemetente(msg);
    if (!autorizado(numero)) {
      const origem = String(msg.from || '').endsWith('@lid') ? 'LID' : 'telefone';
      console.log(`Mensagem de ${mascarar(numero)} (${origem}) ignorada (não autorizado). Para liberar, coloque esse número em NUMEROS_AUTORIZADOS.`);
      return;
    }
    if (msg.type !== 'chat') {
      await msg.reply('Por enquanto eu só entendo mensagens de texto.');
      return;
    }
    const texto = (msg.body || '').slice(0, 1000);
    const mensagem = { id: msg.id._serialized, de: numero, chat: msg.from, texto, ts: msg.timestamp };
    mq.publish(TOPICO_ENTRADA, JSON.stringify(mensagem), { qos: 1 });
    console.log(`<- ${mascarar(numero)}: ${texto.slice(0, 60)}`);
  } catch (erro) {
    console.error('Erro ao tratar mensagem recebida:', erro.message);
  }
});

const idsWhatsApp = new Map();
async function idDoWhatsApp(numero) {
  if (!idsWhatsApp.has(numero)) {
    const id = await wa.getNumberId(numero);
    idsWhatsApp.set(numero, id ? id._serialized : null);
  }
  return idsWhatsApp.get(numero);
}

async function enviar(dados) {
  const texto = String(dados.texto || '').slice(0, 3000);
  if (!texto) return;
  let destinos;
  if (!dados.para || dados.para === 'todos') {
    destinos = AUTORIZADOS;
  } else if (autorizado(dados.para)) {
    destinos = [soDigitos(dados.para)];
  } else {
    console.warn(`bot/saida: destino ${mascarar(dados.para)} não autorizado. Mensagem descartada.`);
    return;
  }
  for (const numero of destinos) {
    try {
      const chatId = dados.chat && destinos.length === 1 ? dados.chat : await idDoWhatsApp(numero);
      if (!chatId) {
        console.warn(`O número ${mascarar(numero)} não tem WhatsApp.`);
        continue;
      }
      try {
        await wa.sendMessage(chatId, texto);
      } catch (erro) {
        // Se o chat veio como LID e falhou, tenta pelo número autorizado.
        const alternativo = await idDoWhatsApp(numero);
        if (!alternativo || alternativo === chatId) throw erro;
        await wa.sendMessage(alternativo, texto);
      }
      console.log(`-> ${mascarar(numero)}: ${texto.slice(0, 60)}`);
    } catch (erro) {
      console.error(`Falha ao enviar para ${mascarar(numero)}:`, erro.message);
    }
  }
}

process.on('SIGINT', async () => {
  console.log('Encerrando o bot.');
  try {
    await wa.destroy();
  } catch {
    // ignora
  }
  mq.publish(TOPICO_STATUS, 'offline', { qos: 1, retain: true }, () => mq.end(false, {}, () => process.exit(0)));
});

console.log('Iniciando o WhatsApp. Na primeira vez pode levar um minuto.');
wa.initialize();
