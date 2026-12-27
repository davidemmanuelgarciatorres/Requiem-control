// Página del panel. Se sirve desde el propio dispositivo, sin internet.
#pragma once
#include <pgmspace.h>
static const char PANEL_HTML[] PROGMEM = R"HTML(<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Eurelio Vision</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#141517;color:#e9eaec;font:16px/1.5 system-ui,sans-serif}
main{max-width:560px;margin:auto;padding:24px 16px 64px}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 8px}
p{margin:0 0 12px;color:#b4b7bd}label{display:block;margin:12px 0 4px}
input,select{width:100%;min-height:46px;padding:0 12px;font:inherit;color:inherit;background:#1f2124;border:1px solid #43474d;border-radius:6px}
input[type=checkbox]{width:22px;min-height:22px;vertical-align:middle;margin-right:8px}
button{min-height:46px;padding:0 18px;font:inherit;font-weight:600;border:0;border-radius:6px;background:#ff4f00;color:#141517;margin:12px 8px 0 0}
button.q{background:#2b2e32;color:#e9eaec}:focus-visible{outline:3px solid #ffb48f;outline-offset:2px}
dl{display:grid;grid-template-columns:1fr auto;gap:6px 16px;margin:0}dt{color:#b4b7bd}dd{margin:0;text-align:right;font-variant-numeric:tabular-nums}
#out img,#out audio{width:100%;margin-top:12px;border-radius:6px}#msg{min-height:24px;color:#ffb48f;margin-top:12px}[hidden]{display:none}
</style></head><body><main>
<h1>Eurelio Vision</h1><p>Prototipo educativo. No es un dispositivo médico.</p>
<form id="login"><label for="pin">PIN que aparece en la pantalla de las gafas</label>
<input id="pin" inputmode="numeric" autocomplete="off" maxlength="6" required><button>Entrar</button>
<p style="margin-top:12px">Si no lo ves, mantén pulsado el botón B un segundo.</p></form>
<div id="msg" role="status"></div>
<div id="app" hidden>
<h2>Conexión</h2><dl id="st"></dl>
<h2>Pruebas</h2><p>La cámara y el micrófono piden permiso en las gafas: hay que pulsar el botón A.</p>
<button data-t="display">Pantalla</button><button data-t="camera">Cámara</button><button data-t="mic">Micrófono</button><div id="out"></div>
<h2>Configuración</h2><form id="cfg">
<label for="ssid">Red Wi-Fi (2.4 GHz)</label><input id="ssid" maxlength="32" autocomplete="off">
<label for="password">Clave del Wi-Fi</label><input id="password" type="password" maxlength="63" autocomplete="new-password">
<label for="bridge">Dirección del puente</label><input id="bridge" type="url" maxlength="128" placeholder="http://192.168.1.50:8787">
<label for="token">Token del puente</label><input id="token" type="password" maxlength="128" autocomplete="new-password">
<label for="contrast">Brillo</label><input id="contrast" type="range" min="0" max="255">
<label><input id="mirror_h" type="checkbox">Voltear a lo ancho</label><label><input id="mirror_v" type="checkbox">Voltear a lo alto</label>
<button>Guardar</button></form></div></main>
<script>
const $=i=>document.getElementById(i);let pin='',filled=false,shown=false;
const say=t=>$('msg').textContent=t;
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'X-Eurelio-Pin':pin,'Content-Type':'application/json'},body:body&&JSON.stringify(body)});
 if(!r.ok){const e=await r.json().catch(()=>({}));throw new Error(e.error||'Error '+r.status)}return r}
function rows(o){$('st').replaceChildren(...Object.entries(o).flatMap(([k,v])=>{const a=document.createElement('dt'),b=document.createElement('dd');a.textContent=k;b.textContent=v;return[a,b]}))}
async function tick(){const s=await(await api('/api/status')).json();
 rows({'Puente':s.online?'En línea, '+s.latency_ms+' ms':s.setup_mode?'Modo de configuración':s.error||'Sin enlace','Dirección':s.ip,'Señal Wi-Fi':s.rssi?s.rssi+' dBm':'—','Pantalla':s.display?'Responde':'No responde','Cámara':s.camera,'Memoria libre':Math.round(s.heap/1024)+' kB','PSRAM libre':(s.psram/1048576).toFixed(1)+' MB','Encendido':Math.round(s.uptime_s/60)+' min','Firmware':s.firmware});
 if(!filled){filled=true;for(const k of['ssid','bridge','contrast'])$(k).value=s.config[k];for(const k of['mirror_h','mirror_v'])$(k).checked=s.config[k];
  $('password').placeholder=s.config.has_password?'Guardada; escribe para cambiarla':'';$('token').placeholder=s.config.has_token?'Guardado; escribe para cambiarlo':''}
 if(s.result&&!shown){shown=true;const r=await api('/api/test/result'),u=URL.createObjectURL(await r.blob()),e=document.createElement(s.result==='photo'?'img':'audio');
  if(s.result==='photo')e.alt='Foto de prueba';else e.controls=true;e.src=u;$('out').replaceChildren(e);say(s.result==='photo'?'Foto de prueba recibida. Ya se borró de las gafas.':'Nivel medio: '+r.headers.get('X-Eurelio-Dbfs')+' dBFS. Ya se borró de las gafas.')}}
$('login').onsubmit=async e=>{e.preventDefault();pin=$('pin').value;try{await tick();$('login').hidden=true;$('app').hidden=false;say('');setInterval(()=>tick().catch(x=>say(x.message)),2000)}catch(x){say(x.message)}};
document.querySelectorAll('[data-t]').forEach(b=>b.onclick=async()=>{shown=false;$('out').replaceChildren();try{await api('/api/test',{what:b.dataset.t});say(b.dataset.t==='display'?'Mira la pantalla. El botón A la cierra.':'Pulsa A en las gafas para dar permiso.')}catch(x){say(x.message)}});
$('cfg').onsubmit=async e=>{e.preventDefault();const c={ssid:$('ssid').value,bridge:$('bridge').value,contrast:+$('contrast').value,mirror_h:$('mirror_h').checked,mirror_v:$('mirror_v').checked};
 if($('password').value)c.password=$('password').value;if($('token').value)c.token=$('token').value;
 try{const r=await(await api('/api/config',c)).json();say(r.restart?'Guardado. Las gafas se reinician y se conectan a tu red.':'Guardado.')}catch(x){say(x.message)}};
</script></body></html>)HTML";
