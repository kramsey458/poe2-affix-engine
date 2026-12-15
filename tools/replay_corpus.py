"""Read a local folder of PoB exports. Print aggregate coverage only, without writing character data."""
import argparse
import base64
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zlib

from starts import connect
from whole_item import reverse_item


def classify(result):
    routes=result['routes']
    if result.get('utility'):
        if any(r['result'].startswith('Every pasted explicit line') and not r['grade'].startswith(('Partial','Stop'))
               for r in routes):
            return 'utility'
        return 'unresolved'
    if not result.get('reconstruction',{}).get('complete'):
        return 'alternative' if any(r.get('substitution') and not r.get('gaps') for r in routes) else 'unresolved'
    usable=[r for r in routes if r.get('source_mods') and not r.get('substitution') and not r.get('gaps')]
    direct=[r for r in usable if not r.get('anchor') and not r.get('corruption')]
    if any(not r.get('conditions') for r in direct):return 'source_order'
    if direct:return 'conditional_source'
    if any(r.get('corruption') for r in usable):return 'corruption_survival'
    if any(r.get('anchor') for r in usable):return 'special_start'
    return 'unresolved'


def scan(folder):
    paths=sorted(p for p in folder.glob('*.json') if p.stem.isdecimal())
    if not paths:raise ValueError('No numbered PoB JSON exports in the selected directory.')
    seen=set()
    tally=Counter()
    with closing(connect()) as c:
        for path in paths:
            code=json.loads(path.read_text(encoding='utf-8-sig'))['code']
            xml=ET.fromstring(zlib.decompress(base64.urlsafe_b64decode(code+'===')))
            for node in xml.findall('Items/Item'):
                text=(node.text or '').strip()
                if text in seen or not text.startswith(('Rarity: RARE','Rarity: MAGIC')):continue
                seen.add(text)
                try:
                    result=reverse_item(c,text)
                except ValueError:
                    tally['rejected']+=1
                    continue
                json.dumps(result,allow_nan=False)
                tally[classify(result)]+=1
    return dict(files=len(paths),distinct_items=len(seen),categories=dict(tally))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    print(json.dumps(scan(parser.parse_args().folder),indent=2))
