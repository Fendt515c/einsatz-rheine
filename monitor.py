import json, os, re
from datetime import datetime
from pathlib import Path
import requests
from bs4 import BeautifulSoup

URL = 'https://www.kreis-steinfurt.de/kv_steinfurt/Kreisverwaltung/%C3%84mter/Amt%20f%C3%BCr%20Bev%C3%B6lkerungsschutz/Kreisleitstelle/Aktuelle%20Eins%C3%A4tze/'
STATE = Path('seen.json')
PATTERN = re.compile(r'(?P<keyword>.+?)\s*Ort:\s*(?P<city>.*?)\s*Beginn:\s*(?P<start>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s*Zustand:\s*(?P<status>.*?)\s*Einsatznr\.:\s*(?P<id>\d+)', re.I)

def parse(html):
    soup = BeautifulSoup(html, 'html.parser')
    result = {}
    for node in soup.select('li, tr'):
        text = ' '.join(node.get_text(' ', strip=True).replace('\ufeff', '').split())
        match = PATTERN.fullmatch(text)
        if match and len(list(PATTERN.finditer(text))) == 1:
            item = match.groupdict()
            result[item['id']] = item
    return result

def save(seen):
    STATE.write_text(json.dumps(sorted(seen), indent=2) + '\n')

def notification(item, topic):
    keyword = item['keyword']
    k = keyword.casefold()
    rules = [
        (('menschenleben', 'menschenrettung'), '🚨', 5),
        (('eingeklemmt',), '🚗', 5),
        (('brand groß', 'brand gross', 'großbrand'), '🔥', 5),
        (('gefahrgut',), '☣️', 4),
        (('wasserrettung',), '🌊', 4),
        (('brandmeldeanlage', 'bma', 'rauchmelder'), '🔔', 3),
        (('brand', 'feuer'), '🔥', 4),
        (('verkehrsunfall',), '🚗', 4),
        (('ölspur', 'öl straße', 'öl auf'), '🛢️', 2),
        (('türöffnung', 'verschlossene tür'), '🚪', 3),
        (('unwetter', 'sturm'), '⛈️', 3),
        (('hilfeleistung',), '🛠️', 3),
    ]
    symbol, priority = next(((emoji, level) for words, emoji, level in rules
                             if any(word in k for word in words)), ('🚒', 3))
    start = datetime.strptime(item['start'], '%Y-%m-%d %H:%M:%S')
    return {'topic': topic, 'title': '🚒 Neuer Einsatz | Rheine',
            'message': f"{symbol} {keyword}\n📍 {item['city']}\n🕒 {start:%H:%M} Uhr · {start:%d.%m.%Y}\n🔢 Einsatz-Nr. {item['id']}",
            'priority': priority}

def main():
    config = json.loads(Path('config.json').read_text())
    topic = os.environ['NTFY_TOPIC']
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,64}', topic):
        raise ValueError('NTFY_TOPIC must be a long random topic')
    response = requests.get(URL, timeout=30, headers={'User-Agent':'Rheine-Einsatzmonitor/1.0'})
    response.raise_for_status()
    items = parse(response.text)
    if not items:
        raise RuntimeError('No recognizable incidents; empty list or changed page structure. State unchanged.')
    if not STATE.exists():
        save(set(items))
        print('Initial baseline saved; no notifications.')
        return
    seen = set(json.loads(STATE.read_text()))
    for key, item in sorted(items.items(), key=lambda pair: pair[1]['start']):
        if key in seen:
            continue
        if item['city'].casefold() == config['ort'].casefold() and not any(word.casefold() in item['keyword'].casefold() for word in config['ausschluss_stichworte'] if word.strip()):
            response = requests.post('https://ntfy.sh', json=notification(item, topic), timeout=30)
            response.raise_for_status()
        seen.add(key)
        save(seen)
    print(f'Checked {len(items)} incidents.')

if __name__ == '__main__':
    main()
