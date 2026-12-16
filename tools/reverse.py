"""Show possible sources for individual uncombined English affixes. Read only."""
import sys,re,sqlite3,argparse
from pathlib import Path
from decimal import Decimal
NUM=r'\d+(?:\.\d+)?'
token=re.compile(r'\(('+NUM+r')\s*[–—-]\s*('+NUM+r')\)|('+NUM+r')')
def parse(line):
    ranges=[]
    def take(m):
        a,b,n=m.groups()
        ranges.append((Decimal(a or n),Decimal(b or n)))
        return '#'
    return ' '.join(token.sub(take,line.lower()).split()),ranges

_AN=re.compile(r'\b[Aa]n? additional\b')
def counted(text):
    """The game writes a count of one in words: "an additional Arrow". The records count: "1 additional Arrows"."""
    return _AN.sub('1 additional',text)

def same_shape(a,b,values):
    """Equal wording, or singular against plural when the line shows a count of exactly one."""
    if a==b:return True
    if not any(v==1 for v in values):return False
    x,y=a.split(' '),b.split(' ')
    return len(x)==len(y) and all(p==q or p==q+'s' or q==p+'s' for p,q in zip(x,y))

def lookup(c,slot,line,level):
    import legacy
    key,values=parse(line)
    for pool,side,group,threshold,name,effect,url in c.execute('SELECT DISTINCT pool,side,family,level,name,effect,source FROM '+legacy.table()+' WHERE slot=? ORDER BY pool,level',(slot,)):
        shape,bounds=parse(effect)
        if shape!=key or len(values)!=len(bounds): continue
        if not all(min(lo,hi)<=v<=max(lo,hi) and v==w for (lo,hi),(v,w) in zip(bounds,values)): continue
        status='special source, check legality'
        if pool=='normal':
            status='ordinary level unknown' if level is None else ('ordinary threshold met' if level>=threshold else 'below ordinary threshold')
        yield (status,pool,side,group,threshold,name,effect,url)
if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8')
    db=Path(__file__).resolve().parent.parent/'ice-shot.sqlite'
    c=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('slot',choices=[r[0] for r in c.execute('select distinct slot from game_data')])
    p.add_argument('lines',nargs='*')
    p.add_argument('--file',type=Path)
    p.add_argument('--ilvl',type=int,choices=range(1,101),metavar='1..100')
    args=p.parse_args()
    lines=args.lines+(args.file.read_text(encoding='utf-8-sig').splitlines() if args.file else [])
    if not lines:p.error('Supply a line or --file')
    print('Research only. Includes possible special sources. Check implicit, hybrid, combined, quality and socket effects manually.')
    for line in lines:
        if not line.strip():continue
        print('\n'+line)
        rows=list(lookup(c,args.slot,line,args.ilvl))
        for row in rows:print(' | '.join(map(str,row)))
        if not rows:print('Unresolved. No literal single-record match.')
