#!/usr/bin/env python3
"""Generate a static Discogs collection recap from JSON, CSV, or a public username."""
import argparse, csv, html, json, os, re, sys, time, urllib.parse, urllib.request
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


def norm(value):
    return re.sub(r'[^a-z0-9]', '', (value or '').casefold().replace('&', 'and'))


def info(row):
    return row.get('basic_information', row)


def collection_added_year(row):
    date = str(row.get('date_added') or row.get('Date Added') or '')
    try:
        return datetime.fromisoformat(date.replace('Z', '+00:00')).year
    except (ValueError, TypeError):
        return None


def parse_json(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    return data.get('releases', data) if isinstance(data, dict) else data


def parse_csv(path):
    rows = []
    with open(path, newline='', encoding='utf-8-sig') as handle:
        for row in csv.DictReader(handle):
            low = {key.strip().casefold(): value for key, value in row.items() if key}
            artist, title = low.get('artist') or low.get('artists') or '', low.get('title') or ''
            if not artist or not title:
                continue
            rows.append({'date_added': low.get('date added') or low.get('date_added') or '',
                         'basic_information': {'title': title, 'artists': [{'name': artist}],
                         'year': low.get('year') or '', 'master_id': low.get('master_id') or '',
                         'id': low.get('release_id') or low.get('id') or '',
                         'genres': re.split(r'[,;]', low.get('genre', '')),
                         'styles': re.split(r'[,;]', low.get('style', ''))}})
    if not rows:
        raise ValueError('CSV needs Artist and Title columns.')
    return rows


def fetch_collection(username, token=''):
    if not token:
        raise ValueError('Discogs now requires an authenticated API request, even for public collections. Set DISCOGS_TOKEN, or use --csv/--json without a PAT.')
    endpoint = f'https://api.discogs.com/users/{urllib.parse.quote(username, safe="")}/collection/folders/0/releases'
    result, page = [], 1
    while True:
        headers = {'User-Agent': 'DiscogsWrapped/1.0 (collection recap)', 'Accept': 'application/json'}
        if token:
            headers['Authorization'] = f'Discogs token={token}'
        request = urllib.request.Request(f'{endpoint}?per_page=100&page={page}', headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise ValueError('Discogs rejected the API request (401). Check that DISCOGS_TOKEN is set and valid; otherwise use a collection CSV or JSON export.') from error
            raise
        result.extend(payload.get('releases', []))
        pages = payload.get('pagination', {}).get('pages', page)
        if page >= pages:
            return result
        time.sleep(2.5)
        page += 1


def ai_story(provider, summary):
    if provider == 'none':
        return ''
    prompt = ('Write a warm, concise 3-sentence year-end record collecting recap from these aggregate stats. '
              'Do not invent facts or make purchase recommendations.\n' + json.dumps(summary, ensure_ascii=False))
    if provider == 'openai':
        key = os.environ.get('OPENAI_API_KEY')
        if not key:
            raise ValueError('Set OPENAI_API_KEY or choose --ai none.')
        body = {'model': os.getenv('OPENAI_MODEL', 'gpt-6-luna'), 'input': prompt, 'max_output_tokens': 180}
        request = urllib.request.Request('https://api.openai.com/v1/responses', data=json.dumps(body).encode(),
                    headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.load(response)
        return '\n'.join(part.get('text', '') for item in data.get('output', [])
                         for part in item.get('content', []) if part.get('type') == 'output_text').strip()
    key = os.environ.get('ANTHROPIC_API_KEY')
    if not key:
        raise ValueError('Set ANTHROPIC_API_KEY or choose --ai none.')
    body = {'model': os.getenv('ANTHROPIC_MODEL', 'claude-haiku-4-5-20251001'), 'max_tokens': 180,
            'messages': [{'role': 'user', 'content': prompt}]}
    request = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
                headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.load(response)
    return '\n'.join(part.get('text', '') for part in data.get('content', []) if part.get('type') == 'text').strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--json', help='Discogs JSON collection export')
    source.add_argument('--csv', help='Discogs CSV collection export')
    source.add_argument('--username', help='Discogs username; DISCOGS_TOKEN is required for API access, including public collections')
    parser.add_argument('--ai', choices=['none', 'openai', 'claude'], default='none')
    library = parser.add_mutually_exclusive_group()
    library.add_argument('--include-library', dest='include_library', action='store_true', help='Include the searchable album-art library (default)')
    library.add_argument('--no-library', dest='include_library', action='store_false', help='Omit the searchable album-art library')
    parser.set_defaults(include_library=True)
    year_options = parser.add_mutually_exclusive_group()
    year_options.add_argument('--year', type=int, default=datetime.now().year, help='Generate one recap year (default: current year)')
    year_options.add_argument('--years', nargs='?', const='', help='Generate multiple years: 2022-2026 or 2022,2024,2026; blank means the last five years')
    parser.add_argument('--out', default='dist')
    args = parser.parse_args()
    rows = parse_json(args.json) if args.json else parse_csv(args.csv) if args.csv else fetch_collection(args.username, os.getenv('DISCOGS_TOKEN', ''))
    if not rows:
        raise ValueError('No collection entries found.')
    source_rows = rows
    known_years = [collection_added_year(row) for row in source_rows if collection_added_year(row) is not None]
    latest_year = max(known_years, default=args.year)
    if args.years is None:
        target_years = [args.year]
    elif not args.years.strip():
        target_years = list(range(args.year - 4, args.year + 1))
    elif '-' in args.years:
        parts = args.years.split('-')
        if len(parts) != 2: raise ValueError('--years range must look like 2022-2026.')
        first, last = (int(part.strip()) for part in parts)
        if first > last: raise ValueError('--years range must start with the earlier year.')
        target_years = list(range(first, last + 1))
    else:
        try: target_years = sorted({int(part.strip()) for part in args.years.split(',') if part.strip()})
        except ValueError as error: raise ValueError('--years must be a year range or comma-separated years.') from error
        if not target_years: raise ValueError('No years were specified.')
    multi_year = len(target_years) > 1
    for year in target_years:
        if year >= latest_year: rows = source_rows
        else: rows = [row for row in source_rows if collection_added_year(row) is not None and collection_added_year(row) <= year]
        artist_albums, artist_year_albums, annual, months, styles, unique = defaultdict(set), defaultdict(set), Counter(), Counter(), Counter(), set()
        for row in rows:
            item = info(row)
            title = item.get('title', '')
            artists = [artist.get('name', '') for artist in item.get('artists', []) if artist.get('name')] or ['Unknown artist']
            primary = artists[0]
            key = 'm:' + str(item['master_id']) if item.get('master_id') else 't:' + norm(primary) + '|' + norm(title)
            unique.add(key)
            styles.update(style.strip() for style in item.get('styles', []) if style and style.strip())
            date = row.get('date_added') or row.get('Date Added') or ''
            try:
                added = datetime.fromisoformat(date.replace('Z', '+00:00'))
                added_year = added.year
                annual[added_year] += 1
                if added_year == year:
                    months[added.strftime('%B')] += 1
            except (ValueError, TypeError):
                added_year = None
            for artist in artists:
                artist_albums[artist].add(key)
                if added_year is not None:
                    artist_year_albums[(added_year, artist)].add(key)

        top = Counter({artist: len(albums) for artist, albums in artist_albums.items()}).most_common(8)
        annual_leaders = []
        for leader_year in range(year - 4, year + 1):
            yearly_counts = {artist: len(albums) for (y, artist), albums in artist_year_albums.items() if y == leader_year}
            if yearly_counts:
                max_count = max(yearly_counts.values())
                annual_leaders.append((leader_year, [(artist, count) for artist, count in yearly_counts.items() if count == max_count]))
            else:
                annual_leaders.append((leader_year, []))
        library = {}
        for row in rows:
            item = info(row)
            credited = [a.get('name', '') for a in item.get('artists', []) if a.get('name')] or ['Unknown artist']
            primary = credited[0]
            key = 'm:' + str(item['master_id']) if item.get('master_id') else 't:' + norm(primary) + '|' + norm(item.get('title', ''))
            if key not in library:
                release_id = item.get('id') or row.get('id')
                library[key] = {'title': item.get('title', ''), 'artists': credited, 'year': item.get('year', ''),
                                'cover': item.get('cover_image') or item.get('thumb') or '', 'release_id': release_id,
                                'pressings': 0, 'added_years': []}
            album = library[key]
            album['pressings'] += 1
            date = row.get('date_added') or row.get('Date Added') or ''
            try:
                added_year = datetime.fromisoformat(date.replace('Z', '+00:00')).year
                if added_year not in album['added_years']:
                    album['added_years'].append(added_year)
            except (ValueError, TypeError):
                pass
            if not album['cover']:
                album['cover'] = item.get('cover_image') or item.get('thumb') or ''
        library_records = sorted(library.values(), key=lambda album: (album['artists'][0].casefold(), album['title'].casefold()))
        first_year = min(annual, default=year)
        growth, cumulative = [], 0
        for current_year in range(first_year, year + 1):
            cumulative += annual[current_year]
            growth.append((current_year, annual[current_year], cumulative))
        peak_month = months.most_common(1)[0] if months else ('—', 0)
        summary = {'year': year, 'entries_added': annual[year], 'collection_entries': len(rows),
                   'unique_master_or_title_keys': len(unique), 'distinct_artist_credits': len(artist_albums),
                   'top_artists': top, 'top_styles': styles.most_common(5)}
        story = ai_story(args.ai, summary)

        output = Path(args.out) / str(year) if multi_year else Path(args.out)
        output.mkdir(parents=True, exist_ok=True)
        def bars(pairs, maximum):
            return ''.join(f'<div class="row"><span>{html.escape(str(label))}</span><div class="track"><i style="width:{max(2, int(100 * value / maximum))}%"></i></div><b>{value}</b></div>' for label, value in pairs)
        growth_max = max(1, max(c for _, _, c in growth))
        growth_rows = ''.join(f'<div class="growthrow"><span>{y}</span><b>{added}</b><div class="track"><i style="width:{max(2, int(100 * added / max(annual.values(), default=1)))}%"></i></div><b>{total}</b><div class="track"><i class="cum" style="width:{max(2, int(100 * total / growth_max))}%"></i></div></div>' for y, added, total in growth)
        stylebars = bars(styles.most_common(8), max((count for _, count in styles.most_common(8)), default=1))
        if args.include_library:
            artistbars = ''.join(f'<button class="row artist-link" type="button" data-artist="{html.escape(artist, quote=True)}"><span>{html.escape(artist)}</span><div class="track"><i style="width:{max(2, int(100 * count / max((v for _, v in top), default=1)))}%"></i></div><b>{count}</b></button>' for artist, count in top)
            choices = ''.join(f'<option>{html.escape(artist)}</option>' for artist in sorted({artist for album in library_records for artist in album['artists']}, key=str.casefold))
            library_data = json.dumps(library_records, ensure_ascii=False).replace('<', '\\u003c')
            library_section = f"""<section id=\"library\"><h2>Browse the collection</h2><p class=\"muted\">{len(library_records)} distinct album entries. Pressings are grouped; covers appear when the source provides artwork.</p><div class=\"library-controls\"><select id=\"artist-filter\"><option value=\"\">All artists</option>{choices}</select><input id=\"album-search\" type=\"search\" placeholder=\"Search album or artist\"><span id=\"library-count\"></span></div><div id=\"album-grid\" class=\"album-grid\"></div><script id=\"album-data\" type=\"application/json\">{library_data}</script><script>(function(){{const data=JSON.parse(document.getElementById('album-data').textContent), artist=document.getElementById('artist-filter'), search=document.getElementById('album-search'), grid=document.getElementById('album-grid'), count=document.getElementById('library-count');function render(){{const term=search.value.toLocaleLowerCase(), selected=artist.value;const shown=data.filter(x=>(!selected||x.artists.includes(selected))&&(!term||(x.title+' '+x.artists.join(' ')).toLocaleLowerCase().includes(term)));grid.replaceChildren();for(const x of shown){{const card=document.createElement('article');card.className='album-card';if(x.cover&&(x.cover.startsWith('https://i.discogs.com/')||x.cover.startsWith('https://img.discogs.com/'))){{const img=document.createElement('img');img.loading='lazy';img.src=x.cover;img.alt='Cover art for '+x.title;card.append(img)}}else{{const blank=document.createElement('div');blank.className='no-cover';blank.textContent='No artwork';card.append(blank)}}const h=document.createElement('h3');h.textContent=x.title;card.append(h);const a=document.createElement('p');a.textContent=x.artists.join(', ');card.append(a);const meta=document.createElement('small');meta.textContent=(x.year?'Release '+x.year+' · ':'')+x.pressings+' pressing'+(x.pressings===1?'':'s');card.append(meta);if(x.release_id){{const link=document.createElement('a');link.href='https://www.discogs.com/release/'+encodeURIComponent(x.release_id);link.target='_blank';link.rel='noopener noreferrer';link.textContent='Open on Discogs ↗';card.append(link)}}grid.append(card)}}count.textContent=shown.length+' albums';}}artist.addEventListener('change',render);search.addEventListener('input',render);document.querySelectorAll('.artist-link').forEach(button=>button.addEventListener('click',()=>{{artist.value=button.dataset.artist;render();document.getElementById('library').scrollIntoView({{behavior:'smooth'}})}}));render();}})();</script><p class=\"privacy-note\">The complete album list and available artwork URLs are embedded in this page. Review before publishing it publicly.</p></section>"""
        else:
            artistbars = bars(top, max((count for _, count in top), default=1))
            library_section = ''

        def cover_collage(albums):
            tiles = []
            for album in albums[:15]:
                cover = album.get('cover', '')
                title = html.escape(album.get('title', ''), quote=True)
                if cover.startswith('https://i.discogs.com/') or cover.startswith('https://img.discogs.com/'):
                    tiles.append(f'<img src="{html.escape(cover, quote=True)}" alt="{title}" title="{title}" loading="lazy">')
                else:
                    tiles.append(f'<div class="collage-placeholder" title="{title}">♪</div>')
            return '<div class="cover-collage">' + ''.join(tiles) + '</div>' if tiles else '<div class="empty-collage">No dated albums available</div>'

        leader_cards = []
        if top:
            artist = top[0][0]
            albums = [album for album in library_records if artist in album['artists']]
            leader_cards.append(f'<article class="leader-card overall-leader"><div class="eyebrow">Most albums in the collection</div><h3>{html.escape(artist)}</h3><div class="leader-count">{len(artist_albums[artist])}<small> distinct albums</small></div>{cover_collage(albums)}</article>')
        for leader_year, winners in annual_leaders:
            if not winners:
                leader_cards.append(f'<article class="leader-card"><div class="eyebrow">Most added · {leader_year}</div><p class="muted">No dated additions recorded.</p></article>')
                continue
            for artist, count in winners:
                albums = [album for album in library_records if artist in album['artists'] and leader_year in album['added_years']]
                leader_cards.append(f'<article class="leader-card"><div class="eyebrow">Most added · {leader_year}</div><h3>{html.escape(artist)}</h3><div class="leader-count">{count}<small> distinct albums added</small></div>{cover_collage(albums)}</article>')
        highlight_section = '<h2>Collection leaders</h2><div class="leader-grid">' + ''.join(leader_cards) + '<p class="muted leader-note">Overall ranking counts distinct albums. Yearly leaders count distinct albums added to Discogs in that calendar year. Pressings don’t inflate either count.</p></div>'
        story_section = f'<section class="story"><div class="eyebrow">Your year, in a few words</div><p>{html.escape(story)}</p></section>' if story else ''
        year_nav = ('<nav class="year-nav"><span>Other years</span>' + ''.join(f'<a href="../{other}/index.html">{other}</a>' for other in target_years if other != year) + '</nav>') if multi_year else ''
        snapshot_note = 'Historical pages estimate the collection at year end from entries currently present with a Discogs Date Added on or before that year. Removed albums and entries without dates cannot be reconstructed.' if year < latest_year else 'Date Added records when an item was entered into Discogs, not necessarily when it was purchased.'
        page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="dark"><title>Collection Wrapped {year}</title><style>
    +@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;600;700;800&display=swap');*{{box-sizing:border-box}}body{{margin:0;background:#111314;color:#f3f0e8;font-family:'DM Sans',sans-serif}}main{{max-width:1050px;margin:auto;padding:32px 22px 64px}}.hero{{padding:clamp(30px,7vw,68px);border-radius:28px;background:linear-gradient(130deg,#d8f376,#54ddb9 54%,#7892ff);color:#111314}}.eyebrow{{font:500 11px 'DM Mono',monospace;letter-spacing:.13em;text-transform:uppercase}}h1{{font-size:clamp(48px,11vw,108px);line-height:.88;letter-spacing:-.07em;margin:24px 0}}.hero p{{font-size:18px;max-width:540px}}.discogs-note{{font-size:12px!important;line-height:1.5;background:#ffffff44;padding:10px 12px;border-radius:10px}}h2{{font-size:32px;letter-spacing:-.04em;margin:48px 0 16px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;margin-top:16px}}.leader-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:14px}}.leader-card{{background:#1c2021;border:1px solid #303637;border-radius:18px;padding:20px;overflow:hidden}}.leader-card h3{{font-size:22px;margin:10px 0}}.leader-count{{font-size:26px;font-weight:800;margin:8px 0 14px}}.leader-count small{{font-size:12px;font-weight:400;color:#aeb7b4}}.cover-collage{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:5px}}.cover-collage img,.collage-placeholder{{width:100%;aspect-ratio:1;object-fit:cover;border-radius:5px;background:#384244}}.collage-placeholder{{display:grid;place-items:center;color:#aeb7b4}}.leader-note{{grid-column:1/-1;margin:2px 4px 8px}}.year-nav{{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:18px 2px;color:#aeb7b4;font:12px 'DM Mono',monospace}}.year-nav a{{display:inline-block;padding:7px 11px;border:1px solid #384244;border-radius:999px;text-decoration:none}}.artist-link{{color:inherit;background:transparent;border:0;text-align:left;width:100%;padding:0;cursor:pointer}}.library-controls{{display:flex;gap:12px;flex-wrap:wrap;margin:18px 0}}.library-controls input,.library-controls select{{background:#222829;color:#f3f0e8;border:1px solid #465050;border-radius:10px;padding:12px;min-width:210px}}.album-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(155px,1fr));gap:14px}}.album-card{{background:#222829;border:1px solid #343b3c;border-radius:16px;padding:12px;min-width:0}}.album-card img,.no-cover{{width:100%;aspect-ratio:1;object-fit:cover;border-radius:10px;background:#384244}}.no-cover{{display:grid;place-items:center;color:#aeb7b4;font:12px 'DM Mono',monospace}}.album-card h3{{font-size:15px;line-height:1.25;margin:12px 0 6px}}.album-card p{{font-size:12px;margin:0 0 8px;color:#aeb7b4}}.album-card small{{display:block;color:#aeb7b4;margin-bottom:10px}}.privacy-note{{font-size:12px;color:#f5cd82;margin-top:16px}}.card,article,.box,.bars,.story{{background:#1c2021;border:1px solid #303637;border-radius:18px;padding:22px}}.metric,.score{{font-size:48px;font-weight:800;letter-spacing:-.06em;margin:9px 0}}.score small{{font-size:22px;color:#9da6a3}}.muted,article p{{color:#aeb7b4}}.row{{display:grid;grid-template-columns:180px 1fr 36px;gap:14px;align-items:center;margin:12px 0;font-size:14px}}.growthrow{{display:grid;grid-template-columns:50px 35px minmax(70px,1fr) 45px minmax(70px,1fr);gap:10px;align-items:center;margin:12px 0;font:12px 'DM Mono',monospace}}.cum{{background:linear-gradient(90deg,#8296ff,#c38cff)}}.track{{height:10px;border-radius:99px;background:#303637;overflow:hidden}}.track i{{height:100%;display:block;border-radius:99px;background:linear-gradient(90deg,#d8f376,#54ddb9)}}.row b{{font:500 13px 'DM Mono';text-align:right}}a,summary{{color:#d8f376}}details{{margin:16px 0;cursor:pointer}}li{{margin:7px 0}}.story p{{font-size:20px;line-height:1.5}}footer{{color:#929b98;font-size:12px;line-height:1.65;margin-top:34px}}@media(max-width:600px){{main{{padding:14px}}.row{{grid-template-columns:120px 1fr 28px;font-size:12px}}.growthrow{{grid-template-columns:38px 24px minmax(34px,1fr) 28px minmax(34px,1fr);gap:6px;font-size:10px}}}}</style></head><body><main><header class="hero"><div class="eyebrow">A year in records · {year}</div><h1>Collection<br>Wrapped<br>{year}</h1><p>A year in additions, favorite artists, and the collection's longer story.</p><p class="discogs-note">This application uses Discogs’ API but is not affiliated with, sponsored or endorsed by Discogs.</p></header>{year_nav}
    +<section class="grid"><div class="card"><div class="eyebrow">Added in {year}</div><div class="metric">{annual[year]}</div><p class="muted">Discogs collection entries</p></div><div class="card"><div class="eyebrow">Collection size</div><div class="metric">{len(rows)}</div><p class="muted">entries · {len(unique)} unique album keys</p></div><div class="card"><div class="eyebrow">Peak addition month</div><div class="metric">{html.escape(peak_month[0])}</div><p class="muted">{peak_month[1]} dated additions across the export</p></div></section>{story_section}
    +{highlight_section}<h2>Collection growth</h2><div class="bars"><div class="eyebrow">Year · added · annual bar · cumulative · growth bar</div>{growth_rows}<p class="muted">Annual counts are Discogs entries; cumulative totals show collection growth.</p></div><h2>Most collected artists</h2><div class="bars">{artistbars}<p class="muted">Unique master IDs where available; otherwise normalized artist and album titles.</p></div><h2>Styles in the collection</h2><div class="bars">{stylebars}<p class="muted">Discogs style tags can overlap and describe releases, not listening time.</p></div>{library_section}<footer>Generated from a collection export or public Discogs collection. {html.escape(snapshot_note)} Public pages reveal the generated recap and the leader collages. {'AI writing sent aggregate counts and top artist/style names to ' + args.ai + '.' if args.ai != 'none' else 'AI writing was disabled; no AI provider received collection data.'}</footer></main></body></html>'''.replace('\n+', '\n')
        (output / 'index.html').write_text(page, encoding='utf-8')
        print(f'Generated {output}/index.html from {len(rows)} entries; AI: {args.ai}.')
    root = Path(args.out)
    root.mkdir(parents=True, exist_ok=True)
    with (root / 'annual-growth.csv').open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle); writer.writerow(['year', 'entries_added', 'cumulative_entries']); writer.writerows(growth)
    if multi_year:
        newest = max(target_years)
        links = ''.join(f'<li><a href="{year}/index.html">Collection Wrapped {year}</a></li>' for year in sorted(target_years, reverse=True))
        root_page = f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="0; url={newest}/index.html"><title>Discogs Wrapped</title><body><main><h1>Discogs Wrapped</h1><p><a href="{newest}/index.html">Open the latest recap ({newest})</a></p><h2>Browse other years</h2><ul>{links}</ul></main></body></html>'
        (root / 'index.html').write_text(root_page, encoding='utf-8')
        print(f'Generated {root}/index.html linking {len(target_years)} years.')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'Error: {error}', file=sys.stderr)
        sys.exit(1)
