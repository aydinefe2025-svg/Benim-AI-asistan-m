# CANO R1-V2 — Rev O komşu bağlantı CAD/CGAL audit — 3 Aralık 2026

**Fiziksel robot üretim / enerjilendirme: NO-GO.**

## Gerçek teknik fark

Rev N'nin altı *komşu olmayan* grup çiftinde açı aralığı kapsamlı hesaplamasına ek olarak, eksik kalan dört **komşu grup** çiftinin orijinal Rev C katı mesh parçaları incelendi:

1. `base–yaw`
2. `yaw–upper` (temel aday: `pin_shoulder–upper`)
3. `upper–forearm` (temel aday: `pin_elbow–forearm`)
4. `forearm–wrist` (bir pim ve uç pozlarda ek gövde/kelepçe adayları)

Girdi, kaynak SHA-256 değeri `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d` olan 45-parçalı GLB'dir. Denenen 35 aday fiziksel parça, Rev N'nin **henüz fiziksel olarak doğrulanmamış parça→mafsal hiyerarşisini** kullanır. Altı örnek ped ve dört geometrik vekil dahil edilmez.

### 1° aralıklı geniş faz

Dört komşu grupta eksene özel tek değişkenli tarama (ortak üst mafsal rotasyonlarının göreli konumu değiştirmediği geçici model) yapıldı:

| Komşu grup | Göreli açı (derece) | Sayısal örnek sayısı | Tekil AABB şüpheli parça çifti |
| --- | --- | ---: | ---: |
| base–yaw | -120..120 | 241 | 1 |
| yaw–upper | -25..32 | 58 | 1 |
| upper–forearm | -145..0 | 146 | 1 |
| forearm–wrist | -90..90 | 181 | 5 |
| **Toplam** | | **626** | **8** |

İlk üç aday beklenen mafsal gövdesi/pimlerinin sınırlayıcı-kutu örtüşmesi. Ön kol–bilek için başlangıçtaki tek pim–bilek adayına ek olarak bilek ±90° uçlarında `forearm–wrist_bottom_clamp`, `forearm–wrist_top_clamp`, `forearm_bottom_clamp–wrist`, `forearm_top_clamp–wrist` adayları saptandı.

### OpenSCAD/CGAL kesin hacimsel kesişim — yalnız örneklenmiş açılarda

5° temel ızgara (ayrıca 0° ve uçlar) üzerinde AABB şüpheli olan **141 parça–açı durumu** gerçek OpenSCAD/CGAL `intersection()` işlemiyle denetlendi. **141/141 boş kesişim katısı**, pozitif kontrol (aynı katının kendisiyle kesişiminin pozitif hacim vermesi) geçti. Bu, yalnızca **denenen duruşlarda hacimsel çakışma bulunamadığını** kanıtlar; ara açılardaki temasları, yüzey toleransını veya montajın çalışırlığını ispatlamaz.

OpenSCAD, boş kesişim için kimi sürümlerde `returncode=1` verir; kod özel **`Current top level object is empty`** tanısını arar. Başka bir hata/ambiguous çıktı **başarı sayılmaz**.

1° bütün CGAL adaylarıyla daha derin deneme **çalışma süresi sınırına takıldı ve tamamlanmadı**; bu sonuç 1° CGAL geçişi olarak sunulmaz. 626 adet 1° AABB taraması ise tamamlandı.

### Test ve emniyet kararı

- Yeni **15/15** birim testi.
- Rev N/M/L + CAD regresyonlarıyla birlikte **119/119** yerel Python testi.
- Kaynak tahrifi / envanter bozukluğu / nonfinite açı / CGAL pozitif kontrol / AABB adayları / CGAL hata kararları için fail-closed kurallar.
- FİZİKSEL KARAR: **NO-GO**. `whole_angle_continuum_proven_free_of_collision=false`, `joint_bore_tolerance_or_load_fitness_certified=false`, `motor_or_cable_fits_proven=false`.

## Yeniden üretim

Ubuntu/Linux üzerinde `numpy`, `scipy`, `trimesh`, `cadquery` ve OpenSCAD CGAL kurulu olmalı.

```bash
python verify_package.py
python -m unittest test_revO test_revN test_revM test_revL test_cad test_layout -q
python revO_adjacent_gate.py source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --step 5 --workers 4 --out REV_O_ADJACENT_GATE_REPLAY.json
```

## Açık işler (gizlenmemiştir)

Gerçek ölçülmüş mafsal ekseni ve parça hiyerarşisi, pin–bore tolerans yığını ve yüzey temasını değerlendiren gerçek ölçümler; tasarlanmış yaw aktarması ve tüm motorların gerçek STEP/montaj arayüzleri; kablolar ve tüm açılar için sürekli geometrik çarpışma analizi; doğrulanmış fren, iki kanallı donanımsal E-stop, karşıdenge, sürekli tork/ısıl, FEA ve yorulma deneyleri yok. Rev N'nin altı komşu olmayan çifti için ayrı model kontrolü, bu dört komşu çiftteki **örneklenmiş** denetimle karıştırılmamalıdır.

**Gerçek fiziksel üretim veya motor enerjilendirme izni verilmemiştir.**