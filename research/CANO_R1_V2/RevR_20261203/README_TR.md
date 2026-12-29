# CANO R1-V2 — Rev R: gerçek CAD tabanlı yaw yan-motor yerleşimi

**3 Aralık 2026 · kaynaklı, çalıştırılabilir CAD ön tasarım · FİZİKSEL NO-GO**

## Gerçek yeni fark

Rev L'de motoru yaw eksenine ortalayan referans gövdesi taban ve yaw gövdesiyle çakışma adayıydı. Rev R bu soruna yeni bir **tabana sabit, dışarıdan tahrikli yaw servo zarfı konumu** öneriyor: **merkez (x,y,z)=(0,−58,26) mm**, yalnız varsayımsal **20×26×34 mm** eksenlere oturtulmuş motor dış hacmi. Bu motor gövdesi üreticinin gerçek STEP/horn/şaft modeli değildir. Kaynak CAD Rev C SHA-256: `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d`.

Özgün 45 geometri nesnesi ve Rev M–Q'nun geçici eklem eksen/part-link atamaları kullanıldı. Rev M'nin sınırlı hareket açıları: yaw ±120°, omuz −25..+32°, dirsek −145..0°, bilek ±90°. Motor gövdesi tabana sabit kabul edilerek, Rev N'nin tüm-açı interval AABB modeliyle yaw, ön kol ve bileğin motor hacminden ayrımı kontrol edildi. Üst kol için daha keskin Rev M trigonometrik bütün-açı z alt sınırı kullanıldı. Taban orijinal statik kaynak AABB'siyle ayrıca karşılaştırıldı.

| Denetlenen CAD grubu | Tüm açılar için muhafazakâr model boşluğu alt sınırı |
|---|---:|
| Taban | 13,000 mm |
| Yaw | 16,500 mm |
| Üst kol | 15,000 mm |
| Ön kol | 19,107 mm |
| Bilek/tutucu | 10,040 mm |

Motor zemin mesafesi, bu koordinat hipotezinde **9 mm**. Tablodaki değerler fiziksel ölçülmüş mesafe değil, yalnız doğrulanmış kaynak mesh + **varsayımsal motor dikdörtgen zarfı** için tutucu sayısal model sonuçlarıdır. 10 mm **ön-tasarım şartı** tüm 5 grup için sağlanmıştır. Yazılımın geri döndürdüğü minimum aralık-kutu eksen ayrımı, gerçek mutlak yakınlığın kesin değerini vermez; ancak bütün açı alt alanları geçtiğinde modelde en az 10 mm AABB ayrım eşiğini sağlar.

**Çözülmeyen gerçek mekanik mesele:** Motor merkezinden yaw pivotuna uzay mesafesi ≈ **61,033 mm**. Motoru tabana sabitleyen plaka, gerçek çıkış mili/şaft duruşu, kayış/dişli ve karşı yataklar, dönme yönü, gerçek montaj vidaları, kablo rotası, yük aktarım ve fren **tasarlanıp fiziksel olarak doğrulanmadı**. Buradaki STEP/STL yalnız motor **referans dış hacmi**, üretime hazır motor taşıyıcısı ya da basılabilir güvenlik parçası değildir. Kütle hedefi de hâlâ aşılmıştır. Gerçek motor ve karşıdenge seçimi/enerjilendirme **NO-GO**.

## Yeni gerçek dosyalar

- `revR_yaw_sidecar.py` — kaynağın SHA-256'sını ve tüm-açı model ayrımlarını kontrol eder, başarısız durumda **MODEL_SIDE_CAR_UNKNOWN** döndürür; **asla fiziksel GO vermez**.
- `test_revR.py` — 25 yeni pozitif/negatif test.
- `output/yaw_sidecar/YAW_SIDECAR_MOTOR_BOX_REFERENCE_ONLY.step/.stl` — 20×26×34 mm motor dış zarfı.
- `output/yaw_sidecar/REV_R_46_NODE_NEUTRAL_SCENE_REFERENCE_ONLY.glb` — Rev C'nin 45 parçası + yeni 1 referans motor hacmi.
- `output/yaw_sidecar/REV_R_YAW_SIDECAR_SCREEN.json` — kaynak kimliği, açı alanı, parça bazlı kanıt ve fiziksel NO-GO.

## Tekrar üretim ve kanıt

Python 3.11+, numpy, scipy, trimesh, cadquery, numba ve önceki Rev Q bağımlılıkları. Orijinal GLB `source/` içindedir. Bağımsız örnek komutlar:

```bash
python revR_yaw_sidecar.py source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --out output/yaw_sidecar
python -m unittest test_revR -q
python -m unittest test_revR test_revL test_cad test_layout -q
python -m unittest test_revQ test_revN test_revM -q
python -m unittest test_revO -q
python -m unittest test_revP -q   # uzun gerçek-kaynak triangle full-sweep testi çok maliyetli
python verify_revR.py
```

**Bu turda koşulan taze testler:** 25/25 yeni test; Rev R + Rev L/CAD/layout = **73/73**, Rev Q/N/M **69/69**, Rev O **15/15**, Rev P'nin pahalı `test_genuine_source_small_clamp_full_domain` haricindeki **19/19** testi. Toplam benzersiz **176/177** test başarıyla yeniden çalıştı. Tüm **177/177** denemesi kaynak tam-süpürme testinin süre sınırına takıldı, **tam geçti denmiyor**. Eksik test önceki Rev Q oturumunda geçmiş olarak kayıtlı, bu tur yeniden koşulmadı.

Üretici CAD: [ROBOTIS XL330](https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/) ve [XC330](https://emanual.robotis.com/docs/en/dxl/x/xc330-t288/) resmî web sitelerinde STEP bağlantısı var. OEM STEP bu arşive **indirilemedi**. Alternatif zarfın cihazla tam yönelim/montaj uyumunu kanıtlayan verimiz yok.

**Tüm CAD sonuçları koşulludur ve donanımda üretim / güç verme izni sağlamaz.** Çift kanallı fiziksel E-stop, bağımsız düşme önleyici, fren, yatak/mil, gerçek motor sıcaklık ve sürekli tork testi, fiziksel montaj ve yorulma deneyleri yoktur. Başarısızlık/eksik veri her zaman **NO-GO**.