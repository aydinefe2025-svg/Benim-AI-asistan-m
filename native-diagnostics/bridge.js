(()=>{'use strict';
const android=window.NativeDiagnostics,ios=window.webkit?.messageHandlers?.diagnostics;
if(!android&&!ios)return;
window.nativeExport=(name,content,type)=>{if(android)android.exportReport(String(name),String(content),String(type));else ios.postMessage({op:'export',name:String(name),content:String(content),type:String(type)});};
const get=id=>document.getElementById(id),dialog=get('info'),title=get('info-title'),desc=get('info-text'),extra=get('info-extra');let active='',timer=null;
function send(op){if(android)android.request(op);else ios.postMessage(op)}
function stop(){clearInterval(timer);timer=null;if(active==='flash')send('flashOff');active=''}
function textLine(k,v){const div=document.createElement('div');div.className='diagnostic-row';const h=document.createElement('strong'),p=document.createElement('span');h.textContent=k;p.textContent=v;div.append(h,p);extra.append(div)}
function button(name,fn){const b=document.createElement('button');b.className='action-link';b.textContent=name;b.onclick=fn;extra.append(b)}
function value(v,unit=''){return typeof v==='number'&&Number.isFinite(v)?v.toLocaleString('tr-TR',{maximumFractionDigits:2})+unit:'Ölçülemedi'}
window.nativeDiagnosticResult=(r)=>{if(!r||typeof r!=='object')return;if(r.op==='snapshot'){
 if(get('b-charge')){get('b-charge').textContent=value(r.level,'%');get('battery-source').textContent='Yerel işletim sistemi ölçümü · '+(r.platform||'');}
 if(!dialog.open||!['quick','charge','heat'].includes(active))return;
 extra.replaceChildren();desc.textContent='Cihazdan alınan yerel ölçüm · '+(r.platform||'');
 if(active!=='heat'){textLine('Pil seviyesi',value(r.level,'%'));textLine('Şarj durumu',r.charging||'Bilinmiyor');textLine('Pil akımı',value(r.currentMa,' mA'));textLine('Pil gerilimi',value(r.voltageV,' V'));textLine('Net pil gücü',value(r.powerW,' W'));textLine('Kalan yük miktarı',value(r.chargeMah,' mAh'));if(r.health)textLine('Sistem pil durumu',r.health);textLine('Not','Kalan yük nominal kapasite değildir; net pil gücü adaptör gücü değildir.');}
 if(active!=='charge'){textLine('Pil sıcaklığı',value(r.temperatureC,' °C'));textLine('Sistem termal durumu',r.thermal||'Ölçülemedi');textLine('Sıcaklık kapsamı','iOS termal durumu °C değildir. İşletim sisteminin vermediği değerler gösterilmez.');}
 return;
 }
 if(!dialog.open)return;
 if(r.op==='network'&&active==='network'){extra.replaceChildren();desc.textContent=r.message||'Bağlantı sonucu';textLine('HTTP yanıt süresi',value(r.ms,' ms'));return}
 if(r.op==='camera'&&active==='camera'){extra.replaceChildren();desc.textContent=r.message||'Kamera sonucu';if(r.width)textLine('Çekilen görüntü',r.width+' × '+r.height+' piksel');button('Tekrar dene',()=>send('camera'));return}
 if((r.op==='flashOn'||r.op==='flashOff')&&active==='flash'){extra.replaceChildren();desc.textContent=r.message||'Flaş sonucu';button('Flaşı aç',()=>send('flashOn'));button('Flaşı kapat',()=>send('flashOff'))}
};
function open(op){stop();active=op;title.textContent={quick:'Yerel hızlı test',charge:'Yerel canlı şarj ölçümü',heat:'Yerel ısı kontrolü',flash:'Yerel flaş testi',camera:'Yerel kamera testi',network:'Yerel bağlantı testi'}[op];desc.textContent='Ölçüm hazırlanıyor…';extra.replaceChildren();if(!dialog.open)dialog.showModal();if(['quick','charge','heat'].includes(op)){send('snapshot');timer=setInterval(()=>{if(dialog.open)send('snapshot');else stop()},1000)}else if(op==='flash'){desc.textContent='Flaşı açıp kapatarak dene. En fazla 15 saniye açık kalır.';button('Flaşı aç',()=>send('flashOn'));button('Flaşı kapat',()=>send('flashOff'))}else if(op==='camera'){desc.textContent='Kamera izniyle bir test fotoğrafı çek. Görüntü kaydedilmez veya gönderilmez.';button('Kamerayı aç',()=>send('camera'))}else send('network')}
dialog?.addEventListener('close',stop);addEventListener('pagehide',stop);
document.addEventListener('click',e=>{const b=e.target.closest('[data-device]');if(!b||!['quick','charge','heat','flash','camera','network'].includes(b.dataset.device))return;e.preventDefault();e.stopImmediatePropagation();open(b.dataset.device)},true);
if(get('b-charge')){send('snapshot');setInterval(()=>{if(!active)send('snapshot')},3000)}
})();