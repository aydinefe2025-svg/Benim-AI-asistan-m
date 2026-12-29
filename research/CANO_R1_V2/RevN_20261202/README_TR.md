# CANO R1-V2 Rev N — Kaynak CAD üzerinden tüm açılar için *model sınırlı* bağlantı ayrımı

**Tarih:** 2 Aralık 2026  
**Fiziksel üretim, motoru enerjilendirme ve hareket izni:** **NO-GO**

## Bu revizyonda gerçek ilerleme

Rev M'deki kaynak GLB ve geçici dört mafsallı kinematik model doğrulandı. Rev N tekil robot duruşlarının örneklenmesi yerine, açıların **tamamını** kapsayacak şekilde interval aritmetiğiyle ayrıma dair muhafazakâr hesap yürütür. Parça grupları Rev H sınıflandırmasından alınmıştır; **fiziksel bağlantı hiyerarşisi/eksenleri ölçülmüş değildir**.

- Kaynak GLB 45/45 geometri (orijinal SHA-256 `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d`). 10 temsili/ölçülmemiş nesne dışlandı; 35 CAD nesnesi base=1, yaw=2, upper=8, forearm=8, wrist=16 şeklinde geçici gruplandırıldı.
- **Kontrol edilen yalnız 6 *komşu olmayan* grup çifti**: base–upper, base–forearm, base–wrist, yaw–forearm, yaw–wrist, upper–wrist. Komşu link/joint boşluğu, kesit içi cıvata sıkılığı, kablo, motor ve kayış bu hesabın dışındadır.
- Geniş Rev M model açı sınırları: yaw ±120°, omuz -25°..+32°, dirsek -145°..0°, bilek ±90°.
- Bu geniş model alanında **10 mm'lik nominal ayrım ekranı için 6/6 çiftte muhafazakâr ayrım alt sınırı** hesaplanabildi. Listedeki en düşük ayrım sertifikası upper–wrist için 10,001 mm'dir; bu **gerçek yapılmış ölçüm değil**, interval hesap için kök başına kanıtlanabilen alt sınırdır. Boyut toleransı ve gerçek kinematik bilinmediği için üretim kararı değildir.
- **15 mm ekranı:** 5/6 çiftte hesaplanabilir ayrım, upper–wrist çözümsüz; *çözümsüz = fiziksel çarpışma tespit edildi demek değildir*.
- **Dar model park adayı**: yaw ±120°, omuz ±5°, dirsek -10°..0°, bilek ±10°. 10 mm ekranında 6/6; en düşük hesaplanmış alt sınır 22,000 mm. Park adayı fiziksel homing/stop firmware'i değildir.
- Rev M ile **zemin alt sınırı 12,311 mm** aynı geniş model alanında korundu. Taban referansı z=0.

## Yeni tekniğin amacı ve geçerlilik koşulu

1. Her bağlantı parçasının orijinal mesh düğümü ve dünya koordinatındaki dönüştürülmüş köşeleri SHA-256 denetlenir.
2. Dinamik üst sınır yerine, başlangıç AABB kutusuna ardışık eklem dönüşümleri ve interval sin/cos hesapları uygulanır; sonucu *büyütür*, küçültmez.
3. İki link aynı üst eklemleri birlikte döndürüyorsa ortak rigid dönüşüm ayrılır; iki cisim arası mesafe bu dönüşümden etkilenmez.
4. Gerektiğinde her bir CAD katı ayrı ayrı taranır (ör. upper–wrist **8×16=128 parça çifti**).
5. Upper ve wrist ana gövdeleri için yalnız ortak bağlantıdan sonraki dirsek/bilek açıları kalır. Mesh'in XZ dışbükey kabuğu 50 örnek noktalı interval dönüşümde kullanılır. Her sonlu açıda nokta projeksiyonu doğrusal olduğundan dışbükey kabuk mesh köşelerinin tümünü kapsar; muhafazakâr aralıklar ile son karar verilir.
6. Kanıtlanamayan herhangi bir alt bölge **UNKNOWN** olarak bırakılır; algoritma asla belirsizliği PASS diye gizlemez. Test bütçesi tükenirse aynı fail-closed davranış geçerlidir.
7. `ALL_COLLISIONS_PROVEN_ABSENT=false`, `physical_release=NO_GO` **her koşulda** kalır: 6 çiftin PASS olması tüm robotun güvenlik onayı değildir.

**Sayısal dürüstlük:** Bunlar IEEE double duyarlığında interval büyütmesi ve küçük tolerans paylarıyla yapılan, geometri ve eklem varsayımlarına koşullu mühendislik sonuçlarıdır. Donanım standardı gereği yönlendirilmiş yuvarlamalı formal doğrulama, üretim/metrology tolerans yığını veya gerçek sürücü güvenliği sertifikası değildir.

## Dosyalar

- `revN_collision_gate.py`: tam açı aralığında zemin + 6 komşu-olmayan grup için üç kademeli interval genişliği, parça bazlı kutu ve gerçek mesh dışbükey kabuğu.
- `REV_N_FULL_10MM_GATE.json`: geniş alanda 6/6 için 10 mm model ekranı.
- `REV_N_FULL_15MM_GATE.json`: geniş alanda 5/6, bir çift UNKNOWN.
- `REV_N_PARK_10MM_GATE.json`: dar park adayında 6/6; **yalnız matematiksel aday**.
- `test_revN.py`: bağımsız dönüşüm matrisi, 3B interval muhafazakârlığı, SHA reddi, sınır aşımı, bozuk değerler, fail-closed ve kanıt kapsamı testleri.
- `test_revM.py`, `test_revL.py`, `test_cad.py`, `test_layout.py`: önceki regresyon seti; toplam **104/104** test doğrulanacaktır.
- `source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb`: gerçek Rev C kaynağı.
- `MODEL_SCOPE.json`: kaynak/ölçüm/kapsam sınırları.
- `SHA256_MANIFEST.json` ve `verify_package.py`: bağımsız ZIP içeriği bütünlüğü.

## Yeniden üretim

```bash
pip install numpy scipy trimesh cadquery
python verify_package.py
python -m unittest test_revN test_revM test_revL test_cad test_layout -v
python - <<'PY'
from revN_collision_gate import assess
from pathlib import Path
from revM_ground_gate import PROPOSED_LIMITS_DEG
source='source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
print(assess(source,'my_check.json',limits_deg=PROPOSED_LIMITS_DEG,required_nonadjacent_gap_mm=10.)['physical_release'])
PY
```

## Fiziksel olarak kapatılamayan kapılar

**Bunlar yapılmadan gerçek robot NO-GO:** fiziksel mafsal mil konumu ve parça bağlantı hiyerarşisi, komşu link/pin/kelepçe katı yüzey çarpışma ve boşlukları, tüm tahrik ve kablo alanının gerçek montajı, yaw aktarma problemi, sürekli motor ısıl/tork ölçümü, karşıdenge, bağımsız düşme önleme freni, 2-kanal donanımsal acil durdurma, ölçülmüş M2 basım/şim/pad kalınlığı, gerçek FEA yakınsaması, yorulma ve fiilî robot deneyi. Gerçek motor STEP dosyası indirilmedi ve gerçek motor montaj CAD'i oluşturulmadı.

*Bu çalışma motor, şaft veya fren üretim izni değil; doğrulanabilir bir dijital mühendislik ilerlemesidir.*