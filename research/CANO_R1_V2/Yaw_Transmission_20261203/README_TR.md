# CANO R1-V2 — Yaw güç aktarımı için ilk **sınanabilir** CAD konsepti (3 Aralık 2026)

**Sınır:** Gerçek robot üretilmedi, bağlanmadı, enerjilendirilmedi. Bu bir fizibilite/kısıt doğrulama CAD dosyasıdır; GT2 kasnakların diş geometrisi bile bu sürümde yoktur. STL/STEP referans şekilleri **doğrudan baskıya ve üretime hazır değildir**. 

## Asıl mühendislik ilerlemesi

- Orijinal 45-parçalı Rev C GLB SHA-256 `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d` ile doğrulanarak *gerçek kaynak geometrisinden* yaw gövdesinin Z=48..54 mm aralığındaki en dış radyal kesiti örneklendi: yaklaşık **9,000 mm**. Kasnak referans halka iç yarıçapı **10,2 mm**, nominal boşluk örneklenen kesitlere göre **1,20 mm**; ancak **gövdeye tork aktaran pozitif mekanik bağlantı henüz yoktur**.
- **20 diş sürücü / 60 diş yaw (3:1), 2 mm hatve** için gerçek dıştan teğet uzunluğu formülüne göre **104 diş / 208 mm** referans kayış, merkezler arası **62,702785 mm**. CAD dosyaları iki *dişsiz blank kasnak*, kapalı *kayış koridoru* ve **48 mesh nesneli** robot montaj referansı içerir.
- 100T/200mm ilk CAD adayı **±2 mm motor konum belirsizliğinde** ve üreticinin 20×34×26 mm kutusunun altı eksen yöneliminde 10 mm taban boşluğu koşulunu geçmedi: taban boşluğu en düşük **7,612 mm**. 104T/208mm + motor Z=28mm adayında bu statik taban boşluğu **11,703 mm**. **Ancak altı yönelimin tamamında bilek–motor boşluğu hâlâ UNKNOWN**. Dolayısıyla 104T gerçek motoru çakışmasız yapmış sayılmaz.
- Kayış dış yüzey boşluğu, sabit tabana Z yönünde en az **12 mm**. Bu yalnız tabanın Z üst sınırı kullanılırsa geçerli; kayışın hareketli kollara, kablolara ve tüm açılara yönelik hacimsel taraması yok.
- Servo gövdesi, motor kasnağı/şaft arasında modeldeki düşey mesafe **3 mm**. **OEM gerçek çıkış mili ve horn bilinmediği için köprü/kaplin çizilemez ve tork akışı kesiktir**.
- **3:1 oranıyla yaw ±120° için motor ±360°**, bu yüzden klasik tek-tur Position Control moduyla yetinilemez. ROBOTIS dokümanı XL330'nin *Extended Position* modunu desteklediğini, **o modda konum min/max limitlerinin uygulanmadığını** ve güç kesiminde multi-turn konum bilgisinin tek-turluk değere dönüştürüldüğünü bildiriyor. Bağımsız mutlak yaw referansı, fiziksel mekanik stop, donanımsal limit devresi ve güvenli homing zorunludur. [Resmî ROBOTIS XL330 e-Manual](https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/).
- **İllüstratif yük örneği**, gerçek tasarım yükü değil: 0,1 Nm yaw çıkış torkunda 60T kasnak için kayış gerilim farkı ~5,236 N ve *varsayımsal* %85 aktarma verimiyle motor torku ~0,0392 Nm hesaplanır. Sürtünme, darbeler, yay kuvvetleri, gerçek sürekli motor ısıl sınırı ve yük teması hesaplanmadı. Servo seçimi için kullanılmaz.

## CAD çıktılarının açıklaması

`output/DRIVEN_YAW_RING_BLANK_NO_TEETH_NO_MOUNT.step/.stl` : Z=48..54mm nominal halka (diş ve yük taşıyan bağlantı yok). `output/MOTOR_PULLEY_BLANK_NO_SHAFT_PROFILE.step/.stl`: motor mil adaptörü bulunmayan katı referans kasnak. `output/BELT_SWEEP_ENVELOPE_NO_TEETH.step/.stl`: 104T kayışın yaklaşık pitch-line merkezli 3B koridoru (gerçek GT2 dişleri, esneklik ve gerilim yok). `output/CANO_YAW_GT2_REFERENCE_48_NODE_ASSEMBLY.glb`: gerçek 45 kaynak CAD nesnesi + 3 kavramsal mekanik nesne. `output/ORIENTATION_CROSSCHECK.json`: Rev S 6 yönelimli kutu taraması, ±2mm belirsizlik. `output/ENGINEERING_RELEASE_GATE.json`: fiziksel sertifikasyonların **NO-GO** olduğuna ilişkin gerekçeli karar.

## Ön üretimde çözülmesi zorunlu noktalar

1. OEM XL330/XC330 gerçek STEP, mil ekseni, output horn spline ve monte edilebilir M2 bağlantı noktaları; uygun motor kesin seçilmeden motor kasnağı delikleri/şaft fit'i çizilmez.
2. 60T yaw kasnağının gerçek yaw gövdesine **pozitif kilitli** aktarma parçası; gerilim altında çevre yönü yük ve yaw bağımsız radyal/rulman desteği. Halka için verilen 1,2mm geometrik boşluk bir güç aktarımı değildir.
3. GT2 diş profili, gerçek hazır 104T/208mm kayışın mevcudiyet ve toleransı, diş atlama, esneme, montaj gergisi, yükte ömür, düşük sıcaklık-yüksek sıcaklık deneyleri.
4. Tüm hareket boyunca motor/belt/sürücü/tutucu ve kablo/hose gerçek 3B çarpışma ve 3B baskı toleransı; altı OEM yönelimi için bilek mesafesi halen UNKNOWN.
5. Bilek/omuz/dirsek için bağımsız düşme koruması, çift kanallı donanımsal acil durdurma, eklem limit sensörleri, gerçek güvenli homing, güç ve ısıl testler.

**DİJİTAL MODEL ÖN KONTROLÜ:** tam ZIP bağımsız yeniden üretilebilir. **FİZİKSEL KARAR: NO-GO.**

## Yeniden çalışma

```bash
python -m pip install -r requirements.txt
python yaw_belt_reference.py source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb --output output
python orientation_crosscheck.py
python production_gate.py
python -m unittest -v test_yaw_belt_reference test_orientation_crosscheck test_production_gate
python verify_package.py
```