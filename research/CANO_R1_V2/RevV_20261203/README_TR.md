# CANO R1-V2 — Rev V / 3 Aralık 2026
## 104 dişli 2GT aktarımı için tezgâh ölçüm aparatı ve 625 rulmanlı ayar kızağı

**Karar:** Rev U'nun GT2 kasnak hatvesi/dış çap düzeltmesi korunur. Rev V, gerçek satın alınabilir 208-2GT / 104 diş kapalı kayış ve 625 (5×16×5 mm) standart rulman boyutlarını kullanarak **motor gücü olmadan kontrol edilebilecek bir test aparatı** hazırlar. **Gerçek robotun yük taşıyan motor braketi, dişli kayış tahriki, OEM spline adaptörü, yaw sabitlemesi veya güvenlik sistemi hâlâ yoktur; fiziksel robot NO-GO.**

### Neyi gerçekten başardık?

1. Kaynak 45 parçalı Rev C GLB, SHA-256 `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d` ile kontrol edildi. Mevcut Rev U girişindeki eski hatalı STEP geometri arşivde ayrı korundu; yanlış Rev T katı kayış ve boş kasnak parçaları *üretime geçerli sayılmaz*.
2. 20 diş sürücü + 60 diş çıkış + 2 mm pitch + 104 diş kayış için açık kasnak geometrisi bağımsız trigonometrik formülle çözülerek merkez uzaklığı **62,702785272 mm** bulundu. Tam 208,000000 mm hatve uzunluğu yeniden üretildi.
3. **208-2GT**, kataloglarda 104 diş/208 mm olarak standart tanımlanmış kayıştır; 6 mm örnek varyantı `208-2GT-06` olarak listelenir. **Ürün satın alınmadı, gerçek ürünle prova yapılmadı.**
4. İki **gerçek STEP/STL prototip ölçüm düzeni** hazırlandı: düz merkez-gauge plakası ve düzeltme yapılmış yüksekliği hizalı sabit yatak boss'u + motorun ayrı 3 mm sürgülü taşıyıcısı. 625-2RS için **5 mm iç çap, 16 mm dış çap, 5 mm genişlik** ve konsept **16,2 mm çaplı** FDM oturma boşluğu kullanıldı. İki oturma yeri aynı **Z=9..14 mm** bant düzleminde; yanal sürgü ±1,5 mm. Bu boşluğun baskı sonrası uygunluğu ayrıca ölçülmelidir.
5. Üçgenler/katılar kaynak kodda değil, **CadQuery STEP/ STL** ile dışa aktarıldı. Genişletilmiş modülde 2 gerçek CAD rulman yuvası ve işlevsiz 625 dış zarfının OCC Boolean testi ile **0 hacimsel nüfuz** sonucu elde edildi. M3 cıvata delikleri taşıyıcıdaki demo delikleridir; sıkma kuvveti/yorgunluk onaylı değildir.
6. 6-node ilk test-gauge 3B GLB ve 4-node rulman-yuva 3B GLB dosyaları üretildi. Motorun gerçek ROBOTIS CAD'i, kayışın gerçek diş profili, 5 mm test pimlerinin gerçek metal hali ve FDM baskı tolerans ölçümleri bu pakette yoktur.

### Dosyalar

- `output/BENCH_ONLY_208_2GT_CENTER_GAUGE.step|stl`: 112×50×7 mm delikli merkez mesafe kontrol plakası. Statik el ile prova için; robot şasesi değildir.
- `output/BENCH_ONLY_REVU_RING_BORE_PILOT.step|stl`: eski referans halkadaki 20,4 mm nominal iç deliğe oturacak 20,0 mm dış çaplı *prototip* pilot, 5,2 mm merkez test deliği. **Tork aktaran göbek bağlantısı değildir**.
- `output/BENCH_ONLY_5MM_TEST_PIN.step|stl`: yalnız sanal test pim modeli.
- `output/YAW_60T_SMOOTH_OD_ONLY.step|stl` ve `MOTOR_20T_SMOOTH_OD_ONLY.step|stl`: **dişsiz referans** dış çapları (37,689 / 12,224 mm). Bu parçaları gerçek GT2 kasnağı olarak kullanmayın.
- `bearing_output/BENCH_625_YAW_FIXED_SEAT_PLATE.step|stl`: ilk plakaya ek ayrı ve yükseltilmiş 625 rulman yuvası prototipi.
- `bearing_output/BENCH_625_MOTOR_SLIDING_CARRIAGE.step|stl`: 625 rulman yuvası, M3 açıklıklı slotları olan ayrı kayan prototip taşıyıcı.
- `bearing_output/BENCH_625_BEARING_OUTER_ENVELOPE.step|stl`: katalog ölçüsü dış zarfı; gerçek rulman CAD'i değildir.
- `output/BENCH_ONLY_ASSEMBLY_6_MESHES.glb`, `bearing_output/BENCH_625_SLIDER_FIT_ASSEMBLY_4_MESHES.glb`: iki farklı test sahnesi, **tam üretim montajı değildir**.
- `input/`: özgün SHA onaylı Rev C GLB ve Rev U kaynakları/kök hata STEP'leri.
- `test_revV.py`, `test_bearing.py`, `REV_U_REGRESSION.log`, `FULL_TESTS.log`, `PHYSICAL_NO_GO.json`: doğrulama ve fail-closed kararları.

### Üretici/katalog kaynakları (nominal, tedarik onayı değil)

- 208-2GT/104 diş: MISUMI `https://sg.misumi-ec.com/vona2/detail/110302652060/?HissuCode=GBN2082GT-60`.
- 208-2GT-06 6mm genişlik: PowerDrive katalog `https://www.powerdrive.com/Downloads/ECatalogs/TimingBeltDrive/Timing%20Pulley%20Belts.pdf` (2GT tablosu).
- 625-2RS SKF 5×16×5mm: `https://www.2rs.eu/en-gb/ball-bearings/625-2rs-skf.html`.
- ROBOTIS XL330-M288 resmi belgeler ve STEP linkleri: `https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/`. **OEM motor STEP ikilisi bu çalışma ortamında elde edilmedi ve motor çıkış arayüzü çizilmedi.**

### Çalıştırma ve kabul

```bash
python -m pip install -r requirements.txt
python revV_fit_jig.py
python revV_bearing_carriage.py
python -m unittest -q test_revV test_bearing
PYTHONPATH=./input python -m unittest -q input/test_revU.py
python verify_package.py
```

ZIP dosyasını **temiz bir klasöre çıkarıp** kodu çalıştırmak, `SOURCE_SHA` ve her dosyanın SHA-256 değerini geri okumak ve 2× STEP katı okuyabilmek zorunlu. STEP header zaman damgası platforma bağlı farklı olabilir; tekrar üretiminde STEP byte hash değil, *CAD positive volume/geometry dimensions* kontrol edilir. Model rapor JSON'u deterministik olmalıdır.

**Robot üretim/enerjilendirme kapısı: NO-GO.** OEM gerçek STEP/çıkış dişi, motor gövde ve horn bağlantı delikleri, tork taşıyan yaw kasnağı, gerçek yatak hesabı, kayış kuvvet/gövde titreşimi, gerçek 3B bütün-açı clearance, fiziksel baskı toleransları, karşıdenge/frenden bağımsız düşme koruması, donanımsal iki kanallı E-stop, motor devamlı tork/ısı ve fiziksel yük deneyleri doğrulanmadı. Test aparatı üzerinde dahi gerçek kayış uygunluk ve gerginlik ölçümü yapılmadı. Tek güvenli kabul: enerjisiz, tezgâh üzerinde prototip fit kontrolüne aday.