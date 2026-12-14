# CANO R1-V2 — Rev Z: kama kanallı, tek parça göbekli yaw deneme modeli

**Kapsam: ENERJİSİZ TEZGÂH ÖN-TASARIMI. Fiziksel robot ve motor gücü kesin NO-GO.**

## Rev Y'den gerçek değişiklik

Rev Y'deki büyük 60T referans kasnak, iç çapı 20,4 mm olan **boş bir halka** idi. İçteki ayrı Ø20 mm merkezleme parçası, test miline ya da büyük halkaya tork taşımıyordu: arada çap bazında 0,4 mm boşluk vardı. Rev Z, mevcut Ø5 mm *dummy* yataklı mil için ilk **pozitif geometrik kama adayı** ortaya koyar:

- Dış OD **37,689186 mm** olan **dişsiz 60T kasnak gövdesiyle merkez göbek tek CAD katısı**, iç yatak/mil deliği Ø5,0 mm.
- Ø5,0 ×46 mm test milinde, kasnak orta yüksekliği Z=22..28 mm için yalnızca **aday** 2,0 mm genişlikli ve 0,9 mm merkez radyal derinlikli kama kanalı.
- Ayrı **2,0 mm geniş ×2,1 mm radyal boy ×6 mm eksenel boy** dikdörtgen test kaması; Ø5 mil ve yeni göbekle kendi kanallarına oturuyor. Tüm montajda **3 adet pozitif hacimli BRep solid** var; 3 ikili Boolean denetiminde hacimsel penetrasyon 0.
- Gerçek 104T / 208mm kayış ve dişleri bu üç parçada YOK. Gerçek motorla giriş mili kuplajı da YOK; gerçek robot yaw çıkışına bağlantı da YOK. Bu yalnız **kasnak boş göbek ↔ test mili** arasında biçim-kilidi için CAD adayıdır.

İdeal modelde XC330'nin **ölçülmemiş, üretici tahminî** 0,184 Nm torku ve varsayımsal 3:1 aktarma / %85 verim için yaw milinde 0,4692 Nm, 2,5mm yarıçapta 187,68 N, nominal kama kesme alanı 12 mm² ve ortalama 15,64 N/mm² *hesap örneği* oluşur. Bu bir izin verilen yük değildir: gerçek malzeme, kama standardı, boşluk toleransı, mil yorulması ve dişli kayış tasarımı bilinmiyor.

**Kritik açıklar:** Kama eksenel tutulmuyor; gerçek yatakların bilezikleri tutturulmuyor. 5mm şaft üzerindeki 2mm kama kanalı şaft kesitini zayıflatıyor; yorulma testi yok. 60T OD ve mil slotu üretim resmi değildir. Göbek dışı aktarma, GT2 diş profili, gerçek spline motor bağlantısı ve güvenlik frenleri yok. Makinede işlemek, yüke bağlamak veya enerji vermek onaylı değil.

## Kaynak doğrulaması

Rev Y tam arşiv SHA256: `79bca20e72e48cc649ffaa67ceb9a70e028211b1ccd92d540da51d449c9a0a14` (bu ZIP içinde tekrar paketlendi). Bu arşivde özgün 45-parça Rev C GLB `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d` ve Rev X ZIP `bbd28a1105c3714ae3fdf54902e83781573e52a7190491f2704f81a919aa5384` yer alıyor. Kaynak SHA değişirse yeniden üretim reddedilir.

Rev Z yeni **41 test**: eksik/bozuk arşiv reddi, eski boş halka modelinin reddi, kaymış kama/işlenmemiş mil sahte montajı reddi, orijinal 3 STEP dosyasının yeniden içe alınması, 3-mesh GLB ve fiziksel güvenlik NO-GO.

`replay_all.py`, Rev X ve Rev Y'yi **ZIP'ten tamamen bağımsız geçici dizinlere** açıp tekrar test eder. Bu tur sonuçları: **33 (X) + 44 (Y) +41 (Z) = 118 test, başarısız 0**. Rev Z sonuç JSON'u tekrar üretildiğinde baytları eşleşir; STEP dosyası programın/donanımın header değişiminden dolayı byte eşit olmak zorunda değil, BRep geçerliği ve hacimleri test edilir.

```
python verify_package.py
python -m unittest -q test_revZ
python replay_all.py
python revZ_keyed_hub.py
```

## Durum ve son karar

`physical_robot_release=NO_GO`, `real_robot_manufacture_authorized=false`, `energization_authorized=false`.

Bu sayılar ve katılar yalnız **kaynak model için geometrik doğrulamadır**. OEM montaj ve fiziksel güvenlik doğrulanana kadar hiçbir robot parçası hareket ettirilmez veya enerjilendirilmez.