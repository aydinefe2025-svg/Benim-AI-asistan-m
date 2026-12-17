package tr.aydin.diagnostics;
import android.app.Activity;
import android.os.Bundle;
import android.os.BatteryManager;
import android.os.Handler;
import android.os.Looper;
import android.content.*;
import android.content.pm.PackageManager;
import android.hardware.camera2.*;
import android.provider.MediaStore;
import android.graphics.Bitmap;
import android.net.Uri;
import android.webkit.*;
import org.json.JSONObject;
import java.net.*;
import java.nio.charset.StandardCharsets;

public class MainActivity extends Activity {
 WebView web; Handler h=new Handler(Looper.getMainLooper()); String torchId=null; String pending=null;
 ValueCallback<Uri[]> chooser; String reportContent=null;
 final Runnable autoOff=()->{off();send("flashOff","15 saniyelik süre doldu, flaş kapatıldı.");};
 @Override public void onCreate(Bundle b){super.onCreate(b);web=new WebView(this);setContentView(web);
  WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);s.setDomStorageEnabled(true);s.setAllowFileAccess(true);s.setAllowContentAccess(true);s.setAllowUniversalAccessFromFileURLs(false);s.setAllowFileAccessFromFileURLs(false);
  web.addJavascriptInterface(new Bridge(),"NativeDiagnostics");
  web.setWebViewClient(new WebViewClient(){@Override public boolean shouldOverrideUrlLoading(WebView w,WebResourceRequest r){return !r.getUrl().toString().startsWith("file:///android_asset/web/");}});
  web.setWebChromeClient(new WebChromeClient(){@Override public boolean onShowFileChooser(WebView w,ValueCallback<Uri[]> cb,FileChooserParams params){if(chooser!=null)chooser.onReceiveValue(null);chooser=cb;try{startActivityForResult(params.createIntent(),44);return true;}catch(Exception e){chooser.onReceiveValue(null);chooser=null;return false;}}});
  web.loadUrl("file:///android_asset/web/index.html");
 }
 void result(JSONObject o){runOnUiThread(()->web.evaluateJavascript("window.nativeDiagnosticResult && window.nativeDiagnosticResult("+o.toString()+")",null));}
 void send(String op,String message){try{JSONObject o=new JSONObject();o.put("op",op);o.put("message",message);result(o);}catch(Exception ignored){}}
 class Bridge {
 @JavascriptInterface public void exportReport(String name,String content,String type){runOnUiThread(()->{
  if(name==null||content==null||content.length()>25000000||!name.matches("[A-Za-z0-9_.-]{1,100}\\.(csv|json|txt|tsv)")||reportContent!=null)return;
  reportContent=content;
  try {Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);i.setType(name.endsWith(".json")?"application/json":"text/plain");i.putExtra(Intent.EXTRA_TITLE,name);startActivityForResult(i,45);}catch(Exception e){reportContent=null;android.widget.Toast.makeText(MainActivity.this,"Rapor kaydedilemedi.",android.widget.Toast.LENGTH_SHORT).show();}
 });}
 @JavascriptInterface public void request(String op){runOnUiThread(()->{switch(op){case "snapshot":snapshot();break;case "camera":case "flashOn":if(checkSelfPermission(android.Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED){pending=op;requestPermissions(new String[]{android.Manifest.permission.CAMERA},9);}else perform(op);break;case "flashOff":off();send(op,"Flaş kapatma isteği uygulandı.");break;case "network":network();break;default:break;}});}}
 void snapshot(){try{JSONObject o=new JSONObject();o.put("op","snapshot");o.put("platform","Android");Intent i=registerReceiver(null,new IntentFilter(Intent.ACTION_BATTERY_CHANGED));BatteryManager bm=(BatteryManager)getSystemService(BATTERY_SERVICE);
 if(i!=null){int l=i.getIntExtra(BatteryManager.EXTRA_LEVEL,-1),scale=i.getIntExtra(BatteryManager.EXTRA_SCALE,-1);if(l>=0&&scale>0&&l<=scale)o.put("level",100.0*l/scale);int st=i.getIntExtra(BatteryManager.EXTRA_STATUS,-1);o.put("charging",st==BatteryManager.BATTERY_STATUS_CHARGING?"Şarj oluyor":st==BatteryManager.BATTERY_STATUS_FULL?"Dolu":st==BatteryManager.BATTERY_STATUS_DISCHARGING?"Şarj olmuyor":st==BatteryManager.BATTERY_STATUS_NOT_CHARGING?"Şarj olmuyor":"Bilinmiyor");
 if(i.hasExtra(BatteryManager.EXTRA_TEMPERATURE)){int t=i.getIntExtra(BatteryManager.EXTRA_TEMPERATURE,Integer.MIN_VALUE);if(t!=Integer.MIN_VALUE)o.put("temperatureC",t/10.0);}
 int volt=i.getIntExtra(BatteryManager.EXTRA_VOLTAGE,-1);if(volt>0)o.put("voltageV",volt/1000.0);
 int current=bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW);if(current!=Integer.MIN_VALUE){o.put("currentMa",current/1000.0);if(volt>0)o.put("powerW",current/1000000.0*volt/1000.0);}
 int charge=bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CHARGE_COUNTER);if(charge>=0)o.put("chargeMah",charge/1000.0);
 int health=i.getIntExtra(BatteryManager.EXTRA_HEALTH,-1);o.put("health",health==BatteryManager.BATTERY_HEALTH_GOOD?"İşletim sistemi: iyi":health==BatteryManager.BATTERY_HEALTH_OVERHEAT?"İşletim sistemi: aşırı sıcak":health==BatteryManager.BATTERY_HEALTH_DEAD?"İşletim sistemi: ölü":health==BatteryManager.BATTERY_HEALTH_OVER_VOLTAGE?"İşletim sistemi: aşırı gerilim":"Bilinmiyor");}
 if(android.os.Build.VERSION.SDK_INT>=29){android.os.PowerManager pm=(android.os.PowerManager)getSystemService(POWER_SERVICE);o.put("thermal","Android termal durum kodu: "+pm.getCurrentThermalStatus());}result(o);
 }catch(Exception e){send("snapshot","Ölçüm alınamadı.");}}
 void perform(String op){if(op.equals("camera")){off();try{Intent intent=new Intent(MediaStore.ACTION_IMAGE_CAPTURE);startActivityForResult(intent,8);}catch(Exception e){send(op,"Kamera uygulaması açılamadı.");}}else{off();try{CameraManager cm=(CameraManager)getSystemService(CAMERA_SERVICE);for(String id:cm.getCameraIdList()){CameraCharacteristics cc=cm.getCameraCharacteristics(id);if(Boolean.TRUE.equals(cc.get(CameraCharacteristics.FLASH_INFO_AVAILABLE))&&Integer.valueOf(CameraCharacteristics.LENS_FACING_BACK).equals(cc.get(CameraCharacteristics.LENS_FACING))){torchId=id;cm.setTorchMode(id,true);h.postDelayed(autoOff,15000);send(op,"Flaş açma komutu kabul edildi; fiziksel ışığı kontrol et.");return;}}send(op,"Flaş donanımı bulunamadı.");}catch(Exception e){off();send(op,"Flaş açılamadı.");}}}
 void off(){h.removeCallbacks(autoOff);if(torchId!=null){try{((CameraManager)getSystemService(CAMERA_SERVICE)).setTorchMode(torchId,false);}catch(Exception ignored){}torchId=null;}}
 @Override protected void onPause(){off();super.onPause();}
 @Override public void onRequestPermissionsResult(int r,String[] p,int[] g){super.onRequestPermissionsResult(r,p,g);if(r==9&&pending!=null){String op=pending;pending=null;if(g.length>0&&g[0]==PackageManager.PERMISSION_GRANTED)perform(op);else send(op,"Kamera izni verilmedi.");}}
 @Override protected void onActivityResult(int r,int c,Intent i){super.onActivityResult(r,c,i);if(r==45){String content=reportContent;reportContent=null;if(c==RESULT_OK&&i!=null&&i.getData()!=null&&content!=null){try(java.io.OutputStream out=getContentResolver().openOutputStream(i.getData(),"w")){if(out==null)throw new java.io.IOException();out.write(content.getBytes(StandardCharsets.UTF_8));android.widget.Toast.makeText(this,"Rapor kaydedildi.",android.widget.Toast.LENGTH_SHORT).show();}catch(Exception e){android.widget.Toast.makeText(this,"Rapor kaydedilemedi.",android.widget.Toast.LENGTH_SHORT).show();}}}if(r==44&&chooser!=null){chooser.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(c,i));chooser=null;}if(r==8){if(c==RESULT_OK&&i!=null&&i.getExtras()!=null&&i.getExtras().get("data") instanceof Bitmap){Bitmap b=(Bitmap)i.getExtras().get("data");try{JSONObject o=new JSONObject();o.put("op","camera");o.put("message","Kamera test önizlemesi alındı; uygulama tarafından kaydedilmedi.");o.put("width",b.getWidth());o.put("height",b.getHeight());result(o);}catch(Exception e){send("camera","Görüntü doğrulanamadı.");}}else send("camera","Kamera testi iptal edildi veya görüntü alınamadı.");}}
 void network(){new Thread(()->{HttpURLConnection c=null;try{long start=android.os.SystemClock.elapsedRealtime();c=(HttpURLConnection)new URL("https://smart-battery-diagnostics-panel.vercel.app/network-probe.json?native="+System.nanoTime()).openConnection();c.setConnectTimeout(8000);c.setReadTimeout(8000);c.setInstanceFollowRedirects(false);c.setUseCaches(false);boolean ok=c.getResponseCode()==200;String body="";if(ok){try(java.io.InputStream in=c.getInputStream()){byte[] buf=new byte[512];int n=in.read(buf);if(n>0)body=new String(buf,0,n,StandardCharsets.UTF_8);}}ok=ok&&"ok".equals(new JSONObject(body).optString("probe"));JSONObject o=new JSONObject();o.put("op","network");o.put("message",ok?"Sunucu yanıtı doğrulandı.":"Bağlantı doğrulanamadı.");if(ok)o.put("ms",android.os.SystemClock.elapsedRealtime()-start);result(o);}catch(Exception e){send("network","Bağlantı doğrulanamadı.");}finally{if(c!=null)c.disconnect();}}).start();}
}