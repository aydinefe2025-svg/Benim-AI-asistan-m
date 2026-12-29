# CANO R1-V2 Rev Q — Katı hacim içermesi bağımsız denetimi

**Tarih:** 3 Aralık 2026. **Fiziksel karar:** NO-GO. Bu bir üretilmiş/kurulmuş robot değildir.

## Yeni, giderilen mantık boşluğu

Rev P, 210 komşu CAD parça çifti için yüzey üçgenleri üzerinden tüm-açı boyunca kesişmeme hesabı üretmişti. Ancak bir kapalı katı, diğerinin tamamen **içinde** olduğunda yüzeyler çakışmazken katı hacimler kesişir. Rev P'nin yalnız `tri_tri_sq` mantığı bu durumu reddetmez. Sentetik iç içe iki kapalı kutuyla bu yanlış güven hissi **yeniden üretildi**.

Yeni `solid_winding.py` kaynak STL/GLB mesh'inin kapalı, pozitif hacimli, tutarlı yönelimli olmasını şart koşar; yüzeye yakın/bozuk durumları `UNKNOWN` sayar. Referans duruşta ters/ileri yönde, her bağlı kabuk için birden çok örnek noktada kapalı katı içi-dışı testini **işaretli katı açı toplamı** (winding number) yöntemiyle hesaplar. `audit_revq.py` kaynağın SHA-256 değerini ve önceki kanıt raporunun özgün SHA-256 değerini doğrular.

Geçerli Rev P analizinde 210 çiftin **200** tanesinin tüm-açı AABB'leri zaten ayrık; bunlarda katı iç içeliği olanaksızdır. Kalan **10** mesafe-denetimli çiftin orijinal kaynak mesh'leri gerçek Rev C GLB'den tekrar okundu. Aynı model ekseniyle dönüştürülen referans açılarında **10/10 `NO_NESTING_AT_REFERENCE_POSE`** elde edildi. Sürekli-açı yüzey ayrılığı *doğru ve geçerli* ise, iki geçerli kapalı katının çarpışma/containment durumu o aralık içinde yüzey temasından geçmeden değişemez. Dolayısıyla **koşullu model düzeyinde** katı çakışmama bulgusu elde edildi.

**Bu sonuç için önemli varsayımlar:** Parçalar geometrik olarak basit, kendi yüzeyleriyle kesişmeyen gövdeler, özgün mesh'ler gerçeği temsil ediyor; mafsal/pivot konumları doğrudur; önceki interval-yüzey hesabı güvenilirdir; IEEE kayan nokta toleransları denetlenmiştir. Gerçek endüstriyel kesinlikte aralık sayıları ve 3B baskı tolerans sertifikası burada yapılmadı. Gerçek motor gövdeleri, kablo, dişli/yatak, fren, kelepçe kuvveti, montaj toleransları, gerçek yorgunluk ve termal testler kapsam dışıdır.

## Kanıt ve yeniden üretim

- Sabit Rev C GLB SHA256: `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d`.
- Sabit Rev P rapor SHA256: `2761c8def3f70da726d34de382ce7d40d1ba8e94727b0275124be91588d9787d`.
- Yeni çıktı: `REV_Q_RESULT.json`, 10 parça çiftinin iki yönlü bağlı-kabuk sonuçlarını içerir.
- Gereken kütüphaneler: numpy, trimesh, numba, scipy (önceki kod bağımlılıkları).

```bash
python audit_revq.py source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb REV_P_REPORT.json REV_Q_RESULT.json
python -m unittest test_revQ test_revP test_revO test_revN test_revM test_revL test_cad test_layout -q
python verify_revq_package.py
```

**Doğrulama:** 13 yeni + 139 regresyon testi = **152/152 PASS**. Yeni sahte/negatif testler: iç içe kapalı kutuda önceki yüzey metodunun yanlış olumlu durumu, katı içerme reddi, bozuk/ters yüzey, eksik/kötü kaynak ve sahte Rev P raporu.

**Güvenlik kapısı**: Fiziksel hareket, motor besleme ve üretim onayı **NO_GO** kalır. Düşmeyi önleyen mekanik fren ve iki kanallı E-stop kurulmayan fiziksel robot enerjilendirilemez. Yazılım kontrolü bu fiziksel gereksinimleri karşılamaz.