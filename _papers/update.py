"""Build the biography's publication list. Run with Python 3.10+."""
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote, urlencode
from html import escape
import json, re, sys, os, unicodedata

ROOT = Path(__file__).resolve().parent
ORCID = '0000-0001-7165-398X'


def read(name):
    return json.loads((ROOT / name).read_text(encoding='utf-8'))


def save(name, rows):
    (ROOT / name).write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value or '').casefold() if c.isalnum())


def venue_key(value):
    return norm(re.sub(r'\b(20\d\d|\d+(?:st|nd|rd|th)|proceedings of|the|annual)\b', '', value.lower()))


venues = {venue_key(label): k for k, aliases in read('venues.json').items() for label in aliases + [k]}
holds = {d.lower() for d in read('hold.json')}
manual = read('confirmed.json')
automatic = read('automatic.json')
extra = read('selected.json')
pending = {norm(p['title']): p for p in read('review.json')}


def match(x, y):
    return bool(x.get('doi') and x['doi'].casefold() == y.get('doi', '').casefold()) or (
        norm(x['title']) in {norm(y['title']), norm(y.get('alias'))} and bool(norm(x['title'])))


def collect(title, venue, year, doi, authors=''):
    if str(doi).lower().startswith('10.48550/arxiv.'):
        doi = ''
    if not norm(title):
        return
    known = venues.get(venue_key(venue))
    item = dict(title=title.strip(), venue=known or venue, year=str(year or ''),
                doi=doi or '', authors=authors)
    for pub in manual + automatic:
        if match(item, pub):
            if not pub.get('doi') and item['doi'].startswith('10.') and pub['venue'] == known:
                pub['doi'] = item['doi']
            return
    if authors and known and item['doi'].lower() not in holds:
        item['source'] = 'OpenAlex'
        automatic.append(item)
    elif known or authors:
        key = norm(title)
        old = pending.get(key, {})
        item['authors'] = item['authors'] or old.get('authors', '')
        item['doi'] = item['doi'] or old.get('doi', '')
        pending[key] = item


def orcid_records(obj):
    for group in obj['group']:
        work = group['work-summary'][0]
        doi = next((x['external-id-value'] for x in group['external-ids']['external-id']
                    if x['external-id-type'] == 'doi' and x.get('external-id-relationship', 'self') == 'self'), '')
        year = ((work.get('publication-date') or {}).get('year') or {}).get('value')
        collect(work['title']['title']['value'], (work.get('journal-title') or {}).get('value') or '', year, doi)


def examine(work):
    if work.get('is_retracted') or work.get('type') in ('preprint', 'paratext', 'erratum'):
        return
    people = work.get('authorships', [])
    def is_ning(person):
        a = person.get('author') or {}
        return (a.get('orcid') or '').rstrip('/').split('/')[-1] == ORCID and norm(
            a.get('display_name')) in ('jiantingning', 'ningjianting')
    marked = any(is_ning(person) and person.get('is_corresponding') is True for person in people)
    names = ', '.join(('Jianting Ning' if is_ning(p) else (p.get('author') or {}).get('display_name') or '?')
                      + ('*' if p.get('is_corresponding') is True else '') for p in people)
    loc = work.get('primary_location') or {}
    raw = loc.get('raw_source_name') or ''
    venue = (loc.get('source') or {}).get('display_name') or raw
    if venue_key(venue) not in venues and venue_key(raw) in venues:
        venue = raw
    collect(work.get('title'), venue, work.get('publication_year'),
            (work.get('doi') or '').removeprefix('https://doi.org/'), names if marked else '')


def get(url):
    request = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'NingHomepage/2.0'})
    with urlopen(request, timeout=40) as response:
        return json.load(response)


def sync_openalex():
    page = 1
    while page <= 100:
        query = {'filter': 'authorships.author.orcid:' + ORCID, 'per_page': 100, 'page': page}
        if os.environ.get('OPENALEX_API_KEY'):
            query['api_key'] = os.environ['OPENALEX_API_KEY']
        data = get('https://api.openalex.org/works?' + urlencode(query))
        for work in data['results']:
            examine(work)
        if len(data['results']) < 100 or page * 100 >= data['meta']['count']:
            return
        page += 1



# CCF catalogue, 7th edition (2026). Classify venues, not individual paper types.
CCF = {}
def venues_in(en, zh, kind, **tiers):
    for tier, names in tiers.items():
        for name in names.split('|'):
            CCF[name] = (en, zh, kind, tier)

security = ('Network and Information Security', '网络与信息安全')
venues_in(*security, 'conference', A='ACM CCS|USENIX Security|NDSS|IEEE S&P', B='ASIACRYPT|ESORICS|PKC', C='CT-RSA')
venues_in(*security, 'journal', A='IEEE TIFS|IEEE TDSC')
venues_in('Artificial Intelligence', '人工智能', 'conference', A='AAAI|ICML', B='IJCAI')
venues_in('Computer Networks', '计算机网络', 'conference', A='IEEE INFOCOM')
venues_in('Computer Networks', '计算机网络', 'journal', A='IEEE TMC', C='IEEE Internet of Things Journal')
venues_in('Computer Architecture, Parallel and Distributed Computing, and Storage', '计算机体系结构、并行与分布计算、存储系统', 'journal', A='IEEE TC|IEEE TCAD')
venues_in('Software Engineering, Systems Software and Programming Languages', '软件工程、系统软件、程序设计语言', 'journal', A='IEEE TSC')
venues_in('Databases, Data Mining and Information Retrieval', '数据库、数据挖掘、内容检索', 'journal', A='IEEE TKDE')
cross = ('Interdisciplinary and Emerging Areas', '交叉、综合、新兴')
venues_in(*cross, 'conference', A='WWW')
venues_in(*cross, 'journal', A='Science China Information Sciences', B='IEEE Transactions on Intelligent Transportation Systems')

def bilingual(en, zh):
    return f'<span lang="en">{escape(en)}</span><span lang="zh">{escape(zh)}</span>'

VENUE_NAMES = {short: (names[0], short) for short, names in read('venues.json').items()}
VENUE_NAMES.update({
    'AAAI': ('AAAI Conference on Artificial Intelligence', 'AAAI'),
    'IEEE INFOCOM': ('IEEE Conference on Computer Communications', 'IEEE INFOCOM'),
    'ESORICS': ('European Symposium on Research in Computer Security', 'ESORICS'),
    'PKC': ('International Conference on Practice and Theory of Public-Key Cryptography', 'PKC'),
    'CT-RSA': ("Cryptographers’ Track at the RSA Conference", 'CT-RSA'),
    'ASIACRYPT': ('International Conference on the Theory and Application of Cryptology and Information Security', 'ASIACRYPT'),
    'Science China Information Sciences': ('Science China Information Sciences', 'SCIS'),
    'IEEE Internet of Things Journal': ('IEEE Internet of Things Journal', 'IEEE IoT-J'),
    'IEEE Transactions on Intelligent Transportation Systems': ('IEEE Transactions on Intelligent Transportation Systems', 'IEEE T-ITS'),
})

def venue_label(value):
    name, sep, status = value.partition(' · ')
    full, short = VENUE_NAMES.get(name, (name, ''))
    label = f'{full} ({short})' if short else full
    return escape(label + sep + status)


def notes(record, group):
    name = record['venue'].split(' ·')[0]
    parts = []
    if name in CCF:
        en, zh, kind, tier = CCF[name]
        cn = '期刊' if kind == 'journal' else '会议'
        parts.append(bilingual(f'CCF {tier} {kind} in {en}', f'CCF {zh}领域 {tier} 类{cn}'))
    if name in ('ACM CCS','USENIX Security','NDSS','IEEE S&P'):
        parts.append(bilingual('One of the four leading security conferences','国际四大安全顶会之一'))
    if name == 'ASIACRYPT':
        parts.append(bilingual('One of the three flagship cryptography conferences','国际三大密码学顶会之一'))
    if name == 'ESORICS' and record['year']=='2016' and record['authors'].startswith('Jianting Ning'):
        parts.append(bilingual('Third consecutive year as first author at ESORICS (2014–2016)', '连续第三年以第一作者在 ESORICS 发表论文（2014–2016）'))
    if record.get('award'):
        parts.append('<span class="award">'+bilingual('ESORICS 2020 Best Paper Award', 'ESORICS 2020 最佳论文奖')+'</span>')
    if 'Jianting Ning*' in record['authors']:
        parts.append(bilingual('Co-corresponding author','共同通讯作者') if record['authors'].count('*')>1 else bilingual('Corresponding author','通讯作者'))
    return '<div class="rank">'+' · '.join(parts)+'</div>'

def paper(record, group):
    if record['title'].startswith('Pine:') and record['venue']=='ESORICS':
        record = dict(record, doi='10.1007/978-3-030-58951-6_1', authors=re.sub(r'Xinyi Huang(?![*])','Xinyi Huang*',record['authors']))
    if 'Jianting Ning*' in record['authors']:
        group = 'primary' 
    title = record['title']
    scholar = 'https://scholar.google.com/scholar?q=' + quote('"' + title + '"')
    doi = record.get('doi', '')
    url = record.get('url', '')
    primary = 'https://doi.org/' + quote(doi) if doi.startswith('10.') else url
    if not primary.startswith('https://'):
        primary = scholar
    label = 'DOI' if primary.startswith('https://doi.org/') else 'PDF' if primary.endswith('.pdf') else 'Publisher'
    links = '' if primary == scholar else f'<a href="{escape(primary)}">{label} ↗︎</a>'
    links += f'<a href="{escape(scholar)}">Scholar ↗︎</a>'
    if record.get('source') == 'OpenAlex':
        links += '<span lang="en">Correspondence via OpenAlex</span><span lang="zh">通讯身份由 OpenAlex 标注</span>'
    authors = re.sub(r'Jianting Ning\*?', r'<b>\g<0></b>', escape(record['authors']))
    year = escape(record['year'] or 'unknown')
    alias = escape(record.get('alias', ''))
    return (f'<div class="paper" data-list="{group}" data-year="{year}" data-alias="{alias}">\n'
            f'<a class="title" href="{escape(primary)}">{escape(title)}</a>\n'
            f'<div>{authors}</div>\n<div class="meta"><strong data-venue="{escape(record["venue"])}">{venue_label(record["venue"])}</strong>'
            f'{links}</div>{notes(record, group)}\n</div>')


def render():
    confirmed = manual + [x for x in automatic if x.get('doi','').lower() not in holds and not any(match(x, p) for p in manual)]
    others = [x for x in extra if not any(match(x, p) for p in confirmed)]
    rows = [(p, 'primary') for p in confirmed] + [(p, 'extra') for p in others]
    blocks = []
    for year in sorted({p['year'] for p, _ in rows}, reverse=True):
        group = [paper(p, label) for p, label in rows if p['year'] == year]
        blocks.append(f'<details open><summary>{escape(year or "—")} <small>({len(group)})</small></summary>')
        blocks.extend(group)
        blocks.append('</details>')
    page = ROOT.parent / 'index.html'
    h = page.read_text(encoding='utf-8')
    assert h.count('<!--start-->') == h.count('<!--end-->') == 1 and confirmed
    page.write_text(h.split('<!--start-->')[0] + '<!--start-->\n' + '\n'.join(blocks)
                    + '\n<!--end-->' + h.split('<!--end-->')[1], encoding='utf-8')
    review = [r for r in pending.values() if not any(match(r, p) for p in confirmed)]
    save('confirmed.json', manual)
    save('automatic.json', automatic)
    save('review.json', review)
    print(len(confirmed), 'corresponding-author entries,', len(others), 'other papers,', len(review), 'pending')


if __name__ == '__main__':
    if '--offline' not in sys.argv:
        sources = [('ORCID', lambda: orcid_records(get('https://pub.orcid.org/v3.0/' + ORCID + '/works'))),
                   ('OpenAlex', sync_openalex)]
        for name, func in sources:
            try:
                func()
                print(name, 'checked')
            except Exception as exc:
                # Never echo a request URL containing a key.
                print(f'::warning::{name} skipped ({getattr(exc, "code", type(exc).__name__)}). Keeping saved papers.')
    render()
