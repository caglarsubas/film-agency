"""Dosya listesini çevrimdışı kontrol eder. Medya açılmaz ve indirilmez."""
import json
from collections import Counter
from pathlib import Path

def main():
    root = Path(__file__).resolve().parents[1]
    inv = json.loads((root / 'ozel/envanter.json').read_text(encoding='utf-8'))
    records = inv['files']
    ids = set()
    counts, sizes = Counter(), Counter()
    for row in records:
        key = (row['id'], row['version'])
        if key in ids or not key[0] or not isinstance(row['bytes'], int) or row['bytes'] < 0:
            raise ValueError('Geçersiz ya da yinelenen envanter kaydı')
        ids.add(key)
        suffix = Path(row['name']).suffix.lower() or '(uzantısız)'
        counts[suffix] += 1
        sizes[suffix] += row['bytes']
    if len(ids) != inv['count'] or sum(sizes.values()) != inv['bytes']:
        raise ValueError('Envanter toplamları uyuşmuyor.')
    print(inv['date'], '·', inv['count'], 'kayıt ·', round(inv['bytes'] / 10**9, 3), 'GB')
    for suffix in sorted(counts, key=sizes.get, reverse=True):
        print(f'{suffix:14}  {counts[suffix]:5d} kayıt  {sizes[suffix]/10**6:11.2f} MB')
    print('Yalnızca liste doğrulandı. Medya dosyalarının yerel varlığı ve içerikleri doğrulanmadı.')

if __name__ == '__main__':
    main()
