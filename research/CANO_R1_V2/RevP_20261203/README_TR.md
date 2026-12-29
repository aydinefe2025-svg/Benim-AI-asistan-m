# CANO R1-V2 — Rev P: komşu parçaların sürekli açı alanında CAD kesişmeme hesabı

**Durum (3 Aralık 2026): Yalnız idealize edilmiş CAD/kinematik modelinin hesaplama kapısı geçti; fiziksel robot üretim ve enerjilendirme izni: NO-GO.**

## Bu turda gerçekten değişen ne?

Rev O yalnızca her 1°'de sınırlayıcı kutu ve seçilmiş her 5°'de 141 OpenSCAD/CGAL katı kesişim testi yapmıştı; ara açılar tam kapsanmamıştı. Rev P, **1° örneklemesine bağlı olmayan muhafazakâr açı aralığı hesabı** geliştirdi. Bağlantıdaki her iki katının ortak ebeveyn hareketi kaldırıldıktan sonra göreli hareket tek eksende değerlendirilir. Her katı üçgen yüzeyi ve kaynak mesh, GLB'den doğrudan alınır.

**Kaynak:** `source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb`, SHA256 `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d`; sahnede 45 geometri nesnesi; önceki Rev N sınıflandırmasıyla bunların **35'i muhtemel fiziksel parça**, 10'u vekil/ölçülmemiş shim. Dört komşu link çifti için 1×2 + 2×8 + 8×8 + 8×16 = **210** potansiyel parça çifti bulunur.

**Yeni bulgu:** Rev O'nun 1° AABB taraması **8** çift belirlemişti. Rev P'nin tüm-açı interval sınırlayıcı kutu taraması **10** çift için kesin ayrım sağlayamadı; Rev O'nun atladığı iki çift `upper_top_clamp_revB–forearm` ve `upper_bottom_clamp_revB–forearm` idi. Bu iki çift için de ayrıca gerçek mesh üçgen mesafesi alt sınırı hesaplandı.

| Kapsam | Rev P sonuç |
|---|---:|
| Komşu grup içi tüm kaynak CAD parça çiftleri | 210 |
| Her açı için aralıkla kesin ayrı kalan AABB çiftleri (model) | 200 |
| AABB kararsız, triangle-mesh yüzey uzaklık sınırı ile ayrılan çiftler | 10 |
| Bütün 210 çift için model-içi kesişmeme | PASS |
| **Yeni Rev P testleri** | 20/20 PASS |
| Rev P + Rev O/N/M/L/CAD bütün regresyonları | **139/139 PASS** |
| Fiziksel motor/montaj/güvenlik onayı | **NO-GO** |

## Model ayrımı nasıl sağlanır?

1. `revP_continuous_broad.py` her bir parça çiftinin, tanımlı göreli eklem aralığı boyunca döndürülmüş sınırlayıcı kutularına muhafazakâr hata zarfı uygular. 200 çiftte kutular aynı anda kesişemez.
2. Kalan 10 çift `revP_continuous.py` ile üçgen-üçgen mesafesine geçirilir. Bir aralığın orta açısında minimum üçgen yüzeyleri arası mesafe `d` ve hareketli üçgenin dönme eksenine en uzak noktası `rho` ise **`d > rho × (açı genişliği/2) + 0.0001 mm`** olan alt aralıkta bütün olası açılar için yüzey kesişmesi dışlanır. Yetersiz aralıklar ikiye bölünür; sınır aşılırsa **UNKNOWN** oluşur, asla PASS üretilmez.
3. Bilek pimi–bilek gövdesinin −90..+90° aralığı hesap kaynaklarını yönetebilmek için bitişik **6 × 30°** parçaya ayrıldı; altı dosyanın eksiksiz birleşimi `revP_report.py` tarafından kontrol edilir. Diğer 9 çift tam eklem açı zarfında ayrı hesaplandı.
4. `triangle_geom.py`, 3B üçgen yüzeyleri arasındaki mesafeyi; nokta–üçgen, kenar–kenar ve üçgen içinden geçen kenar kesişimini birlikte değerlendirerek hesaplar. Yapay ara-açı çarpışması negatif testi `test_revP.py` içindedir.

Bu muhafazakâr hesap **kaynak üçgen mesh'inin mevcut sayısal doğruluğu** içinde geçerlidir. IEEE floating-point aritmetiğiyle hesaplanmıştır; formal theorem prover ile onaylanmış dışa-yuvarlanmış hesap değildir. **0.0001 mm sayısal hata payı; 3B baskı, yatak/bolt veya gerçek robot montaj toleransı değildir.**

## Çalıştırma

Linux/macOS/Windows, Python 3.13; `numpy 2.3.x`, `scipy 1.17.x`, `trimesh 4.11.x`, `numba 0.65.x`, `cadquery 2.8.x` (eski testlerde), OpenSCAD (Rev O gerçek CGAL kontrolünde).

```bash
python verify_package.py
python -m unittest test_revP test_revO test_revN test_revM test_revL test_cad test_layout -q
python revP_report.py --source source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --receipts receipts --out REBUILT_REV_P_REPORT.json
# İsteğe bağlı, bütün aday çiftlerin yoğun geometrik hesabını baştan üretmek (daha maliyetli):
python revP_recompute.py --source source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --out fresh_receipts
```

`revP_report.py` kaynak SHA'sını kontrol eder; 210 çiftin envanterini, 10 belirsiz geniş-faz çifti, 15 sonuç makbuzu ve bilek parçaları arasında açı boşluğu kalmamasını denetler. `revP_recompute.py` eski makbuzlara güvenmeden gerçek hesaplamayı sıfırdan yürütmek için verilir. **Başka donanım veya gerçek ölçüm kaynağı olmadan robotun üretime uygunluğunu söylemez.**

## Açık kalan üretim/güvenlik engelleri

- Motorların üretici CAD montaj arayüzleri, mil-yatak yük yolu ve yaw güç aktarımı doğrulanmadı. Önceki motor referans kutuları bu denetimde yok.
- Gerçek eklem merkezleri, parça-bağlantı hiyerarşisi, malzeme/yoğunluk, baskı ve M2 toleransları ölçülmedi. Mevcut link eşlemesi varsayımsal.
- Aynı katı linke ait birbirini kesen ayrı parça montajları, kablolar, hareketli motorlar, 10 referans/ölçülmemiş obje, gerçek faydalı yük ve deformasyon/ısıl/genleşme analiz edilmedi.
- Çalışan karşıdenge, bağımsız düşme koruması, donanımsal çift kanallı acil durdurma, fren, tork-hız/sürekli ısı testleri, düşme ve yorgunluk deneyleri yok.
- Önceki Rev N'nin altı komşu olmayan grup çifti ve Rev M'nin zemin sınırı ayrı kaynaklı sayısal model kontrolleridir; bu Rev P raporu onların sonuçlarını yeni bir fiziksel sertifika olarak kullanmaz.

**Kapanış:** *Rev P komşu grup 210 parça çifti için matematiksel kesişmeme değerlendirmesi tamam. Gerçek robotun güvenli montajı ve motor enerjilendirmesi NO-GO.*