import UIKit
import WebKit
import AVFoundation

final class Shell: UIViewController, WKScriptMessageHandler, WKNavigationDelegate, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
    var web: WKWebView!
    var torch: AVCaptureDevice?
    var torchTimer: Timer?
    let root = Bundle.main.resourceURL!.appendingPathComponent("web", isDirectory: true)
    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        UIDevice.current.isBatteryMonitoringEnabled = true
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "diagnostics")
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(web)
        NSLayoutConstraint.activate([web.topAnchor.constraint(equalTo:view.safeAreaLayoutGuide.topAnchor),web.bottomAnchor.constraint(equalTo:view.safeAreaLayoutGuide.bottomAnchor),web.leadingAnchor.constraint(equalTo:view.leadingAnchor),web.trailingAnchor.constraint(equalTo:view.trailingAnchor)])
        web.loadFileURL(root.appendingPathComponent("index.html"), allowingReadAccessTo: root)
        NotificationCenter.default.addObserver(self, selector: #selector(background), name: UIApplication.willResignActiveNotification, object: nil)
    }
    @objc func background() { turnOff() }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy)->Void) {
        guard let u = action.request.url, u.isFileURL, u.standardizedFileURL.path.hasPrefix(root.standardizedFileURL.path + "/") else { decisionHandler(.cancel); return }
        decisionHandler(.allow)
    }
    func result(_ v:[String:Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject:v), let json=String(data:data,encoding:.utf8) else {return}
        DispatchQueue.main.async { self.web.evaluateJavaScript("window.nativeDiagnosticResult && window.nativeDiagnosticResult("+json+")",completionHandler:nil) }
    }
    func snapshot() {
        let d=UIDevice.current
        var r:[String:Any]=["op":"snapshot","platform":"iOS"]
        if d.batteryLevel >= 0 && d.batteryLevel <= 1 {r["level"]=Double(d.batteryLevel)*100}
        switch d.batteryState {case .charging:r["charging"]="Şarj oluyor";case .full:r["charging"]="Dolu / şarj bağlı";case .unplugged:r["charging"]="Şarj bağlı değil";default:r["charging"]="Bilinmiyor"}
        switch ProcessInfo.processInfo.thermalState {case .nominal:r["thermal"]="Nominal";case .fair:r["thermal"]="Orta";case .serious:r["thermal"]="Yüksek";case .critical:r["thermal"]="Kritik";@unknown default:r["thermal"]="Bilinmiyor"}
        result(r)
    }
    func turnOff() {
        torchTimer?.invalidate();torchTimer=nil
        if let d=torch {do {try d.lockForConfiguration();d.torchMode = .off;d.unlockForConfiguration()}catch{}}
        torch=nil
    }
    func flashOn() {
        turnOff()
        guard let d=AVCaptureDevice.default(for:.video),d.hasTorch,d.isTorchAvailable else {result(["op":"flashOn","message":"Flaş donanımı erişilemiyor."]);return}
        do {try d.lockForConfiguration();defer{d.unlockForConfiguration()};try d.setTorchModeOn(level:0.3);torch=d
            result(["op":"flashOn","message":d.isTorchActive ? "Flaş etkinliği cihazdan doğrulandı." : "Flaş açılma isteği verildi; ışık doğrulanmadı."])
            torchTimer=Timer.scheduledTimer(withTimeInterval:15,repeats:false){[weak self] _ in self?.turnOff();self?.result(["op":"flashOff","message":"15 saniyelik süre doldu, flaş kapatıldı."])}
        } catch {result(["op":"flashOn","message":"Flaş açılamadı."])}
    }
    func camera() {
        guard UIImagePickerController.isSourceTypeAvailable(.camera),presentedViewController==nil else {result(["op":"camera","message":"Kamera erişilemiyor."]);return}
        let picker=UIImagePickerController();picker.sourceType = .camera;picker.delegate=self;picker.allowsEditing=false;present(picker,animated:true)
    }
    func imagePickerControllerDidCancel(_ picker:UIImagePickerController){picker.dismiss(animated:true);result(["op":"camera","message":"Kamera testi iptal edildi."])}
    func imagePickerController(_ picker:UIImagePickerController,didFinishPickingMediaWithInfo info:[UIImagePickerController.InfoKey:Any]){
        picker.dismiss(animated:true)
        if let image=info[.originalImage] as? UIImage {result(["op":"camera","message":"Kamera test görüntüsü alındı; kaydedilmedi.","width":Int(image.size.width*image.scale),"height":Int(image.size.height*image.scale)])}
        else {result(["op":"camera","message":"Test görüntüsü alınamadı."])}
    }
    func network(){
        var req=URLRequest(url:URL(string:"https://smart-battery-diagnostics-panel.vercel.app/network-probe.json?native="+UUID().uuidString)!,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:8)
        req.httpMethod="GET"
        let start=ProcessInfo.processInfo.systemUptime
        URLSession.shared.dataTask(with:req){ data,response,error in
            let ok=(response as? HTTPURLResponse)?.statusCode==200 && data.flatMap{try? JSONSerialization.jsonObject(with:$0) as? [String:String]}?["probe"]=="ok" && error==nil
            var r:[String:Any]=["op":"network","message":ok ? "Sunucu yanıtı doğrulandı." : "Bağlantı doğrulanamadı."]
            if ok {r["ms"]=(ProcessInfo.processInfo.systemUptime-start)*1000}
            self.result(r)
        }.resume()
    }
    func exportReport(_ payload:[String:Any]) {
        guard let name=payload["name"] as? String,let content=payload["content"] as? String,content.utf8.count<=25000000,
              name.range(of:"^[A-Za-z0-9_.-]{1,100}\\.(csv|json|txt|tsv)$",options:.regularExpression) != nil else {return}
        let dir=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString,isDirectory:true)
        do {
            try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true)
            let url=dir.appendingPathComponent(name)
            try content.write(to:url,atomically:true,encoding:.utf8)
            let share=UIActivityViewController(activityItems:[url],applicationActivities:nil)
            share.popoverPresentationController?.sourceView=view
            share.popoverPresentationController?.sourceRect=CGRect(x:view.bounds.midX,y:view.bounds.midY,width:1,height:1)
            share.completionWithItemsHandler={_,_,_,_ in try? FileManager.default.removeItem(at:dir)}
            present(share,animated:true)
        } catch {try? FileManager.default.removeItem(at:dir)}
    }
    func userContentController(_ userContentController:WKUserContentController,didReceive message:WKScriptMessage){
        guard message.frameInfo.isMainFrame else{return}
        if let payload=message.body as? [String:Any],payload["op"] as? String=="export"{exportReport(payload);return}
        guard let op=message.body as? String else{return}
        switch op {case "snapshot":snapshot();case "camera":camera();case "flashOn":flashOn();case "flashOff":turnOff();result(["op":"flashOff","message":"Flaş kapatma isteği uygulandı."]);case "network":network();default:break}
    }
}
@main final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window:UIWindow?
    func application(_ application:UIApplication,didFinishLaunchingWithOptions launchOptions:[UIApplication.LaunchOptionsKey:Any]?) -> Bool{
        window=UIWindow(frame:UIScreen.main.bounds);window?.rootViewController=Shell();window?.makeKeyAndVisible();return true
    }
}