/* Rugby rankings dashboard: one view at a time, state kept in the URL hash,
   and selectors that only offer choices there is data for. */
'use strict';

const NAMES = {
    'celtic': 'United Rugby Championship', 'premiership': 'Premiership', 'top14': 'Top 14',
    'pro-d2': 'Pro D2', 'championship': 'RFU Championship', 'euro-champions': 'Champions Cup',
    'euro-challenge': 'Challenge Cup', 'super-rugby': 'Super Rugby', 'six-nations': 'Six Nations',
    'rugby-championship': 'Rugby Championship', 'rugby-world-cup': 'Rugby World Cup',
    'japan-league-one': 'Japan League One', 'japan-top-league': 'Japan Top League', 'npc': 'NPC',
    'major-league-rugby': 'Major League Rugby', 'currie-cup': 'Currie Cup',
    'anglo-welsh-cup': 'Anglo-Welsh Cup'
};
const ORDER = Object.keys(NAMES);
const title = c => NAMES[c] || c.split('-').map(w => w[0].toUpperCase() + w.slice(1)).join(' ');
const byComp = (a, b) => ((ORDER.indexOf(a) + 1 || 99) - (ORDER.indexOf(b) + 1 || 99)) || title(a).localeCompare(title(b));
const startYear = s => +(String(s).match(/\d{4}/) || [0])[0];
const bySeason = (a, b) => startYear(b) - startYear(a) || String(b).localeCompare(a);
const pct = p => (p > 0 && p < .005) ? '<1%' : (p < 1 && p > .995) ? '>99%' : Math.round(100 * p) + '%';
const uniq = a => [...new Set(a)];

/* Single-year files are exported as competition "six", season "nations-2013".
   Put the two halves back together. */
function fixKey(comp, season) {
    const m = /^([a-z_-]+?)[-_](\d{4}(?:-\d{4})?)$/.exec(season);
    if (m) { comp = `${comp}-${m[1]}`; season = m[2]; }
    return { comp: comp.replace(/_/g, '-'), season };
}

const cache = new Map();
function load(name, fallback = null) {
    if (!cache.has(name)) {
        cache.set(name, d3.json(`data/${name}.json`).catch(e => {
            console.warn(`Could not load ${name}.json`, e);
            cache.delete(name);
            return fallback;
        }));
    }
    return cache.get(name);
}

async function matches() {
    const raw = await load('matches_index', []);
    if (!raw.fixed) {
        raw.forEach(m => { m.raw = m.season; Object.assign(m, fixKey(m.competition, m.season)); });
        raw.fixed = true;
    }
    return raw;
}

/* ---------- small DOM helpers ---------- */
const view = d3.select('#view');
const controls = d3.select('#controls');
const tip = d3.select('#tip');

function hover(sel, text) {
    sel.on('mousemove.tip', (e, d) => {
        tip.attr('hidden', null).text(text(d));
        const box = tip.node().getBoundingClientRect();
        tip.style('left', Math.min(e.clientX + 12, innerWidth - box.width - 8) + 'px')
            .style('top', (e.clientY + 14) + 'px');
    }).on('mouseleave.tip', () => tip.attr('hidden', true));
}

function panel(root, heading, note) {
    const s = root.append('section');
    s.append('h2').text(heading);
    if (note) s.append('p').attr('class', 'note').text(note);
    return s;
}

function table(root, columns, rows) {
    const t = root.append('div').attr('class', 'scroll').append('table');
    t.append('thead').append('tr').selectAll('th').data(columns).join('th')
        .attr('class', c => c.left ? 'l' : null).attr('title', c => c.help || null).text(c => c.name);
    const tr = t.append('tbody').selectAll('tr').data(rows).join('tr');
    tr.selectAll('td').data(r => columns.map(c => ({ c, v: c.value(r) }))).join('td')
        .attr('class', d => d.c.left ? 'l' : null).text(d => d.v ?? '–');
    return tr;
}

function select(label, options, value, onchange) {
    const l = controls.append('label').text(label);
    const s = l.append('select').on('change', function () { onchange(this.value); });
    s.selectAll('option').data(options).join('option')
        .attr('value', d => d.value).property('selected', d => d.value === value).text(d => d.text);
}

/* ---------- routing ---------- */
function route() {
    const [name, query] = location.hash.slice(1).split('?');
    return { name: VIEWS[name] ? name : 'matches', q: Object.fromEntries(new URLSearchParams(query)) };
}

function go(changes) {
    const { name, q } = route();
    Object.assign(q, changes);
    Object.keys(q).forEach(k => q[k] || delete q[k]);
    const query = new URLSearchParams(q).toString();
    location.hash = name + (query ? '?' + query : '');
}

let token = 0;
async function render(keepScroll) {
    const mine = ++token;
    const { name, q } = route();
    d3.selectAll('nav a').attr('aria-current', function () { return this.getAttribute('href') === '#' + name ? 'page' : null; });
    tip.attr('hidden', true);
    const y = scrollY;
    let draw;
    try {
        draw = await VIEWS[name](q);
    } catch (e) {
        console.error(e);
        draw = () => view.append('p').attr('class', 'note').text('This view could not be drawn. The data files may be missing or incomplete.');
    }
    if (mine !== token) return;   // the user has already moved on
    view.html('');
    controls.html('');
    draw();
    if (keepScroll) scrollTo(0, y);
}

/* ---------- matches ---------- */
async function matchesView(q) {
    const [upcoming, history, all] = await Promise.all(
        [load('upcoming_predictions', []), load('prediction_history', []), matches()]);
    const key = (d, h, a) => `${d.slice(0, 10)}|${h}|${a}`;
    const past = new Map(history.map(p => [key(p.date, p.home_team, p.away_team), p]));

    return () => {
        const comps = uniq([...upcoming.map(m => m.competition), ...all.map(m => m.competition)]).sort(byComp);
        select('Competition', [{ value: '', text: 'All competitions' }, ...comps.map(c => ({ value: c, text: title(c) }))],
            q.comp || '', v => go({ comp: v, more: '' }));
        const input = controls.append('label').text('Team').append('input')
            .attr('type', 'search').attr('placeholder', 'Filter by team').property('value', q.team || '');
        const upBox = view.append('section');
        const resBox = view.append('section');

        const list = () => {
            const needle = input.property('value').trim().toLowerCase();
            const wanted = (c, h, a) => (!q.comp || c === q.comp) && (!needle || `${h} ${a}`.toLowerCase().includes(needle));
            const today = new Date(Date.now() - 36e5 * 3).toISOString();
            const next = upcoming.filter(m => m.date >= today && wanted(m.competition, m.home_team, m.away_team))
                .sort((a, b) => a.date.localeCompare(b.date));
            const done = all.filter(m => m.home_score != null && wanted(m.competition, m.home, m.away))
                .sort((a, b) => b.date.localeCompare(a.date));
            const limit = 20 + 40 * (+q.more || 0);
            const day = d => new Date(d).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });

            upBox.html('');
            upBox.append('h2').text('Coming up');
            upBox.append('p').attr('class', 'note').text('Predicted scores are posterior means. The bar shows the chance of a home win (blue), draw (grey) and away win (orange).');
            if (!next.length) upBox.append('p').text('No predicted fixtures for this selection.');
            next.slice(0, needle || q.comp ? 60 : 24).forEach(m => {
                const row = upBox.append('div').attr('class', 'match');
                row.append('div').attr('class', 'home').classed('win', m.home_win_prob > m.away_win_prob).text(m.home_team);
                row.append('div').attr('class', 'score').text(`${Math.round(m.home_score_pred)} – ${Math.round(m.away_score_pred)}`);
                row.append('div').classed('win', m.away_win_prob > m.home_win_prob).text(m.away_team);
                const bar = row.append('div').attr('class', 'bar');
                [['--home', m.home_win_prob], ['--draw', m.draw_prob], ['--away', m.away_win_prob]].forEach(([c, p]) =>
                    bar.append('i').style('background', `var(${c})`).style('flex', `${p} 1 0`));
                const pred = row.append('div').attr('class', 'pred');
                pred.append('span').text(pct(m.home_win_prob));
                pred.append('span').text(`draw ${pct(m.draw_prob)}`);
                pred.append('span').text(pct(m.away_win_prob));
                row.append('div').attr('class', 'meta').text(`${day(m.date)} · ${title(m.competition)}`);
            });

            resBox.html('');
            resBox.append('h2').text('Results');
            if (!done.length) resBox.append('p').text('No results for this selection.');
            done.slice(0, limit).forEach(m => {
                const p = past.get(key(m.date, m.home, m.away));
                const row = resBox.append('div').attr('class', 'match');
                row.append('div').attr('class', 'home').classed('win', m.home_score > m.away_score).text(m.home);
                row.append('div').attr('class', 'score').text(`${m.home_score} – ${m.away_score}`);
                row.append('div').classed('win', m.away_score > m.home_score).text(m.away);
                row.append('div').attr('class', 'meta').text(`${day(m.date)} · ${title(m.competition)}` + (p
                    ? ` · predicted ${Math.round(p.home_score_pred)}–${Math.round(p.away_score_pred)}, home win ${pct(p.home_win_prob)}`
                    : ''));
            });
            if (done.length > limit) resBox.append('button').text('Show more results').on('click', () => go({ more: String((+q.more || 0) + 1) }));
        };
        input.on('input', function () {
            const s = new URLSearchParams(route().q);
            this.value ? s.set('team', this.value) : s.delete('team');
            // replaceState: typing should not add browser history entries
            window.history.replaceState(null, '', '#matches' + (String(s) ? '?' + s : ''));
            q.team = this.value;
            list();
        });
        list();
    };
}

/* ---------- tables and season forecast ---------- */
async function tablesView(q) {
    const manifest = await load('index', {});
    const seasons = {};   // comp -> season -> file stem
    for (const stem of manifest.table || []) {
        const i = stem.lastIndexOf('_');
        const { comp, season } = fixKey(stem.slice(0, i), stem.slice(i + 1));
        (seasons[comp] ||= {})[season] = stem;
    }
    const comps = Object.keys(seasons).sort(byComp);
    const comp = seasons[q.comp] ? q.comp : comps[0];
    const years = Object.keys(seasons[comp]).sort(bySeason);
    const season = seasons[comp][q.season] ? q.season : years[0];
    const stem = seasons[comp][season];
    const get = (kind, prefix) => (manifest[kind] || []).includes(stem) ? load(`${prefix}_${stem}`) : null;
    const [rows, predicted, positions, playoff, heat, bracket] = await Promise.all([
        load(`league_table_${stem}`, []),
        get('predicted', 'season_predicted_standings'), get('positions', 'season_position_probs'),
        get('playoff', 'season_playoff_probs'), get('heatmap', 'team_heatmap'), get('bracket', 'knockout_bracket')]);

    return () => {
        select('Competition', comps.map(c => ({ value: c, text: title(c) })), comp, v => go({ comp: v, season: '' }));
        select('Season', years.map(y => ({ value: y, text: y })), season, v => go({ comp, season: v }));

        const chance = new Map((playoff || []).map(d => [d.team, d.playoff_probability]));
        const forecast = new Map((predicted || []).map(d => [d.team, d]));
        const col = (name, f, help) => ({ name, value: f, help });
        const columns = [col('#', r => r.position), { name: 'Team', left: true, value: r => r.team },
            col('P', r => r.played, 'Played'), col('W', r => r.won, 'Won'), col('D', r => r.drawn, 'Drawn'), col('L', r => r.lost, 'Lost'),
            col('PF', r => r.points_for, 'Points for'), col('PA', r => r.points_against, 'Points against'), col('+/−', r => r.points_diff, 'Points difference'),
            col('TF', r => r.tries_for, 'Tries for'), col('BP', r => r.bonus_points, 'Bonus points'), col('Pts', r => r.total_points, 'League points')];
        if (forecast.size) columns.push(col('Expected pts', r => forecast.get(r.team)?.expected_points, 'Expected league points at the end of the season'));
        if (chance.size) columns.push(col('Play-offs', r => chance.has(r.team) ? pct(chance.get(r.team)) : null, 'Probability of reaching the play-offs'));
        table(panel(view, `${title(comp)} ${season}`), columns, rows);

        if (positions?.length) positionChart(view, positions);
        if (heat?.teams?.length) headToHead(view, heat);
        if (bracket?.matches?.length) {
            const s = panel(view, 'Knockout fixtures', bracket.note);
            table(s, [{ name: 'Date', left: true, value: m => m.date ? new Date(m.date).toLocaleDateString() : 'TBD' },
                { name: 'Home', left: true, value: m => m.home_team }, { name: 'Away', left: true, value: m => m.away_team },
                { name: 'Ground', left: true, value: m => m.stadium }], bracket.matches);
        }
    };
}

function positionChart(root, probs) {
    // the forecast lists undecided fixtures as a team called TBC, always last
    probs = probs.filter(t => t.team !== 'TBC');
    const s = panel(root, 'Where each team is likely to finish',
        'Posterior predictive probability of each final league position. Darker is more probable; hover for the number.');
    const places = d3.max(probs, d => Object.keys(d).filter(k => k.startsWith('P(pos')).length);
    const n = Math.min(places, probs.length);
    const left = 140, top = 22, cw = Math.max(22, Math.min(46, (s.node().clientWidth - left - 34) / n || 30)), ch = 24;
    const svg = s.append('div').attr('class', 'scroll').append('svg').attr('width', left + cw * n + 4).attr('height', top + ch * probs.length);
    const colour = p => d3.interpolateBlues(p ? .08 + .92 * Math.sqrt(p) : 0);
    d3.range(1, n + 1).forEach(i => svg.append('text').attr('class', 'muted').attr('x', left + cw * (i - .5)).attr('y', 14).attr('text-anchor', 'middle').text(i));
    probs.forEach((t, row) => {
        const g = svg.append('g').attr('transform', `translate(0,${top + row * ch})`);
        g.append('text').attr('x', left - 8).attr('y', ch / 2 + 4).attr('text-anchor', 'end').text(t.team);
        const cells = g.selectAll('rect').data(d3.range(1, n + 1).map(i => ({ i, p: t[`P(pos ${i})`] || 0 }))).join('rect')
            .attr('x', d => left + cw * (d.i - 1)).attr('width', cw - 2).attr('height', ch - 2).attr('rx', 2)
            .attr('fill', d => d.p ? colour(d.p) : '#f4f5f7');
        hover(cells, d => `${t.team}\nfinishes ${d.i}: ${pct(d.p)}`);
    });
}

function headToHead(root, { teams, matrix }) {
    const s = panel(root, 'Results between teams',
        'Average points margin of the row team over the column team in matches already played. Blue: row team came out ahead. Orange: behind.');
    const left = 140, top = 130, c = Math.max(20, Math.min(34, (s.node().clientWidth - left - 90) / teams.length || 24));
    const svg = s.append('div').attr('class', 'scroll').append('svg').attr('width', left + c * teams.length + 90).attr('height', top + c * teams.length);
    const colour = v => v >= 0 ? d3.interpolateRgb('#eef0f3', '#2a78d6')(Math.min(1, v / 30)) : d3.interpolateRgb('#eef0f3', '#e06a2c')(Math.min(1, -v / 30));
    teams.forEach((t, i) => {
        svg.append('text').attr('x', left - 8).attr('y', top + c * (i + .5) + 4).attr('text-anchor', 'end').text(t);
        svg.append('text').attr('transform', `translate(${left + c * (i + .5)},${top - 6}) rotate(-55)`).text(t);
        const cells = svg.append('g').selectAll('rect').data(teams.map((o, j) => ({ o, j, v: matrix[i][j] }))).join('rect')
            .attr('x', d => left + c * d.j).attr('y', top + c * i).attr('width', c - 2).attr('height', c - 2).attr('rx', 2)
            .attr('fill', d => d.j === i ? '#cfd4da' : d.v == null ? '#f7f8f9' : colour(d.v));
        hover(cells, d => d.j === i ? t : d.v == null ? `${t} v ${d.o}: not played` : `${t} v ${d.o}: ${d.v > 0 ? '+' : ''}${+d.v.toFixed(1)}`);
    });
}

/* ---------- teams ---------- */
async function teamsView(q) {
    const [ranks, all] = await Promise.all([load('team_strength_rankings', []), matches()]);
    const strength = new Map(ranks.map(r => [`${r.team}|${r.season}`, r]));
    const groups = {};   // comp -> season -> team -> strength row
    for (const m of all) {
        for (const t of [m.home, m.away]) {
            const r = strength.get(`${t}|${m.raw}`);
            if (r) (((groups[m.comp] ||= {})[m.season] ||= new Map())).set(t, r);
        }
    }
    const comps = Object.keys(groups).sort(byComp);
    const comp = groups[q.comp] ? q.comp : comps[0];
    const years = Object.keys(groups[comp]).sort(bySeason);
    const season = groups[comp][q.season] ? q.season : years[0];
    const rows = [...groups[comp][season].values()].sort((a, b) => b.ref_margin_mean - a.ref_margin_mean);
    const team = groups[comp][season].has(q.team) ? q.team : rows[0].team;
    const history = ranks.filter(r => r.team === team)
        .map(r => ({ ...r, year: startYear(r.season), label: fixKey('', r.season).season }));
    // a club has one entry per season; national sides have one per competition, so average by year
    const byYear = d3.rollups(history, v => ({
        year: v[0].year,
        ...Object.fromEntries(['attack_mean', 'attack_lower', 'attack_upper', 'defense_mean', 'defense_lower', 'defense_upper']
            .map(k => [k, d3.mean(v, d => d[k])]))
    }), d => d.year).map(d => d[1]).sort((a, b) => a.year - b.year);

    return () => {
        const pick = t => go({ comp, season, team: t });
        select('Competition', comps.map(c => ({ value: c, text: title(c) })), comp, v => go({ comp: v, season: '' }));
        select('Season', years.map(y => ({ value: y, text: y })), season, v => go({ comp, season: v }));
        select('Highlight team', rows.map(r => r.team).sort().map(t => ({ value: t, text: t })), team, pick);

        const grid = view.append('div');
        scatter(panel(grid, 'Attack and defence', 'Posterior mean and 90% credible interval of each team effect (log scoring rate). Up and to the right is better. Click a team to follow it.'), rows, team, pick);
        trend(panel(grid, `${team} over time`, 'Posterior mean with 90% credible interval, by the year each season started.'), byYear);
        ladder(panel(grid, 'Strength in points', 'Predicted margin against an average side on neutral ground: the dot is the mean, the line covers 90% of single-match outcomes.'),
            rows.map(r => ({ name: r.team, mean: r.ref_margin_mean, lo: r.ref_margin_lower, hi: r.ref_margin_upper, win: r.win_prob_vs_ref })),
            { selected: team, onpick: pick, text: d => `${d.name}\nmean ${d.mean.toFixed(1)} (90%: ${d.lo.toFixed(0)} to ${d.hi.toFixed(0)})\nbeats an average side ${pct(d.win)}` });
    };
}

function scatter(s, rows, team, pick) {
    const width = s.node().clientWidth - 34 || 700, height = Math.min(520, Math.max(340, width * .6));
    const m = { l: 46, r: 16, t: 10, b: 36 };
    const svg = s.append('svg').attr('width', width).attr('height', height);
    const x = d3.scaleLinear().domain(d3.extent(rows.flatMap(r => [r.attack_lower, r.attack_upper]))).nice().range([m.l, width - m.r]);
    const y = d3.scaleLinear().domain(d3.extent(rows.flatMap(r => [r.defense_lower, r.defense_upper]))).nice().range([height - m.b, m.t]);
    svg.append('g').attr('class', 'axis').attr('transform', `translate(0,${height - m.b})`).call(d3.axisBottom(x).ticks(6));
    svg.append('g').attr('class', 'axis').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(6));
    svg.append('text').attr('class', 'muted').attr('x', width - m.r).attr('y', height - 4).attr('text-anchor', 'end').text('Attack →');
    svg.append('text').attr('class', 'muted').attr('transform', `translate(12,${m.t}) rotate(-90)`).attr('text-anchor', 'end').text('Defence →');
    const g = svg.selectAll('g.team').data([...rows].sort((a, b) => (a.team === team) - (b.team === team))).join('g').attr('class', 'team click')
        .on('click', (e, d) => pick(d.team));
    const on = d => d.team === team;
    g.append('line').attr('x1', d => x(d.attack_lower)).attr('x2', d => x(d.attack_upper)).attr('y1', d => y(d.defense_mean)).attr('y2', d => y(d.defense_mean))
        .attr('stroke', d => on(d) ? 'var(--away)' : 'var(--home)').attr('stroke-opacity', d => on(d) ? .9 : .15);
    g.append('line').attr('y1', d => y(d.defense_lower)).attr('y2', d => y(d.defense_upper)).attr('x1', d => x(d.attack_mean)).attr('x2', d => x(d.attack_mean))
        .attr('stroke', d => on(d) ? 'var(--away)' : 'var(--home)').attr('stroke-opacity', d => on(d) ? .9 : .15);
    g.append('circle').attr('cx', d => x(d.attack_mean)).attr('cy', d => y(d.defense_mean)).attr('r', d => on(d) ? 7 : 5)
        .attr('fill', d => on(d) ? 'var(--away)' : 'var(--home)').attr('stroke', '#fff');
    // label everything when there is room, otherwise just the selection
    g.filter(d => on(d) || (rows.length <= 20 && width > 600)).append('text')
        .attr('x', d => x(d.attack_mean) + 8).attr('y', d => y(d.defense_mean) - 6)
        .attr('text-anchor', d => x(d.attack_mean) > width - 150 ? 'end' : 'start')
        .style('font-weight', d => on(d) ? 700 : 400).text(d => d.team);
    hover(g, d => `${d.team}\nattack ${d.attack_mean.toFixed(2)}, defence ${d.defense_mean.toFixed(2)}`);
}

function trend(s, data) {
    const width = s.node().clientWidth - 34 || 700;
    const w = width > 640 ? width / 2 - 8 : width, h = 200, m = { l: 40, r: 8, t: 18, b: 24 };
    const box = s.append('div').style('display', 'flex').style('flex-wrap', 'wrap').style('gap', '8px');
    const y = d3.scaleLinear().domain(d3.extent(data.flatMap(d => [d.attack_lower, d.attack_upper, d.defense_lower, d.defense_upper]))).nice().range([h - m.b, m.t]);
    const x = d3.scaleLinear().domain(d3.extent(data, d => d.year)).range([m.l, w - m.r]);
    [['attack', 'Attack', 'var(--home)'], ['defense', 'Defence', 'var(--away)']].forEach(([k, label, colour]) => {
        const svg = box.append('svg').attr('width', w).attr('height', h);
        svg.append('g').attr('class', 'axis').attr('transform', `translate(0,${h - m.b})`).call(d3.axisBottom(x).ticks(Math.min(6, data.length)).tickFormat(d3.format('d')));
        svg.append('g').attr('class', 'axis').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5));
        svg.append('text').attr('x', m.l).attr('y', 11).text(label);
        svg.append('path').datum(data).attr('fill', colour).attr('opacity', .18)
            .attr('d', d3.area().x(d => x(d.year)).y0(d => y(d[k + '_lower'])).y1(d => y(d[k + '_upper'])));
        svg.append('path').datum(data).attr('fill', 'none').attr('stroke', colour).attr('stroke-width', 2)
            .attr('d', d3.line().x(d => x(d.year)).y(d => y(d[k + '_mean'])));
        const dots = svg.selectAll('circle').data(data).join('circle').attr('cx', d => x(d.year)).attr('cy', d => y(d[k + '_mean'])).attr('r', 4).attr('fill', colour);
        hover(dots, d => `${d.year}: ${d[k + '_mean'].toFixed(2)} (${d[k + '_lower'].toFixed(2)} to ${d[k + '_upper'].toFixed(2)})`);
    });
}

/* Ranked dot-and-interval plot, shared by teams and players. */
function ladder(s, rows, { selected, onpick, text }) {
    const width = s.node().clientWidth - 34 || 700, left = Math.min(180, width * .4), row = 22, top = 24;
    const svg = s.append('svg').attr('width', width).attr('height', top + row * rows.length + 4);
    const x = d3.scaleLinear().domain(d3.extent(rows.flatMap(r => [r.lo, r.hi]))).nice().range([left + 8, width - 8]);
    svg.append('g').attr('class', 'axis').attr('transform', `translate(0,${top - 4})`).call(d3.axisTop(x).ticks(width > 500 ? 8 : 4));
    if (x.domain()[0] < 0) svg.append('line').attr('x1', x(0)).attr('x2', x(0)).attr('y1', top - 4).attr('y2', top + row * rows.length).attr('stroke', '#c9d0d8');
    const g = svg.selectAll('g.row').data(rows).join('g').attr('class', 'row click').attr('transform', (d, i) => `translate(0,${top + i * row})`)
        .on('click', (e, d) => onpick(d.name));
    g.append('rect').attr('width', width).attr('height', row).attr('fill', d => d.name === selected ? '#fdf0e8' : 'transparent');
    g.append('text').attr('x', left).attr('y', row / 2 + 4).attr('text-anchor', 'end').style('font-weight', d => d.name === selected ? 700 : 400).text(d => d.name);
    g.append('line').attr('x1', d => x(d.lo)).attr('x2', d => x(d.hi)).attr('y1', row / 2).attr('y2', row / 2)
        .attr('stroke', d => d.name === selected ? 'var(--away)' : 'var(--home)').attr('stroke-width', 3).attr('stroke-opacity', .35).attr('stroke-linecap', 'round');
    g.append('circle').attr('cx', d => x(d.mean)).attr('cy', row / 2).attr('r', 4).attr('fill', d => d.name === selected ? 'var(--away)' : 'var(--home)');
    hover(g, text);
}

/* ---------- players ---------- */
async function playersView(q) {
    const [ranks, players] = await Promise.all([load('player_rankings', []), load('players', [])]);
    const types = uniq(ranks.map(r => r.score_type));
    const type = types.includes(q.type) ? q.type : types[0];
    const top = ranks.filter(r => r.score_type === type).sort((a, b) => b.effect_mean - a.effect_mean).slice(0, +q.n || 25);
    const byName = new Map(players.map(p => [p.name, p]));
    const chosen = byName.get(q.player);

    return () => {
        select('Score type', types.map(t => ({ value: t, text: title(t) })), type, v => go({ type: v }));
        select('Show top', ['25', '50', '100'].map(n => ({ value: n, text: n })), q.n || '25', v => go({ n: v }));
        const l = controls.append('label').text('Find any player');
        l.append('input').attr('type', 'search').attr('list', 'player-names').attr('placeholder', 'Start typing a name')
            .property('value', q.player || '')
            .on('input', function () {
                const v = this.value.toLowerCase();
                d3.select('#player-names').selectAll('option')
                    .data(v.length < 2 ? [] : players.filter(p => p.name.toLowerCase().includes(v)).slice(0, 30), p => p.name)
                    .join('option').attr('value', p => p.name);
                if (byName.has(this.value)) go({ player: this.value });
            });
        l.append('datalist').attr('id', 'player-names');

        if (chosen) {
            const s = panel(view, chosen.name, `${chosen.current_team} · ${chosen.matches} matches · ${chosen.tries_scored} tries · ${chosen.yellows} yellow and ${chosen.reds} red cards`);
            const facts = [['attacking', 'Try-scoring effect'], ['kicking', 'Kicking effect']].filter(([k]) => chosen[k] != null);
            facts.forEach(([k, label]) => s.append('p').text(`${label}: ${chosen[k] > 0 ? '+' : ''}${chosen[k].toFixed(2)} (log scoring rate; 0 is average)`));
            table(s, [{ name: 'Season', left: true, value: d => fixKey('', d[0]).season }, { name: 'Team', left: true, value: d => d[1] }],
                Object.entries(chosen.teams_by_season).sort((a, b) => bySeason(a[0], b[0])));
        }
        ladder(panel(view, `Top players: ${type}`, 'Player effect on the log scoring rate (0 is average), with its 95% credible interval. Click a player for details.'),
            top.map(r => ({ name: r.player, mean: r.effect_mean, lo: r.effect_lower, hi: r.effect_upper })),
            { selected: q.player, onpick: name => { go({ player: name }); scrollTo(0, 0); }, text: d => `${d.name}\n${byName.get(d.name)?.current_team || ''}\n${d.mean.toFixed(2)} (${d.lo.toFixed(2)} to ${d.hi.toFixed(2)})` });
    };
}

/* ---------- about ---------- */
async function aboutView() {
    const summary = await load('summary', {});
    return () => {
        const s = panel(view, 'About this dashboard');
        s.append('p').text(`A hierarchical Bayesian model of rugby scoring, fitted to ${summary.total_matches?.toLocaleString()} matches, ${summary.total_teams} teams and ${summary.total_players?.toLocaleString()} players.`);
        s.append('p').text('Each kind of score is a Poisson process whose log rate is the sum of a player effect, the team’s attack, minus the opponent’s defence, a shirt-number effect and home advantage:');
        s.append('pre').text('log λ = α + β_player + γ_team − δ_opponent + θ_position + η·home + log(minutes / 80)');
        const p = s.append('p');
        [['Data', 'https://github.com/transientlunatic/Rugby-Data'], ['Model code', 'https://github.com/transientlunatic/rugby-pymc'], ['Celtic League final placings', 'celtic_placings.html']]
            .forEach(([text, href], i) => { if (i) p.append('span').text(' · '); p.append('a').attr('href', href).text(text); });
    };
}

const VIEWS = { matches: matchesView, tables: tablesView, teams: teamsView, players: playersView, about: aboutView };

let shown = '';
addEventListener('hashchange', () => {
    const name = route().name;
    render(name === shown);
    if (name !== shown) scrollTo(0, 0);
    shown = name;
});
let lastWidth = innerWidth, timer;
addEventListener('resize', () => {
    if (innerWidth === lastWidth) return;
    lastWidth = innerWidth;
    clearTimeout(timer);
    timer = setTimeout(() => render(true), 200);
});
load('summary', {}).then(s => {
    if (s.generated_at) d3.select('#updated').text('Model updated ' + new Date(s.generated_at).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }));
});
shown = route().name;
render();
