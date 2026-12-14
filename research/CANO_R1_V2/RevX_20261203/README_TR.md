# CANO R1-V2 Rev X — Yaw 3:1 kayış yük yolu ve servo güç uyuşmazlığı

**Tarih:** 3 Aralık 2026  
**Kapsam:** CAD ön-tasarım / yük taraması / yanlış besleme ve mil yanal yükü tespit kapısı.  
**Kesin karar:** Fiziksel robot **NO-GO**. Gerçek motor, kasnak, 625 rulman, kayış ve acil durdurma sistemi test edilmedi. Bu paket hiçbir koşulda üretim veya motor enerjilendirme yetkisi vermez.

## Yeni tespitler (Rev W ve Rev V üstüne)

1. **İki farklı servo gerilim uyumsuzluğu:** Resmî ROBOTIS XL330-M288-T giriş aralığı **3,7–6,0 V**, XC330-T288-T giriş aralığı **6,5–12,0 V**. Kesişim boş. Bu iki modeli aynı doğrudan güç iletkenine bağlamak reddedildi. Farklı regüle raylı, uygun yalıtımlı ve gerilim düşümü doğrulanmış bir güç mimarisi de *henüz tasarlanmadı*. TTL veri hattının ortak kullanılabilir olduğu da bu testten çıkarılamaz.
2. **Kayış yanal yükü:** 20T/60T 2 mm pitch, 104T/208 mm uzunluk ve merkezler **62,702785272 mm**. Motor küçük kasnak hatve yarıçapı **6,366197724 mm**. Statik dengede **T_sıkı−T_gevşek = τ_motor/r_motor**. Üretici *tahminî tork açıklaması* (gerçek doğrulanmış sürekli tork değil) XC330 için **0,184 Nm**, XL330 için **0,10 Nm**: kuvvet farkları sırasıyla **28,903 N**, **15,708 N**. XC330 11,1 V **0,92 Nm anlık stall** değerini sadece *üst risk ekranı* olarak ayrıca değerlendirince fark **144,513 N**; stall kesinlikle sürekli çalışma torkuna veya komut hedeflerine çevrilmez.
3. **Kasnak toplam yanal yükü:** Açık kayış geometrisinde eğim α≈11,7159° ve **F = √(((T_sıkı+T_gevşek)cosα)² + ((T_sıkı−T_gevşek)sinα)²)**. Gerçekte bilinmeyen kayış ön-gerilmesi sebebiyle **T_gevşek=0/5/10/20 N** *yalnız örnek çalışma senaryoları* tarandı. XC330 0,184 Nm + 10 N gevşek taraf varsayımında **F≈48,242 N** ve hayali 10mm konsol mesafesinde eğilme momenti **0,482 Nm**. Gerçek yapıdaki destek konumu ölçülmemiştir.
4. **Mil/yatak onaylanamaz:** ROBOTIS ürün kataloglarında XL330/XC330 için radyal yük sınırı **NA**. Bu nedenle motor çıkış miline doğrudan kayış yan yükü verilmesine onay yok; ayrı yataklı yük yolu, gerçek geometri ve gerçek rulman/yatak ve motor spline bağlantı testleri gerekiyor. Rev V'nin 625 fit aparatı da *yüklü yatak hesabı* değildir.
5. **Özgün kaynak ve SHA kapısı:** Bu çalışma önceki Rev W tam ZIP SHA256 **2674d92dbad8baa5550b1c6b8a05b539e2bfb3bea24d44704f1ff46357b7ed2e** ile, onun içinde korunan Rev V özgün ZIP SHA256 **87376552a92700119da6ff936221902a5bbb83043c9291de655d9fb5a9fe4ae3** eşleşmeden çalışmaz. Rev W'nin üçüncü taraf STEP SHA çatışması hâlâ **çözülmedi**; bütün Rev W 16×30mm delik mastarları BENCH-ONLY ve üretim bağlantısı için bilinmeyendir.

## Sayısal sonuçlar

| Motor | Üreticinin *tahminî* tork değeri | ΔT | 10 N gevşek taraf varsayımında yatay kasnak reaksiyonu | 85% varsayımsal verimle ideal çıkış torku |
|---|---:|---:|---:|---:|
| XL330-M288-T | 0,100 Nm | 15,708 N | 35,109 N | 0,255 Nm |
| XC330-T288-T | 0,184 Nm | 28,903 N | 48,242 N | 0,4692 Nm |

*Yukarıdaki reaksiyonlar gerçek sınır/rulman ömrü değildir; düşük ön-gerilme, ani durdurma, şok, sıcaklık, kayış ivmesi ve diş atlama doğrulanmamıştır. Ayrıca 85% aktarım verimi bir varsayımdır.*

## Gerçek kaynaklar

- ROBOTIS XL330-M288-T e-Manual: https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/ — **3,7–6,0 V**, önerilen 5 V.
- ROBOTIS XC330-T288-T e-Manual: https://emanual.robotis.com/docs/en/dxl/x/xc330-t288/ — **6,5–12,0 V**, önerilen 11,1 V.
- ROBOTIS America XL330: https://robotis.us/products/dynamixel-xl330-m288-t — **estimated rated** 0,10 Nm, 5 V; radyal yük **NA**.
- ROBOTIS America XC330: https://www.robotis.us/dynamixel-xc330-t288-t/ — **estimated rated** 0,184 Nm, 11,1 V; radyal yük **NA**.

## Tek komut tekrar

```bash
python revX_power_belt_gate.py
python -m unittest test_revX -v
python verify_package.py
```

Üretim ve motor gücü verme **yasak; fail-closed**. Fiziksel kanıt eksikleri: gerçek OEM STEP ve mil deliği, gerçek diş profili, kasnak rölantisi/ergi ve tork kilidi, kaynak robot gövdesine mekanik reaksiyon aktarımı, gerçek motor-kayış-kablo tüm açı çarpışmaları, motor termal sürekli tork, destek/bearing kapasitesi, gerçek M2/FDM toleransları, karşıdenge, düşme freni, iki-kanallı E-stop ve fiziksel yük/yorulma testleri.