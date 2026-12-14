# CANO R1-V2 — Rev S: motor yönelimi ve montaj toleransı nedeniyle yanlış serbest bırakmayı engelleme

## Rev R'ye göre GERÇEK teknik fark

Rev R motor gövdesini özgün 45 parçalı Rev C GLB üzerinde **sadece bir yönelimde** (`20×26×34 mm`) ele alarak baştan uca 10mm nominal CAD ayrımını doğruladı. Fakat ROBOTIS'in verdiği **20×34×26 mm dış ölçülerin** gövdenin gerçekte hangi dünya eksenine bağlandığı, motor çıkış mili ve bağlantı yüzeyi doğrulanmamıştı.

Yeni `revS_orientation_gate.py` aynı kaynak SHA-256 ile 6 olası **eksene paralel** dikdörtgen zarf yönelimini inceler ve merkez noktası için ±0, ±1, ±2mm'lik **öngörülen yerleşim belirsizliğini AABB'yi her taraftan genişleterek** sınar. Bu fiziksel tolerans ölçümü değildir. Gerçek montajda ara açılar/rotasyonlar, horn ve miller daha büyük hacimler işgal edebilir. `Rev S` kesinlikle üretim dosyası değildir.

- Rev R seçilen `(20,26,34)` yöneliminde en düşük hareketli bilek model payı yalnız **10,04014 mm** idi.
- Başlangıç merkezinde `[0,-58,26] mm`, nominal altı yönelimden **yalnız üçü** tüm model testlerinden geçti. Diğer üçü taban ya da bilekte yeterli 10mm sınır kanıtı sağlamıyor (**UNKNOWN**, kesin fiziksel çarpışma demek değildir).
- ±1mm zarf belirsizliğinde tüm altı yönelim ortak geçişi yok.
- ±2mm belirsizliğinde ilkinin bile zemin boşluğu **7mm** ile örnek **8mm** tasarım ön-kriterini sağlamıyor; bazı yönelimlerde bilek ayrımı da kanıtlanamıyor.

**Yeni kabul:** “ilk konum motor hacmiyle çakışmıyor” ifadesi tek yönelim-model ön çalışmasıdır. **Motor yönelimi/OEM STEP bilinmeden Rev R'nin konumu üretime açılamaz.** Gerçek motor mil yönü ve bağlantı delikleriyle uyumlu parça seçimi yapılmadığından 61mm aktarma düzeneği bitirilmiş sayılmaz.

## Kaynak ve doğrulama

Kaynak GLB sha256: `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d`. Kullanılan ROBOTIS resmi bilgisi: https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/ (20×34×26mm; 18g), https://emanual.robotis.com/docs/en/dxl/x/xc330-t288/ (20×34×26mm; 23g). Üreticinin `XL330.stp` dosyası web sayfasından bağlantılıdır fakat burada indirilemedi; resmi CAD geometrisi doğrulanamadı. Üç GLB/STEP önizlemesi **yalnızca farklı boyutlu kutudur**, üzerinde gerçek vida deliği veya motor şekli bulunmaz.

```bash
python -m unittest test_revS test_revS_preview test_revR -v
python revS_orientation_gate.py source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --out output
python build_revS_previews.py source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --out output/previews
python verify_revS_package.py
```

**NO-GO**: Bu tasarım yalnız motor yönelim ve yerleşim zarfı duyarlılığını kapsar. Gerçek OEM STEP, şaft/horn/montaj, yük taşıyan yataklar, güç aktarımı, akım/tork/sürekli sıcaklık, gerçek motor toleransı, kablo, fren/karşıdenge, fiziksel çift kanal E-stop ve prototip deneyleri eksiktir. Herhangi bir enerji komutu, üretim STL ya da motor satın alma kararı önerilmez.