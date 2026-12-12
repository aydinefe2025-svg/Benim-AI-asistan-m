# CANO R1-V2 — Rev L: 4 eksenli dinamik, gerçek CAD ve motor hacim ön yerleşimi

**2 Aralık 2026 · YENİ YAZILIM/CAD ÖN-DENETİMİ · FİZİKSEL ROBOT NO-GO**

## Tamamlanan özgün teknik değişiklikler

- Özgün Rev C **45 CAD nesnesini** SHA-256 ile birebir doğrulayan, 4 hareket eksenli `yaw + shoulder + elbow + wrist` birleşik rijit-cisim dinamik modeli oluşturuldu. Rev K'de eksik olan **yaw atalet ve bağlı hareketleri** artık kapsıyor. Her parçanın gerçek GLB kapalı ağından **tam 3B merkezî atalet tensörü** hesaplanıyor. `M(q) q̈ + C(q,q̇)q̇ + g(q)` modeli 4×4 matrise genişletildi.
- Sabit **base** gövdesi hareketli atalet matrisi dışında; `yaw`, `pin_shoulder` ve üç hareketli grup kendi bağlantısına atandı. Altı *ölçülmemiş* shim ve dört temsili parça dışlandı. Malzeme yoğunlukları, mekanik bağlantı haritası ve mafsal eksenleri **hala hipotez**.
- Gerçek üretici dış gövde zarfı olan **20×34×26 mm** (XYZ modelinde 20×26×34 mm, sadece eksen yönü varsayımı) için 4 ayrı **STEP/STL referans katısı** ve 49 sahneli GLB verildi. Bu katılarda **vida delikleri, horn, gerçek mil arayüzü veya güç bağlantısı yoktur**. Dosyaları robotun güvenlik/taşıyıcı parçası diye basmayın.
- Merkezi motor zarfı ön yerleşiminde kaynak CAD ile nötr poz **AABB örtüşmeleri**: yaw 2, omuz 3, dirsek 3, bilek 3. AABB yalnız ön taramadır; gerçek solid çarpışmanın kanıtı değil.
- Alternatif **dışa kaydırılmış pitch motor gövdesi** nötr poz AABB taramasında omuz/dirsek/bilek için 0 örtüşme sağladı. Ancak çıkış yüzü-ekseni arası varsayımsal mesafe **14,5 / 16 / 16 mm** oldu. Gerçek aktarım şaftı, kaplin, yatak, motor vida bağlantısı, parça dayanımı veya sürekli hareket çarpışması doğrulanmadı; **montaj adayı onaylanmadı**. Yaw motoru hâlâ gövde geometrisiyle örtüşüyor.
- Dört ayrı servonun (her biri 18 ya da 23 g) gövde kütlesi **sabit/mekanik olarak ilgili upstream gruba** atandı; dışa kaydırma değişikliği de tekrar hesaplandı. Tutucuda ayrıca 0/10/25 g *varsayımsal* faydalı yük tarandı. Toplam **15 senaryo × 256 durum**. Bunlar rastgele örneklem **tepe** değerleridir, garantili tork üst sınırı veya gerçek güç seçimi **değildir**.
- Rev K üç-pitch modelinin `yaw=0` özel hâlinde yeni modelin pitch kütle matrisi ve yerçekimi vektörüyle sayısal **birebir eşleştiği** çapraz doğrulandı. Tekrar edilen kaynak fizik kanunları: potansiyel türevi, kinetik enerji üzerinden atalet, `dE/dt`-Coriolis eşitliği, pozitif özdeğer.
- **48/48 yeni ve çapraz yazılım/CAD testi geçer**, `output/TESTS.log` kaydedilir. Kaynak GLB SHA'sı yanlışsa analiz durur.

## Kritik matematiksel karar

Bu **kısmi** geometri için 1,25 g/cm³ polimer, 7,85 g/cm³ metal varsayımlarıyla kütle **165,360 g**. Varsayımsal dört adet 18 g servo eklenirse 237,360 g; dört adet 23 g servo eklenirse 257,360 g. Kablosuz bağlantı, fren, karşıdenge aktüatörü, batarya ve diğer gerçek bileşenler **dahil değil**. Tarihsel 149,536 g hedefiyle bu ailelerden kurulan model **uyumlu değil**. Bu, motor satın alma, güvenli hız veya sürekli yük kararı değildir.

**Örnek sınır koşulları:** tüm eklemler `|q̇| ≤ 1 rad/s`, `|q̈| ≤ 2 rad/s²`; 256 rastgele örnek; sınırlı açılar: yaw ±120°, omuz −25..100°, dirsek −145..0°, bilek ±90°. Gerçek yakalanan en yüksek torkun garantisi yoktur. Sürtünme, gerçek dişli verimi, motor çıkışı termal-zaman sınırları, yük darbesi, yay-kablo, esnek kol ve gerçek eksen toleransları dışarıdadır.

## Asgari, gerçek fiziksel engeller

1. Doğrulanmış gerçek malzeme/filament ve metal parçaların kütlesi, gerçek bağlantı eksenlerinin ölçümü, M2 baskı kalibrasyon kuponu ölçümleri, ped sıkışma/kayma ve bağlantı yorulması.
2. Üretici **resmî STEP** servo modeli, mil-yatak ve horn arayüzü, vida/torque aktarım çizimi, kablo rotası, motor gövdesi gerçek yerleşimi ve *tam sürekli yörünge* çarpışma denetimi.
3. Tüm yüklerle yeterli **sürekli** motor torku, sıcaklık, enerji, titreşim ve dinamik güvenlik katsayısı testleri; katalog `stall torque` sürekli tork değildir.
4. Gerçek ve doğrulanmış yukarı/aşağı karşıdenge aktarımı, bağımsız düşme engelleyici (güç kaybında tutma), donanımda iki kanallı acil durdurma ve bağımsız yeniden başlatma, risk analizi.
5. Baskı, kaynak malzeme testleri, FEA ağ yakınsaması, montaj toleransı, yük döngüleri, titreşim/ısıl fiziksel prototip deneyleri.

**Son karar:** yalnız hesaplama/kısıt ön denetim deltasının kod/test/kısmi CAD çıktısı doğrulandı. **Motor, robot üretimi ve enerjilendirme kesinlikle NO-GO**; fiziksel donanım monte edilmedi. Tam robot veya gerçek emniyet belgesi değildir.

## Yeniden üretim

Python 3.11+, `numpy`, `trimesh`, `cadquery` (STEP/STL üretimi) gereklidir:

```bash
python -m unittest test_revL test_cad test_layout -v
python revL_4dof.py SOURCE_CAD/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --out output/SCENARIOS.json --samples 256
python cad_motor_envelopes.py SOURCE_CAD/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb output/motor_envelopes
python outboard_layout.py SOURCE_CAD/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb output/motor_envelopes
```

Resmî üretici datasheet referansı: [XL330](https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/) / [XC330](https://emanual.robotis.com/docs/en/dxl/x/xc330-t288/) — kütle ve boyut; stall torkunun sürekli kapasite olmadığı uyarısı. [ISO 13850](https://www.iso.org/standard/59970.html) yalnız güvenlik tasarımına referanstır, uygunluk kanıtı değildir.

`SOURCE_CAD/*.glb` özgün Rev C'den doğrulanmış kopyadır. `output/motor_envelopes/*REFERENCE_ONLY*` görünüm ve tasarım-ön kontrolü içindir, **üretim/emniyet parçası değildir**.

**Özgün Rev C tam ZIP ve M2 kalibrasyon STL:** `SOURCE_CAD/` içinde ayrı korunmuştur (gerçek fiziksel test yok). `verify_package.py` paket içeriğinin hash/CRC ve özgün iki kaynak SHA değerini doğrular.