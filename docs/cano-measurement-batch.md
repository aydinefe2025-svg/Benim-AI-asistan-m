# CANO: modelsiz ölçüm iş listesi

Komut: `python -m scripts.cano_measurement_batch ./veri-is-dizini plan.json`. CANO bu dizinin içindeki dosyaları okur ve yalnız bu dizine ayrı `.cano-measurement-batch.sqlite3` çalışma günlüğünü yazar.

Örnek `plan.json`:

```json
{
  "schema": "cano.measurement_batch.v1",
  "jobs": [
    {"id": "ref-ozet", "op": "summary", "input": "referans-degerler.csv"},
    {"id": "karsilastir", "op": "compare", "left": "referans.csv", "right": "tekrar.csv", "tolerance": "0.01", "after": ["ref-ozet"]},
    {"id": "baska-olcum", "op": "summary", "input": "bagimsiz.csv"}
  ]
}
```

Bağımlılıklar listedeki daha önceki işlere işaret eder. Ölçümde fark, eksik veya geçersiz girdi varsa yalnız ona bağlı işler bloke olur. Başka işler devam eder. `--max-jobs 1` bir adım çalıştırıp durmak için kullanılabilir. Aynı iş listesiyle tekrar çalıştırıldığında girdi özeti ve bağımlılık kanıtı değişmeyen kayıtlar kullanılır; girdi değişirse ilgili adım ve bağlı adımlar yeniden hesaplanır. Önbellek yerel çalışma kaydıdır, güvenlik imzası değildir.

- Çıkış 0: bütün işler geçti.
- Çıkış 2: iş listesi, dizin veya günlük geçersiz.
- Çıkış 3: geçerli koşuda fark, geçersiz girdi veya bloke iş var.
- Çıkış 4: iş bütçesi doldu, devam edilebilir.

Girdiler sadece çalışma dizininden okunur. Ağ, model, genel amaçlı komut çalıştırma ve canlı sistem erişimi yoktur. Çıktıda kayıt kimlikleri ve ölçüm özetleri olabileceğinden çalışmayı ve günlük dosyasını özel dizinde tutun. Aynı dizinde önceki girdi sürümlerine ait çalışma kayıtları kalabilir. Gereksinim, Python standart kütüphanesidir.

Her yeni karşılaştırma sonucu, önbelleğe yazılmadan önce bağımsız tam sayı hesabıyla doğrulanır.

Kaldığı yerden devam anahtarı dosya baytları ve iş tanımının yanı sıra, kullanılan hesap kodunun ve Python/ondalık hesaplama sürümünün özetini içerir. Bir hesap motoru değişirse yalnız o motoru kullanan işler ve bağımlıları yeniden hesaplanır; diğer motorla bitmiş işler korunur. Windows ile Linux arasındaki satır sonu biçimi bu özeti tek başına değiştirmez.
