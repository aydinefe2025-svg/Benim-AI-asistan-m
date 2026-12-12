# CANO R1-V2 — Rev Y / 3 Aralık 2026
## 104T kayış aktarımında iki rulman arasında kasnak: enerjisiz yatak/mil deney fikstürü

**Açık durum:** Fiziksel robot **NO-GO**. Bu bir **tezgâh testi için üretilmiş parametreli CAD ve serbest-cisim hesabıdır**; motor gücü verilmiş robot, imalat onayı, sertifikalı frenli aktarma veya uygunluk belgesi **değildir**.

### Neden yeni bir düzen?

Rev X, XL330/XC330 20T kasnak tarafında kayış yanal kuvvetinin motor mili için doğrulanmadığını buldu. Rev V'nin tek rulman yuvası olan enerjisiz mastarı bir **yük taşıyan mil mesnet tasarımı** değildi. Rev Y, ilk kez hem referans küçük kasnak hem büyük kasnak için, **her test milinin iki adet 625 dış zarfıyla yukarıdan ve aşağıdan desteklendiği** bir tezgâh konsepti çizdi. Her kasnak **rulmanların ortasında**. Gerçek motor ile ayrı 5mm mil arasındaki güç kaplini ve gerçek yaw tork bağlantısı **yok**.

### Tamamen varsayımsal mekanik boyutlar

| Parametre | Rev Y aday değer |
|---|---:|
| Kayış | 208-2GT, 104T, 2mm pitch (sadece referans) |
| Küçük/büyük kasnak | 20T/60T; **dişsiz dış çap referansı** |
| Eksenler arası mesafe | 62,702785272 mm |
| Referans test milleri | Ø5 mm (motor gerçek spline değil) |
| Rulman dış zarfı | 625-2RS1, 5×16×5 mm |
| Toplam referans rulman sayısı | **4** (iki mil × iki rulman) |
| Alt/üst rulman merkez yüksekliği | Z 11,5 mm / 38,5 mm |
| Yük/hatve orta düzlemi | Z 25 mm |
| Mesnet merkezleri arası | **27 mm** |
| CAD'deki nominal delik | Ø16,2 mm (her yanda 0,1mm radyal boşluk — **ölçülmedi**) |
| Referans şasi destekleri | 4 adet Ø8 mm, iç Ø3,4 mm boşluklu kolon; M3 sıkma doğrulanmadı |

### Gerçek yeni kazanım: yükün iki rulmana dağılımı

Rev X'in, XC330 **yalnız tahminî üretici torku 0,184 Nm** ve **varsayımsal** 10 N gevşek kol gerilimi için hesabında 20T kasnağa etki eden yanal kuvvet **F = 48,242 N** çıkmıştı. Kasnak iki basit mesnet arasında **tam ortada** ve mesnetler 27mm ayrık kabul edildiğinde:

- Her rulmanda nominal model reaksiyonu **F/2 = 24,121 N**.
- Referans karşılaştırması için aynı kasnak son rulmanın **10mm dışında** varsayıldığında en çok yüklenen rulman **F(1+10/27) = 66,110 N** olur, diğer rulmanda ters yönde reaksiyon oluşur.
- Bu iki **ideal düzenin** en büyük rulman reaksiyonunda **%63,51 azalma**. Gerçek kurulu robotta ölçülmüş iyileşme değildir.
- Aynı modelde en yüksek mil eğilme momenti merkezde **0,3256 N·m**; 10mm konsol referansında **0,4824 N·m**.
- Şaftın Ø5 mm / E=200 GPa kabulüyle hesaplanan gerilme ve sapma **yalnız malzeme varsayımına dayalı karşılaştırmadır**. Gerçek mil malzemesi, şaft bağlantısı, yatak bileziği, sıcaklık, kayış şoku ve yorulma bilinmiyor.

**El kitabı kaynağı:** [SDP/SI Timing Belts Technical Section, §14.4, Figure 32](https://sdp-si.com/D820/PDFS/Technical-Section.pdf) iki rulman arasında kasnak reaksiyonlarının F·d/(c+d), F·c/(c+d) formülünü verir. Gerçek kasnak ağırlığı, öngerilim, montaj sapması hesaba katılmadığında yalnız ön boyutlandırmadır.

**625 kaynak:** [SKF 625-2RS1](https://www.skf.com/ba/products/rolling-bearings/ball-bearings/deep-groove-ball-bearings/productid-625-2RS1): temel dinamik 936 N ve statik 290 N değerleri *bu tam SKU için yayımlanmış katalog büyüklükleridir*. Bunların bir test kuvvetinden büyük olması **kurulu yatak ömrü / baskı yuvası / güvenlik onayı** vermez. SKU değişirse rating değişebilir. FDM toleransları ve rulman ön yükü henüz ölçülmedi.

### Oluşturulan somut CAD

`output/` içinde:
- `BENCH_DUAL625_LOWER_BASE.step|stl`: alt plaka + iki rulman cepli destek boss'u.
- `BENCH_DUAL625_UPPER_BRIDGE.step|stl`: üst köprü + iki yukarıdan açılan rulman cebi.
- `POST_DUMMY_1..4.step|stl`: eksen hizalama iç-delikli kolon görselleri, gerçek M3 cıvata/durup-yük testi yok.
- `DRIVE_SHAFT_DUMMY`, `YAW_SHAFT_DUMMY`: gerçek mil/kuplaj **değil**.
- `DRIVE_LOW/HIGH_625_OUTER_ENVELOPE`, `YAW_LOW/HIGH_625_OUTER_ENVELOPE`: 625 ölçülü içi boş **referans hacimler**. Bunlar gerçek rulmanın hareketli bileşen CAD'i değil.
- `DRIVE_20T_SMOOTH_OD_NO_TEETH`, `YAW_60T_SMOOTH_OD_NO_TEETH`: **DİŞSİZ kasnak dış zarfı**. Gerçek GT2 dişli aktarımı yapmazlar.
- `YAW_FLOATING_DATUM_NOT_COUPLER`: boş halka pilotu; gerçek yaw'ı torkla taşımayan, kasnak ile arasında boşluk bulunan hacim.
- `BENCH_DUAL_625_15_NODE_NOT_FOR_ROBOT.glb`: bütün bu 15 CAD nesnesinin 3B önizlemesi (orijinal gerçek robot üstüne montaj değildir).

### Neyi doğruladık?

- Rev X orijinal ZIP (SHA-256 `bbd28a1105c3714ae3fdf54902e83781573e52a7190491f2704f81a919aa5384`) ve onun içerdiği Rev W/Rev V kanıt zinciri korunuyor; özgün Rev C 45 mesh SHA-256 `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d` zorunlu.
- **16 Rev X yük senaryosu**, mesnet denge eşitliği, pozitif/negatif değer kapısı, dışta kasnak karşılaştırması, bozuk kaynak SHA reddi, 15 BRep katının geçerliliği ve 12 adet tezgâh **kasnak–sabit taşıyıcı** OCC hacim çakışma kontrolü.
- **44/44 yeni Rev Y testi + 33/33 önceki Rev X testi** ayrı çalıştırmada başarılı. Testler gerçek motor veya rulman ömrünü doğrulamıyor.
- Bozulmuş kaynak/eksik veri için fail-closed yaklaşımı ve mekanik/elektrik GO alanlarının her durumda `NO_GO` olması ayrıca sınandı.

### Açık fiziksel kapılar

Gerçek ROBOTIS üretici STEP dosyasının doğrulanmış ham baytları ve motor horn/şaft datum, **yükü taşırken tork iletecek motor–bağımsız mil kuplajı**, 20T/60T gerçek 2GT dişli kasnaklar, **yaw çıkışına pozitif tork kilidi**, rulman bileziği ve aksiyel tutma, FDM delik tolerans/gerilme/creep/yorulma, germe ölçümü ve diş atlaması, bütün-açı robot/kablo/kayış çarpışma, ayrı doğru voltajlı sürücü rayları, fren/karşıdenge, donanımsal çift kanallı E-stop ve fiziksel yük/ısı/yorulma deneyleri **tamamlanmadı**.

**İzin:** Yalnız enerjisiz elle ölçüm fikstürü geometrisi **inceleme adayıdır**. Ne gerçek robot üretimi ne motor enerjilendirmesi ne de yük altındaki güç aktarımı onaylanmıştır.

### Tekrar etme

```bash
python verify_package.py
python -m unittest -q test_revY
python reproduce_revY.py
```

`reproduce_revY.py` yeni geçici klasöre yeniden CAD/JSON üretir ve rapor JSON'unun eski raporla SHA-256 byte eşitliğini kontrol eder. STEP header tarih/saat nondeterministik olabilir, geometrinin pozitif BRep katı ayrı denetlenir. `python verify_package.py` SHA manifesti kontrolü, arşiv açılımından sonra **kaynakların değiştirilmediğini** denetler.