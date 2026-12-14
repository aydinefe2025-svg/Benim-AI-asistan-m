# CANO R1-V2 Rev M — gerçek Rev C geometriyle zemin güvenliği düzeltmesi

**2 Aralık 2026 — fiziksel üretim ve enerjilendirme: NO-GO**

## Gerçek ve yeni bulgu

Rev L'deki kinematik varsayımları, Rev C'nin SHA-256 ile doğrulanmış gerçek 45 nesneli GLB geometrisinin tüm fiziksel aday katı köşelerine uyguladık. Önceki +100° omuz sınırı altında, `yaw=0°, shoulder=100°, elbow=0°, wrist=0°` duruşunda **tutucu geometri z=−184,000 mm** düzeyine iniyor. Referans taban z=0 düzlemine oturuyor. Bu nedenle eski açısal çalışma aralığı, *mevcut modelin varsayımlarında*, zemine penetrasyon gösteriyor ve reddedilmelidir. Bu kusur eski Rev L yazılım testlerinde denetlenmiyordu.

## Model için matematiksel çözüm

Önerilen, henüz firmware'e uygulanmamış yeni **varsayımsal hareket alanı**: yaw `[-120°,120°]`, omuz `[-25°,32°]`, dirsek `[-145°,0°]`, bilek `[-90°,90°]`.

- Kaynak `source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb`, beklenen SHA256: `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d`.
- Hareketli grup geometrilerinin x-z düzlemindeki **dışbükey kabuğu** kullanılıyor: rijit dönüşüm altında herhangi bir lineer yükseklik minimumunun dışbükey kabuk köşesinde gerçekleştiği cebirsel olarak geçerlidir.
- Yaw z ekseninde döndüğü için tek başına z'yi değiştirmez. Pitch üçlüsü için z = p1_z + d1_z cos(s)−d1_x sin(s) + d2_z cos(s+e)−d2_x sin(s+e) + d3_z cos(s+e+w)−d3_x sin(s+e+w). Bağlantı grubuna göre yalnız ilgili terimler kullanılır.
- Her kümülatif açı bağımsız kapalı aralık üzerinden **analitik trigonometrik en küçük değer** bulunarak toplanır. Bağımsız aralık yaklaşımı gerçek minimumu ancak daha düşük tahmin edebilir; bu nedenle sonuç **tüm açı kombinasyonları için muhafazakâr alt sınırdır**. Tam 360° veya daha geniş açıda min `−sqrt(dx²+dz²)` alınır. Kontroller kaynak modelinin rijit kinematik hipotezine koşulludur.
- Tanımlı dört eksenli alanda hareketli parçalarda kanıtlanan z-alt sınırları (mm): yaw **34,000**, üst kol **58,000**, ön kol **95,419**, bilek/uç **12,311**. **En düşük = 12,311 mm**, modelde seçilen 10mm tasarım ön-eşiğinin üstünde. Sabit taban z=0'a oturur ve bu 12,311 mm hesabına kasıtlı olarak dahil edilmez.
- Omuz +33° tüm alan için ancak **9,037 mm** garanti eder; +34° **5,753 mm**. Bu yüzden tasarım testi için +32° seçildi. Bu eşik fiziksel standardın belirlediği boşluk değildir; ihtiyatlı model kriteridir.
- Yeni aralık gerçek donanımda kalibre edilmiş **mekanik stop, sensör, iki kanallı donanım durdurma veya kullanıcı yaralanma güvenliği garantisi DEĞİLDİR**. Yeni sınırlar firmware'e yüklenmez, hiçbir motor sürülmez.

## Kodda gerçek düzeltme

- Rev L `revL_4dof.py` dosyasının 15 senaryoyu tarayan `scan()` metodundaki omuz üst limiti **+100° → +32°** değiştirildi. Yeni `CORRECTED_4DOF_SCENARIOS.json` dosyası **15×128 duruş** ile yeniden hesaplandı. Bu veri modelin kinematik koşullarına bağımlıdır, nihai motor tork sınırı değildir. Eski geniş alan için üretilen Rev L örnek hareketlerin fiziksel uygunluk iddiası geçersiz kabul edilir.
- Rev M **24 yeni test** ve mevcut Rev L üzerinde **48 regresyon testi** birlikte çalıştırıldı: **72/72 geçti**. Hiçbir firmware ya da gerçek motor hareketine bağlanmadı.

## Doğrulama

- `python -m unittest test_revM test_revL test_cad test_layout -v` ile **24/24 yeni** pozitif/negatif test; **1000 deterministik tam alan hareket duruşu** analitik alt sınırlarla karşılaştırılır.
- **100 ayrı tam 3B kaynak vertex dönüşümü** ile x-z dışbükey kabuk eşitliği sayısal olarak doğrulanır (3 hareketli grupta toplam 300 karşılaştırma).
- Eski +100° duruşu özellikle negatif kontrol; yanlış SHA, yok dosya, yanlış açı sınırı, NaN ve eski hareket zarfı kabul edilmez.
- Görselleştirme: `PREVIEW_OLD_100DEG_FLOOR_VIOLATION.glb`, `PREVIEW_NEW_32DEG_LIMIT_EXAMPLE.glb` (referans z=0 tabanı ile); bunlar yeni üretim parçaları değildir.

## Hâlâ çözülmemiş fiziksel işler

Gerçek mafsal eksenleri ve parça→link hiyerarşisi ölçülmedi; tüm sürekli **parça-parça** ve motor, kablo çarpışmaları, eksenel bağlantılar, etkin fren/düşme koruması, gerçek montaj, üretici sürekli tork/sıcaklık, karşıdenge ve donanımsal acil durdurma kanıtları yok. Önceki motor zarfı CAD'i montaj ve kuvvet aktarımı için hâlâ yetersizdir. Ön-kontrolün `PASS` olması **yalnız matematiksel modelin zemin-alt-limit testi** demektir; robot **NO-GO**.

## Kullanım

```bash
python -m unittest test_revM test_revL test_cad test_layout -v
python revM_ground_gate.py source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --out REV_M_GROUND_GATE.json
python preview_poses.py
python verify_package.py
```

Kaynak CAD'in özgün byte'ları değiştirilmez. Görünüm amaçlı pozlandırılan sahneler ayrı ve yalnız bilgilendirici dosyalardır.