# CANO R1-V2 — Rev W / 3 Aralık 2026

## Motor arayüzünün gerçek kaynak izlemesi + enerjisiz OEM-uyum kuponları

Bu paket, Rev V'nin 104 dişli kayış ve 625 rulmanlı tezgâh ölçüm aparatına **yeni, gerçek CAD arayüz-destekli bir kontrol** ekler. Dört eksenli fiziksel robotun bittiğini iddia etmez.

### Bu turda gerçekten yapılan iş

1. ROBOTIS resmi XL330 e-Manual'daki `XL330.stp` bağlantısı ve parça ailesi doğrulandı: https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/ . Resmî doğrudan indirmenin bu çalışma ortamında başarısız olması nedeniyle *resmî sunucudan aynı STEP baytlarını* doğrulayamadık.
2. Aynı dosyanın üçüncü taraf açık mühendislik deposundaki `XL-XC-330-official-source.stp` kopyası GitHub bağlantısı üzerinden **bayt düzeyinde okundu**. Sabit Git commit `49366545668241b4082c389c75da1d43b092b3b3` için blob SHA-1 `71333f095d26cca626eab52f039126109d2fdb30`, okunmuş STEP dosyası 773.339 bayt, SHA-256 `410c6899a6f1c8c3c56ef22dad53168c109f1faef652942b0d532e3ef8d49b94`.
3. Aynı üçüncü taraf projenin eski teknik notunda STEP için SHA-256 `e2f7b060801a1d6a21f23bca2554f29a402f7d73b8498cb201c9e6adf3139eb6` yazıyor. **İki hash farklı.** Bu uyuşmazlığın sebebini kesin kanıtlayamadık; dosyayı OEM üretim referansı olarak **RED** durumuna alıyoruz. Bu, resmî CAD'i doğrulamış olmak değildir.
4. Üçüncü taraf STEP'nin geometrik CIRCLE/AXIS2/CARTESIAN_POINT kayıtlarından z=0 düzleminde yaklaşık `X=±8mm, Y=7.5/-22.5mm` merkezler ve `r=0.8mm` daireler gözlendi. Buradan **16×30mm yalnız kaynak adayı** delik deseni çıkarıldı. Daire çapı motor diş standardı veya vida gevşeklik ölçümü değildir; yerel assembly referanslarını, vida yönünü veya gerçek yük aktarımını ispatlamaz.
5. Bu aday desen için fiziksel olarak basılabilir fakat **yalnız enerjisiz test kuponu** olan üç ayrı CadQuery STEP/STL dosyası (2.0 / 2.2 / 2.4mm deneme delikleri; 23×39×3mm plaka) oluşturuldu. Birlikte 3-mesh GLB önizlemesi hazırlandı. **Doğrudan robot motor braketi değildir.**
6. Yeni `audit_vendor_step.py`, elinize geçecek motor STEP'i kaynak pin ile kıyaslar; uyuşmayan SHA için exit=2 ve bütün üretim/enerjilendirme alanları false/NO_GO verir. SHA eşleşse dahi bu yazılım **tek başına fiziksel güvenlik onayı vermez**.
7. `test_revW.py` içinde **19/19** pozitif-negatif test geçti: sahte/bozuk STEP, değişen checksum, kapalı STEP BRep, STL manifold/solid, delik silindiriyle Boolean boşluk, geçmiş Rev V SHA, güvenlik kapısı negatifleri.

### Gerçek test için önerilen sıra (motorlar ENERJİSİZ)

- **Ölç:** Orijinal fiziksel XL330/XC330 gövdesinin delik merkezlerini, delik yönünü, gerçek vida çapını, erişim yüzünü ve çıkış mili/horn montajını teknik resim + mastar ve kumpasla belirle.
- **Aday kuponları yalnız elle dene:** 2.0/2.2/2.4mm baskı sonrası deliği ölç; uygunluk tespit edilene kadar motor vida bağlantısını zorlayıp dişleri bozma.
- **Mekanik yük yolunu ayır:** Motor merkez deliği hiçbir şekilde 625 rulman için uydurulan 5mm test pimi değildir; kasnak/horn ile yük taşıyan yatak ve yaw gövdesi **ayrı ayrı mühendislik hesabı** gerektirir.
- **Başarısız kaynak kapısı:** Motorun OEM yayımlanmış kaynak resminin SHA'sı ve STEP gerçek BRep kayıtları bağımsızca teyit edilmeden yeni motor bağlantısı tasarımı için `NO_GO` kalır.
- **Son güvenlik:** Tam hareket çarpışması, karşıdenge, bağımsız düşme freni, çift kanallı donanımsal E-stop, sürekli tork/ısıl, yorulma, gerçek yük ve montaj tolerans testleri **henüz yok**. Robotu çalıştırma.

### Paket ve çalıştırma

`python revW_vendor_interface.py` yeni STEP/STL/GLB kuponu yeniden üretir.
`python -m unittest test_revW -v` yeni otomatik testleri çalıştırır.
`python audit_vendor_step.py ./XL-XC-330-official-source.stp` STEP varsa tarihsel hash uyumsuzluğunda **exit 2** döndürür.
`python verify_package.py` kapalı ZIP SHA listesi + Rev V tarihsel tam paket + Rev W testlerini yeniden denetler.

*Not*: `input/RevV_original_provenance.zip` eski Rev V'nin aynısıdır; korunan SHA-256 `87376552a92700119da6ff936221902a5bbb83043c9291de655d9fb5a9fe4ae3`. Üçüncü taraf STEP'nin ikili baytları **yeniden dağıtılmıyor**; kaynak URL, hash ve saptanan geometrik özellikler dışında hiçbir OEM imalat CAD'i bu arşivde bulunmuyor.

**Üretim, motor enerjilendirme, fiziksel robot onayı: KESİN NO-GO.**