# CANO R1-V2 — Rev U / 3 Aralık 2026
## GT2 hatve–dış çap uyumsuzluğu ve CAD katı çakışma düzeltmesi

**Karar: Yalnız hesap/CAD referans düzeltmesi doğrulandı. Gerçek kayış/dişli kavraması, motor mili, yatak ve robot fiziksel güvenliği hâlâ NO-GO.**

### Rev T'de bulunan gerçek problem

Doğrudan Rev T STEP katıları OpenCascade `intersect` ile kontrol edildi. Kayışın eski, katı bant olarak çizilmiş referans zarfı, büyük kasnağın katısına **688.396542 mm³**, motor kasnağının katısına **214.687995 mm³** nüfuz ediyordu. Kasnaklar birbirleriyle kesişmiyordu. Bu hata Rev T'nin 48 geçer testine rağmen yakalanmamıştı: o testler gerçek dişli–kayış teması içermiyordu.

60 ve 20 dişli, 2 mm hatve tasarımında nominal hatve çapları sırasıyla `120/pi ≈ 38.197 mm` ve `40/pi ≈ 12.732 mm` olmalıdır. GT2/2GT için **referans** diş tepe dış çapı, hatve çapından `0.508 mm` düşüktür: 60T için **37.689186 mm**, 20T için **12.224395 mm**. Oysa önceki blank kasnaklarda **40.8 mm** ve **15.2 mm** vardı: ikisi de hatve çapından bile büyüktü. Bu, gerçek dıştaki hatve çizgisiyle geometrik olarak tutarsızdı.

GT2 boyutsal ilişki için dış kaynaklar:
- GT2 nominal pulley outside vs pitch diameter: https://cadfold.com/guides/gt2-htd-3m-5m-timing-belt-length-and-pulley-pitch-chart/
- DYNAMIXEL XL330 OEM dimensional drawings: https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/

### Gerçek yazılım/CAD onarımı

`revU_pulley_audit.py` şu işlemleri yapıyor:

1. Özgün 45 bileşenli Rev C GLB SHA-256 `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d` değerini fail-closed doğrular.
2. Eski üç STEP katısını geri yükler, iki nüfuz etme hacminin gerçek büyüklüğünü bağımsız OCC kesişimiyle hesaplar; hata kanıtı kaybolursa onay vermez.
3. 20/60 nominal GT2 diş-tepe **boş ve dişsiz kasnak referanslarını**, 104T kayışın *hatve uzunluğunu* değiştirmeden üretir (208mm, eksenler arası 62.702785mm).
4. Eski **gerçek kayış diye yanlış anlaşılabilen katı bant** yerine *yalnız hatve yolunun dışındaki görsel kılavuz referansını* üretir. Bu parçanın fiziksel kayış, diş, germe ve kavrama olmadığını hem dosya adında hem de sonuç JSON'unda işaretler.
5. Yeni üç STEP, üç STL ve özgün 45 parça + 3 referans unsur içeren **48 nesneli GLB** sahnesini üretir. Yeni rehber ile kasnaklar arasında CAD nüfuz hacmi 0 mm³ olur. **Bunu gerçek GT2 kayışın çakışmasızlığı kanıtı olarak kullanmaz.**
6. Gerçek OEM STEP/spline/montaj/yatak/şase yük aktarımı, bağımsız fren, düşme koruması ve çift kanallı donanımsal E-stop yoksa `physical_release=NO_GO` ve `power_up_permission=false` olarak bırakır.

Bu yeni katı modelin 0 mm³ sonucu yalnız **yeni bilerek temas etmeyen görselleştirme kılavuzu** içindir. Gerçek dişli kayış profilindeki kontrollü diş temasını ve yük aktarımını kesinlikle modellemez. Fiziksel montaj amacıyla STEP/STL basılmaz.

### Gerçek testler

- Rev U: **21/21 yeni Python/CAD test geçti** (yanlış eski model, doğru kaynak SHA, iki gerçek katı çakışması, GT2 dış çap ilişkisi, boyut ve yeni referans STEP, 48 nesneli GLB, fail-closed fiziksel NO-GO; ayrıca sentetik kesişme ve ayrık katı negatif testleri).
- Önceki Rev T: **48/48 regresyon testi taze tekrar geçti**. Eski paket `verify_package.py` manifest denetimi 27/27 PASS.
- Temiz klasör bu paket üzerinden yeniden test edilmeli; `verify_revU_package.py` bütün SHA ve model fiziksel NO-GO kontrolünü gerçekleştirir.

### Aktif tasarım kapısı

`CURRENT_ENGINEERING_GATE.json`, eski Rev T katı kasnak–kayış montajını **RETRACTED / invalid** kabul eder ve Rev U referansını **yalnız görsel** mühendislik modeli olarak sınıflandırır. Hem üretim hem motor gücü daima **NO-GO**.

### Çalıştırma

```bash
python -m pip install -r requirements.txt
python revU_pulley_audit.py
python -m unittest -v test_revU
python verify_revU_package.py
```

### FİZİKSEL NO-GO — açık kanıt kapıları

Gerçek OEM XL330/XC330 STEP dosyası (önceki denemelerde erişilemedi), çıkış mili ve horn, gerçek iki kasnağın dişli GT2 geometrisi, uygun dişli 208mm kapalı kayış mevcudiyeti, gerici, yan yük taşıyan rulman, 60T halka ile yaw gövdesi arasında pozitif moment bağlantısı, tüm-açı gerçek motor/kayış/kol/kablo çarpışması, servo sürekli termal tork ve akım, bağımsız fren ve fiziksel E-stop, üretim toleransları ve yorulma ölçümü eksiktir. Üretime veya enerjilendirmeye onay yok.