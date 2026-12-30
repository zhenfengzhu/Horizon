import { icon as i, logo, scenery } from './icons.js';
import { monitoring, pageCount } from './monitor.js';
const $ = (s) => document.querySelector(s);
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const num = (n) => n.toLocaleString('zh-CN'),
  pct = (a, b) => (b ? ((100 * a) / b).toFixed(1) + '%' : '—');
const titles = {
  home: '数据概览',
  reports: '日报中心',
  library: '内容库',
  topics: '选题分析',
  insights: '深度分析',
  monitor: '分析与监控',
  sources: '信息源管理',
  keywords: '关键词管理',
  jobs: '运行记录',
  mcp: 'MCP 工具',
  features: '功能中心',
  settings: '系统设置',
};
const groups = [
  ['工作空间', 'home', 'reports', 'library', 'topics', 'insights', 'monitor'],
  ['采集管理', 'sources', 'keywords', 'jobs', 'mcp'],
  ['系统', 'features', 'settings'],
];
const names = {
  douyin: '抖音',
  xiaohongshu: '小红书',
  github: 'GitHub',
  rss: 'RSS',
  twitter: 'X',
  hackernews: 'Hacker News',
  reddit: 'Reddit',
  bluesky: 'Bluesky',
  mastodon: 'Mastodon',
  openbb: 'OpenBB',
  google_news: 'Google 新闻',
  gdelt: 'GDELT',
  telegram: 'Telegram',
};
const colors = {
  xiaohongshu: '#ff7545',
  douyin: '#6079f4',
  github: '#36bbaa',
  twitter: '#ffc259',
  rss: '#ab8aef',
};
const labels = {
  weekly: '五平台周报',
  creator: '五平台日报',
  domestic: '国内社媒日报',
  general: '综合日报',
  demo: '国内版离线样例',
  mcp: 'MCP 摘要',
};
const modes = {
  weekly: '生成周报',
  growth: '热点增长监控',
  comments: '评论区需求分析',
  video: '视频内容解析',
  default: '智能复用缓存',
  refresh: '重新采集',
  overseas: '仅刷新海外',
  reanalyze: '缓存重新分析',
  enhance: '缓存深度分析',
  score_items: 'AI 评分',
  filter_items: '筛选去重',
  enrich_items: '补充背景',
  generate_summary: '生成摘要',
  fetch_items: '采集内容',
  run_pipeline: '完整流程',
  validate_config: '校验配置',
};
const relations = {
  local: '国内选题',
  same: '国内已有同题',
  related: '国内有相近需求',
  unseen: '国内样本未见同题',
};
const areas = { general: '综合日报', social: '国内社媒', overseas: '海外来源' };
const features = [
  [
    '推送与发布',
    'bell',
    [
      '邮件推送与订阅',
      '微信推送',
      '飞书推送',
      '钉钉推送',
      '企业微信推送',
      'Slack 推送',
      'Discord 推送',
      '自定义 Webhook',
      'GitHub Pages 发布',
      '定时运行',
    ],
  ],
  [
    '采集与模型',
    'sources',
    [
      'Reddit 评论采集',
      '多模型自动切换',
      '多语言日报',
      '更多综合信息源接入五平台日报',
      '外部 MCP 进程实时指标',
    ],
  ],
  ['更多分析与提醒', 'chart', ['月报', '实时热点提醒']],
  [
    '个人与数据',
    'settings',
    ['收藏与个人反馈', 'API 费用统计', '数据库管理', '自动生成视频脚本', '自媒体平台自动发布'],
  ],
];
const pageName = () => (Object.hasOwn(titles, location.hash.slice(1)) ? location.hash.slice(1) : 'home');
let data,
  page = pageName(),
  day = '',
  toastTimer,
  search = '',
  filter = '',
  type = '',
  p = 1,
  order = 'score',
  interval,
  reportData;
const modal = $('#modal');
const go = (id, filterValue = '', text = '', status = '') => {
  page = id;
  history.replaceState(null, '', '#' + id);
  filter = filterValue;
  search = text;
  type = status;
  order = 'score';
  p = 1;
  modal.close();
  document.body.classList.remove('menu');
  render();
  window.scrollTo(0, 0);
};
const btn = (act, title, ic = '', cls = '', attrs = '') =>
  `<button type="button" data-act="${act}" class="btn ${cls}" ${attrs}>${ic ? i(ic, 17) : ''}${title}</button>`;
const ib = (act, ic, title) => btn(act, '', ic, 'bare', `title="${title}" aria-label="${title}"`);
const pill = (text, tone = 'green') => `<span class="pill ${tone}">${esc(text)}</span>`;
const tile = (ic, tone) => `<span class="tile ${tone}">${i(ic, 21)}</span>`;
const more = (id, label = '查看全部') =>
  `<button class="more" data-nav="${id}">${label} ${i('right', 14)}</button>`;
const head = (title, right = '') => `<div class="panel-head"><h2>${title}</h2>${right}</div>`;
const blank = (text = '暂无符合条件的数据') =>
  `<div class="blank">${i('folder', 32)}<span>${text}</span></div>`;
const aria = {
  monDays: '趋势时间范围',
  monPlatform: '趋势平台',
  monTarget: '分析作品',
  filter: '筛选类别',
  type: '入选状态',
  order: '排序',
  bucket: '时间间隔',
  split: '平台统计范围',
  kind: '日报类型',
  mode: '运行方式',
  douyinSort: '抖音排序',
  xiaohongshuSort: '小红书排序',
};
const select = (id, entries, value) =>
  `<select id="${id}" aria-label="${aria[id] || id}">${Object.entries(entries)
    .map(([k, v]) => `<option value="${esc(k)}" ${k === value ? 'selected' : ''}>${esc(v)}</option>`)
    .join('')}</select>`;
const field = (title, input) => `<label class="field"><span>${title}</span>${input}</label>`;
const input = (id, value = '', attrs = '') => `<input name="${id}" value="${esc(value)}" ${attrs}>`;
const modalActions = (ok, act, ic = 'check') =>
  `<footer>${btn('close', '取消')}${btn(act, ok, ic, 'primary')}</footer>`;
function dialog(title, html, wide = false) {
  modal.className = wide ? 'wide' : '';
  modal.innerHTML = `<div class="modal-head"><h2 id="dialog-title">${esc(title)}</h2>${ib('close', 'close', '关闭')}</div><div class="modal-body">${html}<p id="modal-error" role="alert"></p></div>`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
function notify(msg, bad = false) {
  clearTimeout(toastTimer);
  $('#toast').innerHTML = i(bad ? 'info' : 'check') + esc(msg);
  $('#toast').className = 'shown';
  toastTimer = setTimeout(() => ($('#toast').className = ''), 3400);
}
async function api(path, payload) {
  const res = await fetch('/api/' + path, {
    method: payload ? 'POST' : 'GET',
    headers: { 'X-Horizon': '1', 'Content-Type': 'application/json' },
    body: payload ? JSON.stringify(payload) : undefined,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Error(body.error || '请求失败，请检查本地服务');
  return body;
}
let loadId = 0;
async function load(next = day) {
  const id = ++loadId;
  const state = await api('state?day=' + encodeURIComponent(next));
  if (id !== loadId) return;
  data = state;
  day = data.day;
  render();
  watchJobs();
}
function render() {
  const group = groups.find((g) => g.includes(page))[0];
  $('#sidebar').innerHTML = `<button class="brand" data-nav="home">${logo}<b>Horizon</b></button>
    <nav>${groups.map(([name, ...pages]) => `<div class="group">${name}</div>${pages.map((key) => `<button title="${titles[key]}" data-nav="${key}" class="nav ${key === page ? 'active' : ''}">${i(key, 19)}<span>${titles[key]}</span>${key === 'jobs' && busy() ? '<em class="dot"></em>' : ''}</button>`).join('')}`).join('')}</nav>
    <div class="sidefoot">${scenery}<div class="machine">${i('monitor', 19)}<span>本地工作区<small>${location.host}</small></span><em class="dot"></em></div></div>`;
  $('#bar').innerHTML =
    `<div class="crumb">${ib('collapse', 'collapse', '切换导航')}<span>${group}</span>${i('right', 14)}<b>${titles[page]}</b></div>
    <div class="tools"><button data-act="search" class="global">${i('search', 17)}<span>搜索内容、日报或功能</span><kbd>Ctrl K</kbd></button>
    ${ib('reload', 'sync', '重新读取本地文件')}${ib('theme', document.body.classList.contains('night') ? 'sun' : 'moon', '切换主题')}
    <span class="sep"></span><button class="avatar" data-nav="settings" aria-label="工作区设置" title="系统设置">H</button></div>`;
  const dated = ['home', 'library', 'topics', 'insights', 'monitor'].includes(page);
  const launcher = ['home', 'reports', 'jobs'].includes(page);
  $('#main').innerHTML = `<div class="heading"><h1>${titles[page]}</h1><div class="row">
    ${
      dated
        ? `<label class="date">${i('calendar', 16)}<select aria-label="数据日期" id="date">${[
            ...new Set([data.today, ...data.days, day]),
          ]
            .sort()
            .reverse()
            .map(
              (d) =>
                `<option ${d === day ? 'selected' : ''} value="${d}">${d.replaceAll('-', ' / ')}</option>`,
            )
            .join('')}</select>${i('down', 14)}</label>`
        : ''
    }
    ${launcher ? btn(busy() ? 'logs' : 'generate', busy() ? '运行中' : '生成日报', busy() ? 'sync' : 'plus', 'primary') : ''}</div></div>
    ${{ home, reports, library, topics, insights, monitor: mon.render, sources, keywords, settings, jobs, features: featurePage, mcp }[page]()}`;
  document.title = titles[page] + ' · Horizon';
}
// Overview uses saved snapshots only. Changing a chart never starts a collection.
const items = () => data.items,
  approved = () => items().filter((x) => x.selected);
const busy = () => data.jobs[0]?.status === 'running';
function home() {
  const total = items().length,
    selected = approved().length,
    domestic = items().filter((x) => ['douyin', 'xiaohongshu'].includes(x.platform)).length;
  const local = data.topics.filter((x) => x.type === 'local').length;
  const stats = [
    [
      '采集总量',
      num(total),
      '条',
      'layers',
      'orange',
      `国内 ${domestic}　海外 ${total - domestic}`,
      'library',
      '',
    ],
    [
      'AI 入选',
      num(selected),
      '条',
      'spark',
      'blue',
      `精选 ${items().filter((x) => x.featured).length} 条国内作品`,
      'library',
      'selected',
    ],
    [
      '内容入选率',
      pct(selected, total),
      '',
      'pie',
      'green',
      `已审阅 ${items().filter((x) => x.score != null).length} 条内容`,
      'library',
      'selected',
    ],
    [
      '选题建议',
      num(data.topics.length),
      '个',
      'topics',
      'purple',
      `跨平台 ${data.topics.length - local}　国内 ${local}`,
      'topics',
      '',
    ],
  ];
  const recent = data.reports
    .filter(
      (r) => ['general', 'creator', 'domestic'].includes(r.kind) && !r.language.endsWith('preview'),
    )
    .slice(0, 3);
  return `<div class="stats">${stats
    .map(
      ([
        title,
        n,
        unit,
        ic,
        tone,
        sub,
        nav,
        f,
      ]) => `<button class="panel metric" data-nav="${nav}" data-type="${f}">
      <span class="metric-title">${title}</span>${tile(ic, tone)}<strong>${n}<small>${unit}</small></strong><span class="muted">${sub}</span>
    </button>`,
    )
    .join('')}</div>
    <div class="duo"><section class="panel chart">${head('采集内容时间分布', select('bucket', { 2: '每 2 小时', 1: '每小时', 4: '每 4 小时' }, '2'))}<div id="plot">${plot(2)}</div></section>
    <section class="panel">${head('平台分布', select('split', { all: '全部采集', selected: 'AI 入选' }, 'all'))}<div id="donut">${donut(false)}</div></section></div>
    <div class="duo"><section class="panel list">${head('最新日报', more('reports'))}${recent.map(reportRow).join('') || blank('暂时没有日报')}</section>
    <section class="panel list">${head('热门关键词', more('keywords', '管理关键词'))}${hotwords()}</section></div>`;
}
function plot(step) {
  const end = Math.max(...data.sources.map((x) => Date.parse(x.at) || 0));
  if (!items().length || !Number.isFinite(end)) return blank('所选日期暂无采集数据');
  const hour = 3600000,
    stop = end,
    count = 24 / step - 1;
  const bars = Array.from({ length: count + 1 }, (_, j) => ({
    time: stop - (count - j) * step * hour,
    values: [0, 0],
  }));
  for (const item of items()) {
    const k = Math.ceil((Date.parse(item.published) - stop) / hour / step) + count;
    if (bars[k]) {
      bars[k].values[0]++;
      if (item.selected) bars[k].values[1]++;
    }
  }
  const high = Math.max(1, ...bars.map((b) => b.values[0])),
    tick = Math.max(1, Math.ceil(high / 4 / (high > 12 ? 5 : 1)) * (high > 12 ? 5 : 1));
  const x = (j) => 38 + (560 * j) / count,
    y = (v) => 192 - (v * 174) / (tick * 4);
  const time = (b) => new Date(b.time + 8 * hour).toISOString().slice(11, 16);
  const ticks = Array.from(
    { length: 5 },
    (_, j) =>
      `<path d="M38 ${y(tick * j)}H598" stroke="var(--line)" stroke-dasharray="4,4"/><text x="22" y="${y(tick * j) + 4}" text-anchor="end">${tick * j}</text>`,
  ).join('');
  const lines = ['#ff7545', '#6079f4']
    .map((color, k) => {
      let path = `M${x(0)} ${y(bars[0].values[k])}`;
      bars.slice(1).forEach((v, j) => {
        const mid = (x(j) + x(j + 1)) / 2;
        path += ` C${mid} ${y(bars[j].values[k])},${mid} ${y(v.values[k])},${x(j + 1)} ${y(v.values[k])}`;
      });
      return `<defs><linearGradient id="fade${k}" x2="0" y2="1"><stop stop-color="${color}" stop-opacity=".2"/><stop offset="1" stop-color="${color}" stop-opacity=".01"/></linearGradient></defs>
    <path d="${path} L598 192 H38 Z" fill="url(#fade${k})"/><path d="${path}" fill="none" stroke="${color}" stroke-width="2.8" vector-effect="non-scaling-stroke"/>
    ${bars.map((b, j) => `<circle cx="${x(j)}" cy="${y(b.values[k])}" r="3.6" stroke="${color}" stroke-width="2" fill="var(--card)"/>`).join('')}`;
    })
    .join('');
  return `<div class="legend"><span><em></em>采集内容</span><span><em></em>AI 入选</span><small>最近 24 小时 · 北京时间</small></div>
  <div class="graph"><svg viewBox="0 0 624 228" preserveAspectRatio="none">${ticks}${lines}
  ${bars
    .map(
      (
        b,
        j,
      ) => `${j === count || (j % (4 / step) === 0 && count - j > 1) ? `<text x="${x(j)}" text-anchor="middle" y="218">${time(b)}</text>` : ''}
    <rect class="hoverbar" data-tip="${time(b)} 前 ${step} 小时 · 采集 ${b.values[0]}　入选 ${b.values[1]}" data-pos="${(100 * x(j)) / 624}" x="${x(j) - 280 / count}" y="0" width="${560 / count}" height="195"/>`,
    )
    .join('')}</svg><aside id="tooltip"></aside></div>`;
}
function donut(selected) {
  const pool = selected ? approved() : items(),
    total = pool.length;
  if (!total) return blank('暂无平台数据');
  let offset = 0,
    rows = '';
  const rings = Object.entries(colors)
    .map(([key, color]) => {
      const n = pool.filter((x) => x.platform === key).length;
      const ratio = (100 * n) / total;
      rows += `<button data-nav="library" data-filter="${key}" data-type="${selected ? 'selected' : ''}"><span style="background:${color}"></span>${names[key]}<b>${n}</b><small>${pct(n, total)}</small></button>`;
      const circle = `<circle cx="100" cy="100" r="81" pathLength="100" stroke="${color}" stroke-dasharray="${Math.max(0.05, ratio - 0.55)} 100" stroke-dashoffset="${-offset}" />`;
      offset += ratio;
      return n ? circle : '';
    })
    .join('');
  return `<div class="ring-area"><div class="ring"><svg viewBox="0 0 200 200" fill="none" stroke-width="24">${rings}</svg><div><strong>${total}</strong>${selected ? '入选总量' : '采集总量'}</div></div><div class="breakdown">${rows}</div></div>`;
}
function hotwords() {
  const map = new Map();
  for (const x of approved()) for (const w of x.keywords) map.set(w, (map.get(w) || 0) + 1);
  const top = [...map].sort((a, b) => b[1] - a[1]).slice(0, 5);
  return `<div class="ranking">${top.map(([w, n], j) => `<button data-nav="library" data-word="${esc(w)}" data-type="word"><b>${j + 1}</b><span>${esc(w)}</span><div><em style="width:${(100 * n) / top[0][1]}%"></em></div><strong>${n}</strong></button>`).join('') || blank('暂无入选关键词')}</div>`;
}

// Reports, searchable content and topic references.
function reportRow(r) {
  const [ic, tone] = {
    creator: ['layers', 'orange'],
    weekly: ['calendar', 'green'],
    domestic: ['reports', 'blue'],
    general: ['globe', 'green'],
    demo: ['spark', 'purple'],
    mcp: ['mcp', 'purple'],
  }[r.kind];
  return `<button class="report-row" data-report="${esc(r.id)}">${tile(ic, tone)}<div><b>${labels[r.kind]}${r.language === 'zh' ? '' : ' · ' + esc(r.language)}</b><small>${r.day}</small></div>
    ${pill('已生成')}<time>${i('clock', 14)}${r.time.slice(-5)}</time>${i('right', 16)}</button>`;
}
function toolbar(hint, opts, extras = '') {
  return `<div class="toolbar"><label class="local-search">${i('search', 17)}<input id="find" placeholder="${hint}" value="${esc(search)}"></label>${select('filter', opts, filter)}${extras}</div>`;
}
function reports() {
  return `<section class="panel">${toolbar('搜索日报名称或日期', { '': '全部日报', ...labels })}<div id="results">${reportList()}</div></section>`;
}
function reportList() {
  return (
    data.reports
      .filter((r) => (!filter || filter === r.kind) && match(labels[r.kind] + r.day + r.id))
      .map(reportRow)
      .join('') || blank()
  );
}
async function openReport(id) {
  reportData = await api('report?id=' + encodeURIComponent(id));
  if (id.startsWith('weekly/')) reportData.name = '五平台周报-' + reportData.name;
  dialog(
    reportData.name,
    `<div class="row">${btn('md', '下载 Markdown', 'download')}${btn('html', '下载 HTML', 'download')}</div><article class="reading">${reportData.html}</article>`,
    true,
  );
}
function download(html) {
  const style = `body{margin:35px auto;font:16px/1.9 sans-serif;color:#233040;max-width:860px;padding:20px;overflow-wrap:anywhere}h2{margin-top:36px;color:#c4532a}a{color:#2d5fa3}td,th{padding:6px 14px;border:1px solid #ddd}table{border-collapse:collapse}`;
  const doc = `<!doctype html><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><style>${style}</style>${reportData.html}`;
  const link = document.createElement('a');
  link.href = URL.createObjectURL(
    new Blob([html ? doc : reportData.md], { type: html ? 'text/html' : 'text/markdown' }),
  );
  link.download = html ? reportData.name.replace(/\.md$/, '.html') : reportData.name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
const match = (value, q = search) => value.toLowerCase().includes(q.toLowerCase().trim());
const contentMatch = (x, q) =>
  match([x.title, x.original, x.author, x.text, x.summary, ...x.keywords].join(' '), q);
const totalInteractions = (x) => Object.values(x.metrics).reduce((a, b) => a + b, 0);
const src = (x) =>
  `<span class="source"><em style="background:${colors[x.platform] || '#7992ac'}"></em>${esc(names[x.platform] || x.platform)}</span>`;
function library() {
  return `<section class="panel">${toolbar(
    '标题、作者或关键词',
    { '': '全部平台', ...Object.fromEntries(Object.keys(colors).map((k) => [k, names[k]])) },
    select(
      'type',
      {
        '': '全部内容',
        selected: 'AI 入选',
        ...(data.insights?.options?.dedup && !data.insights.dedup_failed
          ? { unique: '主题去重后' }
          : {}),
        tracked: '追踪博主',
        featured: '国内精选',
        rejected: '未入选',
        word: '入选关键词',
      },
      type,
    ) +
      select(
        'order',
        { score: '评分优先', time: '最新发布', likes: '点赞最多', save: '收藏最多', share: '转发最多' },
        order,
      ),
  )}
    <div id="results">${contentList()}</div></section>`;
}
function contentList() {
  const hidden = new Set((data.insights.groups || []).flatMap((g) => g.ids.slice(1)));
  const pool = items().filter(
    (x) =>
      (!filter || x.platform === filter) &&
      (type === 'word'
        ? x.selected && (!search || x.keywords.includes(search))
        : contentMatch(x) &&
          (!type ||
            (type === 'selected' && x.selected) ||
            (type === 'unique' && x.selected && !hidden.has(x.id)) ||
            (type === 'tracked' && x.tracked) ||
            (type === 'featured' && x.featured) ||
            (type === 'rejected' && !x.selected))),
  );
  const rank = (x) =>
    ({
      score: x.score ?? -1,
      time: Date.parse(x.published),
      likes: x.metrics.like_count ?? x.metrics.favorite_count ?? -1,
      save: x.metrics.collect_count ?? -1,
      share: x.metrics.share_count ?? x.metrics.retweet_count ?? -1,
    })[order];
  pool.sort((a, b) => rank(b) - rank(a) || totalInteractions(b) - totalInteractions(a));
  if (!pool.length) return blank();
  const pages = Math.ceil(pool.length / 15);
  p = Math.max(1, Math.min(p, pages));
  return `<div class="tablebox"><table><thead><tr><th>来源</th><th>标题与摘要</th><th>AI 评分</th><th>状态</th><th>发布时间</th></tr></thead><tbody>
    ${pool
      .slice((p - 1) * 15, p * 15)
      .map(
        (
          x,
        ) => `<tr><td>${src(x)}</td><td><button class="textlink" data-item="${esc(x.id)}">${esc(x.title || x.text || '查看内容')}</button>
      <small>${esc(x.summary || x.author || x.keywords.join(' · '))}</small></td><td>${x.score ?? '—'}</td><td>${pill(x.featured ? '国内精选' : x.selected ? '已入选' : x.score == null ? '未审阅' : '未入选', x.selected ? 'green' : 'gray')}</td><td>${stamp(x.published)}</td></tr>`,
      )
      .join('')}</tbody></table></div>
    <div class="pager"><span>共 ${pool.length} 条</span>${btn('prev', '上一页', '', '', p === 1 ? 'disabled' : '')} ${p} / ${pages} ${btn('next', '下一页', '', '', p === pages ? 'disabled' : '')}</div>`;
}
const stamp = (v) =>
  v
    ? new Date(v).toLocaleString('zh-CN', {
        timeZone: 'Asia/Shanghai',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
    : '—';
function openItem(id) {
  const x = items().find((row) => row.id === id);
  if (!x) return;
  const article = data.insights.articles?.find((a) => a.id === id);
  const metrics = {
    like_count: '点赞',
    favorite_count: '喜欢',
    comment_count: '评论',
    share_count: '转发',
    collect_count: '收藏',
    reply_count: '回复',
    retweet_count: '转帖',
    stars_total: '总星数',
    stars_period: '新增星数',
  };
  dialog(
    '内容详情',
    `<div class="row">${src(x)} ${pill(x.selected ? '已入选' : '未入选', x.selected ? 'green' : 'gray')} ${pill('评分 ' + (x.score ?? '—'), 'blue')}</div>
    <h3>${esc(x.title)}</h3><div class="muted">${esc(x.author)}　${stamp(x.published)} ${x.tracked ? pill('追踪 @' + x.tracked, 'blue') : ''}</div><p>${esc(article?.summary || x.summary)}</p>
    ${article ? articleButton(article) : ''}
    ${mon.itemActions(x)}
    <p class="excerpt">${esc(x.text || x.original)}</p><div class="row wrap">${x.keywords.map((w) => pill(w, 'purple')).join('')}</div>
    <p>${Object.entries(x.metrics)
      .map(([k, v]) => metrics[k] + ' ' + num(v))
      .join('　')}</p>
    ${x.url ? `<a class="btn primary" target="_blank" rel="noopener noreferrer" href="${esc(x.url)}">查看原文 ${i('up')}</a>` : ''}`,
  );
}
function topics() {
  return `<section class="panel">${toolbar('搜索选题或制作方案', { '': '全部选题', ...relations }, more('insights', '深度分析'))}<div id="results">${topicList()}</div></section>`;
}
function topicList() {
  return (
    data.topics
      .map((t, j) => ({ ...t, j }))
      .filter((t) => (!filter || t.type === filter) && match(t.title + t.why + t.plan))
      .map(
        (t) => `<div class="idea">${pill(relations[t.type], t.type === 'local' ? 'blue' : 'orange')}
    <h3>${esc(t.title)}</h3><p>${esc(t.why)}</p><div class="excerpt"><b>如何验证</b>　${esc(t.plan)}</div>
    <div class="row wrap">${t.refs
      .map((key) => items().find((x) => x.id === key))
      .filter(Boolean)
      .map(
        (x) =>
          `<button class="ref" data-item="${esc(x.id)}">${src(x)} ${esc(x.title)} ${i('up', 14)}</button>`,
      )
      .join('')}</div></div>`,
      )
      .join('') || blank()
  );
}
// Configuration panels send only the edited section to the local service.
const save = (area, label = '保存设置') => btn('save', label, 'check', 'primary', `data-area="${area}"`);
const soon = (name) =>
  `<button class="future" data-soon="${esc(name)}">${esc(name)}${i('right', 15)}</button>`;
function sources() {
  return `<div class="sections">${['social', 'overseas', 'general']
    .map((area) => {
      const config = data.settings[area];
      return `<section class="panel" id="s-${area}">${head(areas[area], config.sources ? save(area, '保存信息源') : '')}
      ${
        !config.sources
          ? blank('请先完成本地配置')
          : `<div class="toggles">${Object.entries(config.sources)
              .map(([key, arr]) =>
                arr
                  .map(
                    (row, n) => `<label>
      <span>${esc(names[key] || key)}<small>${esc(row.name === 'trending' ? '趋势榜' : row.name)}</small></span><input class="switch" type="checkbox" data-key="${key}" ${row.enabled ? 'checked' : ''}></label>`,
                  )
                  .join(''),
              )
              .join('')}</div>`
      }
      ${area === 'overseas' ? `<div class="row wrap">${btn('feed', '添加 RSS', 'plus')}${btn('repo', '跟踪仓库版本', 'plus')}${btn('keywords', '编辑 X 搜索词', 'keywords')}</div>` : ''}
    </section>`;
    })
    .join(
      '',
    )}<section class="panel">${head('扩展采集')}<div class="options">${insightLink('fulltext')}${insightLink('track')}${soon('Reddit 评论采集')}</div></section></div>`;
}
const words = (s) => [
  ...new Set(
    s
      .split(/[,，\n]/)
      .map((v) => v.trim())
      .filter(Boolean),
  ),
];
function keywords() {
  const s = data.settings.social;
  return `<div class="sections"><section class="panel" id="s-social">${head('国内搜索关键词', save('social', '保存关键词'))}
    <p class="muted">每行一个词，也可使用逗号分隔。仅搜索图文的词需同时出现在搜索词中。</p>
    <div class="forms">${['douyin', 'xiaohongshu']
      .filter((key) => s[key])
      .map(
        (key) => `<div><h3>${names[key]}</h3>
    ${field('搜索词', `<textarea rows="8" name="${key}">${esc(s[key].keywords.join('\n'))}</textarea>`)}
    ${field('仅搜索图文', input(key + 'Images', s[key].images.join('，')))}
    ${field('排序方式', select(key + 'Sort', { general: '综合排序', like_count_descending: '点赞优先', time_descending: '时间优先' }, s[key].sort))}</div>`,
      )
      .join('')}</div></section>
    <section class="panel" id="s-overseas">${head('X 搜索关键词', save('overseas', '保存关键词'))}
    ${field('每个关键词查询一页', input('twitter', (data.settings.overseas.keywords || []).join('，')))}</section>
    <section class="panel">${head('国内关键词对照', pill(day, 'gray'))}${wordTable()}</section></div>`;
}
function wordTable() {
  const keys = [...new Set(items().flatMap((x) => x.keywords))];
  const metric = (k, w) => {
    const rows = approved().filter((x) => x.platform === k && x.keywords.includes(w));
    const likes = rows.map((x) => x.metrics.like_count).filter(Number.isFinite);
    return `<td>${rows.length} 条${likes.length ? ' · 最高 ' + num(Math.max(...likes)) + ' 赞' : ''}</td>`;
  };
  return keys.length
    ? `<div class="tablebox"><table><thead><tr><th>关键词</th><th>抖音入选</th><th>小红书入选</th></tr></thead>
    <tbody>${keys.map((w) => `<tr><td>${esc(w)}</td>${metric('douyin', w)}${metric('xiaohongshu', w)}</tr>`).join('')}</tbody></table></div>`
    : blank();
}
function settings() {
  const numeric = (name, v, opts = 'min="1"') => input(name, v, `type="number" ${opts}`);
  return `<div class="sections">${['social', 'general']
    .map((area) => {
      const s = data.settings[area];
      return `<section class="panel" id="s-${area}">${head(area === 'social' ? '社媒与五平台日报' : '综合日报', s.model ? save(area) : '')}
      ${
        s.model
          ? `<div class="forms">${field(esc(s.provider) + ' 模型', input('model', s.model))}${field('采集时段（小时）', numeric('hours', s.hours))}
      ${field('入选分数 · ' + esc(s.profile), numeric('threshold', s.threshold ?? '', 'min="0" max="10" step="0.1"'))}
      ${field('并行分析数', numeric('concurrency', s.concurrency))}
      ${
        area === 'social'
          ? ['douyin', 'xiaohongshu']
              .filter((k) => s[k])
              .map((k) => field(names[k] + '精选上限', numeric(k, s[k].limit)))
              .join('')
          : ''
      }</div>`
          : blank('请先运行 Horizon-Setup.cmd 完成配置')
      }</section>`;
    })
    .join('')}
  <section class="panel" id="s-keys">${head('接口密钥', save('keys', '更新密钥'))}
    <p class="muted">密钥写入项目根目录的 .env 文件。留空保留原值，环境变量优先。</p>
    <div class="forms">${Object.entries(data.settings.keys)
      .map(([k, v]) =>
        field(
          k + '　' + pill(v === null ? '无法读取' : v ? '已配置' : '未配置', v ? 'green' : 'gray'),
          input(k, '', 'type="password" autocomplete="new-password" placeholder="输入新密钥"'),
        ),
      )
      .join('')}</div></section>
    <section class="panel">${head('更多设置', more('features'))}<div class="options">${['多模型自动切换', '多语言日报', '定时运行', '消息推送'].map(soon).join('')}</div></section></div>`;
}
// Per-day results remain separate from the settings for the next analysis.
let insightTab = 'dedup';
const analysisTabs = {
  dedup: {
    title: '五平台 AI 主题去重',
    label: '主题去重',
    icon: 'layers',
    key: 'groups',
    help: '对五个平台入选内容进行比较，同一事件或方法优先保留高分内容。合并后仍可查看每个来源。',
    empty: '没有发现需要合并的同题内容。',
  },
  history: {
    title: '历史日报检索与关联',
    label: '历史日报',
    icon: 'jobs',
    key: 'history',
    help: '为高分主题查找所选日期之前的相关日报。手动检索随时可用，仅查询本地文件。',
    empty: '未找到更早的相关报道。',
  },
  track: {
    title: 'X 指定博主追踪',
    label: 'X 博主追踪',
    icon: 'keywords',
    help: '输入 X 用户名，每行一个，也可用逗号分隔。保存后下次采集海外数据时查询，清空并保存即可停止追踪。',
  },
  fulltext: {
    title: 'RSS 全文提取',
    label: 'RSS 全文',
    icon: 'reports',
    key: 'articles',
    help: '提取入选文章的正文并生成中文要点，供主题去重和选题比较使用。长文分段取样，提取失败时保留订阅摘要。',
    empty: '当日没有可展示的文章正文。',
  },
  web: {
    title: '联网背景调查',
    label: '联网调查',
    icon: 'globe',
    key: 'web',
    help: '将达到分数线的主题标题提交给搜索服务，依据检索摘要补充背景，并保留可核对的来源。',
    empty: '当日没有符合条件且有来源支持的背景资料。',
  },
};
const insightLink = (k) =>
  `<button class="future" data-act="insight" data-tab="${k}">${analysisTabs[k].title}${i('right', 15)}</button>`;
const handles = () => [
  ...new Set(
    $('#handles')
      .value.split(/[\s,，、]+/)
      .filter(Boolean)
      .map((s) => s.toLowerCase()),
  ),
];
function accountCost() {
  const count = new Set(handles().map((h) => h.replace(/^@/, ''))).size;
  return `${count} 个账号，启用 X 后每次刷新额外查询 ${count} 页，预计增加 ${count * 10} 积分。`;
}
function analysisNotice() {
  const opt = data.settings.analysis;
  return (
    ' 五平台分析会调用模型，按用量计费。' +
    (opt.fulltext ? `最多读取 ${opt.article_limit} 篇 RSS 原文。` : '') +
    (opt.web ? `最多向搜索服务提交 ${opt.web_limit} 个主题标题。` : '')
  );
}
function enhance() {
  if (busy()) return showLog();
  dialog(
    '重新分析五平台日报',
    `<p>使用 ${esc(day)} 的国内和海外缓存，按已保存的设置更新该日的五平台日报及分析结果。不会重新采集 SocialDataX，也不会查询新增的 X 账号。</p><p class="excerpt">${analysisNotice()}</p>${modalActions('开始分析', 'runEnhance', 'spark')}`,
  );
}
function insightControls() {
  const tab = analysisTabs[insightTab],
    opt = data.settings.analysis;
  const tracking = insightTab === 'track',
    overseas = data.settings.overseas;
  const enabled = overseas.sources?.twitter?.[0]?.enabled;
  const quantity = (k, title, min, max) =>
    field(title, input(k, opt[k], `type="number" min="${min}" max="${max}" required`));
  const fields = {
    history: quantity('history_days', '自动关联范围（1–365 天）', 1, 365),
    fulltext: quantity('article_limit', '每期文章上限（1–20 篇）', 1, 20),
    web:
      quantity('web_threshold', '最低评分（0–10 分）', 0, 10) +
      quantity('web_limit', '每期调查上限（1–10 条）', 1, 10),
    track: field(
      '博主名单',
      `<textarea id="handles" rows="5" placeholder="@用户名">${esc((overseas.users || []).map((u) => '@' + u.replace(/^@/, '')).join('\n'))}</textarea>`,
    ),
  };
  return `<section class="panel" id="insightSettings">${head(tab.title, tracking ? pill(enabled ? 'X 已启用' : 'X 未启用', enabled ? 'green' : 'gray') : `<input type="checkbox" class="switch" id="enabled" aria-label="启用${tab.title}" ${opt[insightTab] ? 'checked' : ''}>`)}
  <p>${tab.help}</p>${fields[insightTab] || ''}
  ${tracking ? `<p id="accountCost"></p>${!enabled ? more('sources', '前往启用 X') : ''}` : ''}
  ${btn('saveInsight', tracking ? '保存名单' : '保存设置', 'check', 'primary')}
  <small>${tracking ? '保存不产生费用，刷新海外数据会重新查询所有已启用的来源。' : '保存后用于下一次分析，已有日报保持不变。'}</small></section>`;
}
async function saveInsight() {
  if (insightTab === 'track') return persist('overseas', { users: handles() });
  const values = { [insightTab]: $('#enabled').checked };
  for (const el of document.querySelectorAll('#insightSettings input[type=number]')) {
    if (!el.reportValidity()) return;
    values[el.name] = Number(el.value);
  }
  return persist('analysis', values);
}
const articleButton = (a) =>
  btn('readArticle', '阅读正文 · ' + num(a.chars) + ' 字', 'reports', '', 'data-id="' + esc(a.id) + '"');
async function readArticle(id) {
  const result = await api('article?day=' + day + '&id=' + encodeURIComponent(id));
  dialog(
    items().find((x) => x.id === id)?.title || 'RSS 文章正文',
    `<div class="article-text">${esc(result.text)}</div>`,
    true,
  );
}
const archiveLink = (r) =>
  `<button class="insight-source" data-report="${esc(r.report)}"><span>${esc(r.day)} · ${esc(labels[r.report.split('/')[0]])}</span><strong>${esc(r.title)}</strong>${i('right', 15)}</button>`;
function archiveBox() {
  return `<section class="panel">${head('检索本地日报', pill('含今天', 'gray'))}
  <div class="archive-form"><input id="archiveQuery" placeholder="搜索五平台、国内或综合日报" maxlength="120" aria-label="搜索历史日报">
  <select id="archiveDays" aria-label="检索时段"><option value="7">近 7 天</option><option value="30">近 30 天</option><option value="90" selected>近 90 天</option><option value="365">近一年</option></select>${btn('searchArchive', '检索', 'search')}</div>
  <div id="archiveResults" aria-live="polite"></div></section>`;
}
let archiveRequest = 0;
async function searchArchive() {
  const query = $('#archiveQuery').value.trim(),
    box = $('#archiveResults'),
    request = ++archiveRequest;
  if (!query) {
    box.textContent = '请输入标题或关键词';
    $('#archiveQuery').focus();
    return;
  }
  box.textContent = '正在检索…';
  try {
    const results = await api(`history?q=${encodeURIComponent(query)}&days=${$('#archiveDays').value}`);
    if (request === archiveRequest)
      box.innerHTML =
        results
          .map((r) => `<div class="finding">${archiveLink(r)}<p>${esc(r.text)}</p></div>`)
          .join('') || blank('未找到相关日报，请尝试其他关键词或扩大检索时段。');
  } catch (error) {
    box.textContent = '';
    throw error;
  }
}
function insightResults() {
  const tab = analysisTabs[insightTab],
    analysis = data.insights,
    tracking = insightTab === 'track';
  const byId = new Map(items().map((x) => [x.id, x]));
  const rows = tracking
    ? items().filter((x) => x.platform === 'twitter' && x.tracked)
    : analysis[tab.key] || [];
  function original(id, tag = '') {
    const x = byId.get(id);
    if (!x) return '';
    return `<button class="insight-source" data-item="${esc(id)}">${src(x)}<strong>${esc(x.title)}</strong>${tag ? pill(tag, 'blue') : ''}${i('right', 15)}</button>`;
  }
  function finding(r) {
    if (tracking) return original(r.id, '@' + r.tracked);
    if (tab.key === 'groups')
      return `<h3>${esc(r.title)}</h3>${r.ids.map((id, n) => original(id, n ? '同题' : '保留')).join('')}`;
    if (tab.key === 'history') return original(r.id) + r.links.map(archiveLink).join('');
    const description = `<p>${esc(r.summary || '正文已缓存，暂未生成解读。')}</p>`;
    if (tab.key === 'articles')
      return (
        original(r.id) +
        description +
        articleButton(r) +
        (r.source ? ' ' + pill(r.source === 'rss_feed' ? '订阅正文' : '网页正文', 'blue') : '') +
        (r.sampled ? ' ' + pill('分段取样', 'gray') : '')
      );
    return (
      original(r.id) +
      description +
      r.sources
        .filter((s) => s.url)
        .map(
          (s) =>
            `<a class="insight-source" href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${i('globe', 15)}<strong>${esc(s.title)}</strong>${i('up', 15)}</a>`,
        )
        .join('')
    );
  }
  const run = analysis.options?.[insightTab];
  const empty = tracking
    ? '所选日期暂无追踪记录。保存名单后，下一次采集海外数据时会标记命中的作品。'
    : !analysis.options
      ? '这期日报还没有深度分析结果。'
      : !run
        ? '生成这期日报时未开启此功能。'
        : tab.empty;
  const headline =
    { groups: '合并的同题内容', history: '自动关联', articles: '文章要点', web: '背景与来源' }[
      tab.key
    ] || '追踪到的作品';
  let detail = '';
  if (tab.key === 'groups' && analysis.dedup_failed)
    return `<section class="panel">${head(headline, pill('未完成', 'orange'))}${blank('主题去重未完成，已保留全部入选内容。')}</section>`;
  if (run && tab.key === 'groups') {
    const count = rows.reduce((sum, r) => sum + r.ids.length - 1, 0);
    detail = `<p>入选 ${approved().length} 条，合并 ${count} 条重复内容，保留 ${approved().length - count} 条。</p>`;
  }
  if (run && tab.key === 'web')
    detail = `<p>${esc(analysis.web_date)} 调查 ${analysis.queries || 0} 条，${rows.length} 条有可引用的资料。</p>`;
  return `<section class="panel">${head(headline, pill(rows.length + ' ' + (tab.key === 'groups' ? '组' : '条'), 'blue'))}
  ${detail}${rows.map((row) => `<div class="finding">${finding(row)}</div>`).join('') || blank(empty)}</section>`;
}
function insights() {
  const tracking = insightTab === 'track',
    issues = data.insights.issues || [];
  const canRefresh = data.reports.some((r) => r.kind === 'domestic' && r.day === data.today);
  const today = btn('generate', '生成今日日报', 'plus');
  const trackAction = !data.settings.overseas.sources?.twitter?.[0]?.enabled
    ? more('sources', '启用 X')
    : canRefresh
      ? btn('refreshX', '刷新今日海外数据', 'sync')
      : today;
  const action = busy()
    ? btn('logs', '运行中', 'sync')
    : tracking
      ? trackAction
      : data.canEnhance
        ? btn('enhance', '重新分析所选日报', 'spark')
        : today;
  const trackHelp = canRefresh
    ? '仅更新今天的海外数据，保留国内采集结果。'
    : '今天尚无国内日报，可生成五平台日报同步采集。';
  return `<div class="insight-workspace"><nav class="insight-tabs" aria-label="分析功能">${Object.entries(
    analysisTabs,
  )
    .map(
      ([k, t]) =>
        `<button data-act="insight" data-tab="${k}" aria-pressed="${k === insightTab}">${i(t.icon, 17)}${t.label}</button>`,
    )
    .join('')}</nav>
  <div class="insight-layout">${insightControls()}
    <div class="findings">
      ${insightTab === 'history' ? archiveBox() : ''}
      <div class="insight-run"><div><b>${esc(day)} · 五平台日报</b><small>${tracking ? trackHelp : data.canEnhance ? '已缓存国内和海外数据，可直接分析。' : '当日缺少采集缓存或国内评分，无法重新分析。'}</small></div>${action}</div>
      ${!tracking && issues.length ? `<details class="panel"><summary>本期有 ${issues.length} 项未完成</summary>${issues.map((t) => `<p>${esc(t)}</p>`).join('')}</details>` : ''}
      ${insightResults()}
    </div>
  </div></div>`;
}

const mon = monitoring({
  state: () => data,
  load,
  go,
  esc,
  names,
  pill,
  btn,
  head,
  field,
  input,
  select,
  api,
  persist,
  start,
  dialog,
  blank,
  busy,
  notify,
  fail,
  modalActions,
  stamp,
  openReport,
  reportRow,
});
function featurePage() {
  return `<div class="sections"><section class="panel">${head(i('insights') + ' 五平台深度分析', pill('已接入'))}<div class="options">${Object.keys(analysisTabs).map(insightLink).join('')}</div></section><section class="panel">${head(i('chart') + ' 分析与监控', pill('已接入'))}<div class="options">${mon.links().join('')}</div></section>${features
    .map(
      (
        [title, ic, opts],
        j,
      ) => `<section class="panel">${head(`${i(ic)} ${title}`, pill(j < 2 ? '尚未接入' : '待开发', 'gray'))}
  <div class="options">${opts.map(soon).join('')}</div></section>`,
    )
    .join('')}</div>`;
}

// Job history, MCP stages and collection controls.
function jobTitle(job) {
  if (job.kind === 'monitor') return esc(job.day) + ' · ' + esc(modes[job.mode]);
  if (job.kind === 'demo' || job.kind === 'general') return labels[job.kind];
  return (job.kind === 'mcp' ? 'MCP' : labels[job.kind]) + ' · ' + esc(modes[job.mode]);
}
function jobs() {
  return `<div class="sections"><section class="panel">${head('任务记录', btn('generate', '新建任务', 'plus'))}
  ${data.jobs.length ? data.jobs.map((job) => `<button class="job" data-log="${esc(job.id)}">${tile('jobs', 'orange')}<div><b>${jobTitle(job)}</b><small>${job.time}</small></div>${jobStatus(job)}${i('right', 16)}</button>`).join('') : blank('尚未从管理后台启动任务')}</section>
  <section class="panel">${head('最近一次平台采集', pill(data.day, 'gray'))}
    ${data.sources.map((s) => `<div class="job">${src({ platform: s.id })}<div>${stamp(s.at)}</div>${s.count} 条 ${pill({ success: '成功', empty: '无内容', partial_failure: '部分失败', failure: '失败' }[s.status], s.status === 'success' ? 'green' : 'orange')}</div>`).join('') || blank()}</section>
  <section class="panel">${head('MCP 运行', more('mcp', '查看阶段记录'))}${runList()}</section></div>`;
}
function runList() {
  return (
    data.runs
      .map(
        (
          run,
        ) => `<div class="idea"><b>${esc(run.id)}</b><p class="muted">${run.time}　${esc({ success: '采集成功', failure: '采集失败', partial_failure: '部分失败', empty: '无内容' }[run.status] || run.status)}</p><div class="row wrap">
    ${Object.entries(run.stages)
      .map(([s, n]) =>
        btn(
          'stage',
          esc({ raw: '采集', scored: '评分', filtered: '筛选', enriched: '补充背景' }[s]) +
            ' · ' +
            (n ?? '—'),
          '',
          '',
          `data-stage="${s}" data-run="${run.id}"`,
        ),
      )
      .join('')}
    ${data.reports
      .filter((r) => r.id.startsWith('mcp/' + run.id + '/'))
      .map((r) => btn('', '查看摘要', 'reports', '', `data-report="${r.id}"`))
      .join('')}</div>
    ${
      page === 'mcp'
        ? `<div class="row wrap">${Object.entries({
            score_items: 'raw',
            filter_items: 'scored',
            enrich_items: 'filtered',
            generate_summary: null,
          })
            .filter(([, pre]) => (pre ? pre in run.stages : Object.keys(run.stages).length))
            .map(([s]) => btn('mcp', modes[s], 'play', 'soft', `data-step="${s}" data-run="${run.id}"`))
            .join('')}</div>`
        : ''
    }
    </div>`,
      )
      .join('') || blank('暂无 MCP 记录')
  );
}
function mcp() {
  return `<div class="sections"><section class="panel">${head('综合日报处理流程')}
  <div class="row wrap">${['validate_config', 'fetch_items', 'run_pipeline'].map((step) => btn('mcp', modes[step], step === 'validate_config' ? 'check' : 'play', step === 'run_pipeline' ? 'primary' : '', `data-step="${step}"`)).join('')}</div>
  <p class="muted">使用综合日报配置。可从采集开始分步执行，或直接运行完整流程。摘要保存在 MCP 运行目录中。</p></section>
  <section class="panel">${head('运行与阶段数据')}${runList()}</section>
  <section class="panel">${head('客户端接入')}<p>在项目根目录通过标准输入输出启动 MCP 服务。</p>
  <code>uv run horizon-mcp</code><div class="options">${soon('Webhook 推送')}${soon('外部 MCP 进程实时指标')}</div></section></div>`;
}
async function showStage(run, stage) {
  const rows = await api(`stage?run=${encodeURIComponent(run)}&stage=${stage}`);
  dialog(
    `阶段内容 · ${rows.length} 条`,
    rows
      .map(
        (x) =>
          `<div class="idea">${src(x)}<h3>${esc(x.title)}</h3><p>${esc(x.text?.slice(0, 300))}</p>${x.score != null ? `<div class="excerpt">${pill('评分 ' + x.score, 'blue')}　${esc(x.reason)}</div>` : ''}${x.enriched ? `<p>${esc(x.enriched)}</p>` : ''}${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">查看原文 ↗</a>` : ''}</div>`,
      )
      .join('') || blank(),
    true,
  );
}
const jobStatus = (job) =>
  pill(
    { running: '运行中', success: '已完成', failed: '失败', interrupted: '已中断' }[job.status],
    job.status === 'success' ? 'green' : job.status === 'running' ? 'blue' : 'orange',
  );
function showLog(id) {
  const job = data.jobs.find((x) => x.id === id) || data.jobs[0];
  if (!job) return;
  dialog('任务详情', `<div id="log" data-id="${esc(job.id)}">${logContent(job)}</div>`);
}
function logContent(job) {
  return `<div class="row wrap">${jobStatus(job)} ${jobTitle(job)}</div><p class="muted">${job.time} ${job.end ? ' → ' + job.end.slice(-8) : ''}</p>
    <pre>${esc((job.log || []).join('\n') || (job.status === 'running' ? '正在启动…' : '本次会话无可用日志'))}</pre>
    <footer>${btn('close', '关闭')}${job.mode === 'growth' && job.status === 'running' ? btn('stopGrowth', '停止采样') : ''}${job.status === 'success' ? (job.kind === 'monitor' ? btn('viewMonitor', job.mode === 'weekly' ? '查看周报' : '查看结果', 'arrow', 'primary', `data-day="${esc(job.day)}" data-mode="${esc(job.mode)}"`) : btn(job.kind === 'mcp' ? 'viewMcp' : 'viewReports', job.kind === 'mcp' ? '查看记录' : '查看日报', 'arrow', 'primary')) : ''}</footer>`;
}
function watchJobs() {
  clearInterval(interval);
  if (!busy()) return;
  interval = setInterval(async () => {
    try {
      data.jobs = await api('jobs');
      const view = $('#log'),
        job = data.jobs.find((j) => j.id === view?.dataset.id);
      if (job) {
        view.innerHTML = logContent(job);
        const log = view.querySelector('pre');
        log.scrollTop = log.scrollHeight;
      }
      if (!busy()) {
        clearInterval(interval);
        const row = data.jobs[0];
        await load(
          row.kind === 'monitor'
            ? row.day
            : row.kind === 'demo' || row.kind === 'mcp' || row.mode === 'enhance'
              ? day
              : '',
        );
        notify(
          row.status === 'success' ? '任务完成' : '任务未完成，请查看运行记录',
          row.status !== 'success',
        );
      }
    } catch {
      clearInterval(interval);
      notify('与本地服务断开，请刷新', true);
    }
  }, 1300);
}
function generate() {
  if (busy()) return showLog();
  dialog(
    '生成日报',
    field(
      '日报类型',
      select(
        'kind',
        {
          creator: labels.creator,
          domestic: labels.domestic,
          general: labels.general,
          demo: labels.demo,
        },
        'creator',
      ),
    ) +
      '<div id="generation"></div>' +
      modalActions('开始运行', 'start', 'play'),
  );
  renderMode();
}
function renderMode() {
  const kind = $('#kind').value;
  $('#generation').innerHTML =
    kind === 'general'
      ? field(
          '采集时段（小时）',
          input('hours', data.settings.general.hours || 24, 'type="number" min="1" max="8760"'),
        )
      : kind === 'demo'
        ? ''
        : field(
            '运行方式',
            select(
              'mode',
              Object.fromEntries(
                ['default', 'refresh', 'reanalyze', ...(kind === 'creator' ? ['overseas'] : [])].map(
                  (k) => [k, modes[k]],
                ),
              ),
              'default',
            ),
          );
  $('#generation').insertAdjacentHTML('beforeend', '<div class="excerpt" id="cost"></div>');
  cost();
}
function cost() {
  const kind = $('#kind').value,
    mode = $('#mode')?.value,
    s = data.settings;
  const count = (a, k) =>
    s[a].sources?.[k]?.[0]?.enabled
      ? a === 'social'
        ? pageCount(s, k)
        : s[a].metered
          ? s[a].keywords.length + s[a].users.length
          : 0
      : 0;
  const pages =
    (mode === 'overseas' ? 0 : count('social', 'douyin') + count('social', 'xiaohongshu')) +
    (kind === 'creator' ? count('overseas', 'twitter') : 0);
  const delivery = s.general.delivery || [];
  const warning =
    kind === 'demo'
      ? '使用本地模拟数据生成国内样例，不调用任何付费接口。'
      : kind === 'general'
        ? `按综合配置采集并调用模型，可能产生费用，更新当天的同语言日报。${delivery.length ? '将按配置投递至 ' + delivery.join('、') : '当前未启用推送。'}`
        : mode === 'reanalyze'
          ? '复用今天的采集缓存，重新调用模型并覆盖对应日报。没有海外缓存时只处理国内数据。不会重新查询 SocialDataX。'
          : (mode === 'default'
              ? '优先复用今天的日报和缓存，缺少数据时才采集。'
              : mode === 'overseas'
                ? '需已有今日国内日报和缓存，将刷新海外数据。'
                : '将重新采集并覆盖今天的对应日报。') +
            `按当前配置，最多查询 ${pages} 页，预计最多 ${pages * 10} 个 SocialDataX 积分，本次预算 ${s.monitor.budget} 积分，模型费用另计。`;
  $('#cost').textContent = warning + (kind === 'creator' ? analysisNotice() : '');
}
let pending;
async function start(payload) {
  const row = await api('run', payload);
  data.jobs.unshift(row);
  render();
  showLog(row.id);
  watchJobs();
}
function showMcp(target) {
  const { step, run } = target.dataset;
  pending = { kind: 'mcp', mode: step, run };
  dialog(
    'MCP · ' + modes[step],
    `<p>${step === 'validate_config' ? '检查本地配置、处理规则与必需环境变量。' : (run ? '在 ' + esc(run) + ' 上执行。重跑已完成的步骤会清除后续结果。' : '将创建新的运行记录。') + '采集或模型分析可能产生费用。'}</p>${modalActions('确认执行', 'execute', 'play')}`,
  );
}
async function persist(area, values) {
  await api('settings', { area, values, revision: data.settings.revision });
  modal.close();
  await load();
  notify(
    area === 'keys'
      ? '密钥已更新'
      : area === 'monitor'
        ? '监控设置已保存，未启动采集'
        : 'users' in values
          ? '名单已保存，下次采集海外数据时生效'
          : '已保存，下次采集或重新分析时生效',
  );
}
async function saveForm(area) {
  const form = $('#s-' + area);
  const value = (k) => form.querySelector(`[name="${k}"]`).value.trim();
  const values = {};
  if (page === 'sources') {
    values.switches = {};
    form
      .querySelectorAll('[data-key]')
      .forEach((el) => (values.switches[el.dataset.key] ??= []).push(el.checked));
  } else if (page === 'keywords') {
    if (area === 'overseas') values.keywords = words(value('twitter'));
    else
      for (const k of ['douyin', 'xiaohongshu']) {
        if (!data.settings.social[k]) continue;
        const keys = words(value(k)),
          images = words(value(k + 'Images'));
        if (images.some((x) => !keys.includes(x))) throw Error('图文关键词必须包含在搜索词中');
        values[k] = { keywords: keys, images, sort: $('#' + k + 'Sort').value };
      }
  } else if (area === 'keys') {
    for (const k of Object.keys(data.settings.keys)) if (value(k)) values[k] = value(k);
    if (!Object.keys(values).length) throw Error('请先填写新密钥');
  } else {
    for (const el of form.querySelectorAll('input')) {
      if (!el.reportValidity()) return;
      if (el.value === '' && el.name === 'threshold') continue;
      if (el.value === '') throw Error('请填写完整设置');
      const v = el.type === 'number' ? Number(el.value) : el.value.trim();
      values[el.name] = ['douyin', 'xiaohongshu'].includes(el.name) ? { limit: v } : v;
    }
  }
  await persist(area, values);
}
// Navigation and delegated UI events.
function searchGlobal() {
  dialog(
    '搜索',
    `<input id="query" placeholder="输入功能、日报、标题或关键词" autocomplete="off"><div id="matches"></div>`,
  );
  $('#query').focus();
  findGlobal('');
}
function findGlobal(q) {
  const nav = Object.entries(titles)
    .filter(([, n]) => match(n, q))
    .map(([k, n]) => `<button class="result" data-nav="${k}">${i(k)}${n}</button>`);
  const future = features
    .flatMap((g) => g[2])
    .filter((n) => match(n, q))
    .map(soon);
  const docs = data.reports
    .filter((r) => match(labels[r.kind] + r.day, q))
    .slice(0, 8)
    .map(reportRow);
  const content = q
    ? items()
        .filter((x) => contentMatch(x, q))
        .slice(0, 12)
        .map((x) => `<button class="result" data-item="${esc(x.id)}">${src(x)} ${esc(x.title)}</button>`)
    : [];
  const available = Object.keys(analysisTabs)
    .filter((k) => match(analysisTabs[k].title, q))
    .map(insightLink);
  $('#matches').innerHTML =
    [...nav, ...available, ...mon.links(q), ...docs, ...future, ...content].join('') || blank();
}
function refreshResults() {
  p = 1;
  $('#results').innerHTML = { library: contentList, reports: reportList, topics: topicList }[page]();
}
document.addEventListener('input', (e) => {
  if (e.target.id === 'find') {
    search = e.target.value;
    refreshResults();
  }
  if (e.target.id === 'query') findGlobal(e.target.value);
  if (e.target.id === 'handles') $('#accountCost').textContent = accountCost();
});
document.addEventListener('change', (e) => {
  const { id, value } = e.target;
  if (id === 'date') load(value).catch(fail);
  if (id === 'split') $('#donut').innerHTML = donut(value === 'selected');
  if (id === 'bucket') $('#plot').innerHTML = plot(Number(value));
  if (id === 'kind') renderMode();
  if (id === 'mode') cost();
  if (id === 'filter') {
    filter = value;
    refreshResults();
  }
  if (id === 'type') {
    type = value;
    refreshResults();
  }
  if (id === 'order') {
    order = value;
    refreshResults();
  }
});
document.addEventListener('mouseover', (e) => {
  const t = e.target.closest('[data-tip]'),
    tip = $('#tooltip');
  if (!tip) return;
  tip.hidden = !t;
  if (t) {
    tip.textContent = t.dataset.tip;
    tip.style.left = Math.min(76, Math.max(24, Number(t.dataset.pos))) + '%';
  }
});
document.addEventListener('keydown', (e) => {
  if (e.target.id === 'archiveQuery' && e.key === 'Enter' && !e.isComposing) searchArchive().catch(fail);
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    searchGlobal();
  }
  if (e.key === 'Escape') document.body.classList.remove('menu');
});
function fail(e) {
  const text = e.message || '操作失败';
  if (modal.open) {
    $('#modal-error').textContent = text;
    $('#modal-error').scrollIntoView({ block: 'nearest' });
  } else notify(text, true);
}
document.addEventListener('click', async (e) => {
  if (e.target === modal && e.clientX !== 0) {
    const r = modal.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
      modal.close();
  }
  const b = e.target.closest('[data-act],[data-nav],[data-report],[data-soon],[data-item],[data-log]');
  if (!b || b.disabled) return;
  const d = b.dataset;
  try {
    if (d.nav) {
      go(d.nav, d.filter || '', d.word || '', d.type || '');
      return;
    }
    if (d.soon) {
      dialog(
        d.soon,
        `<div class="soon">${tile('clock', 'orange')}<h3>尚未实现</h3><p>此功能尚未接入本地管理后台。</p>${btn('close', '知道了', '', 'primary')}</div>`,
      );
      return;
    }
    if (d.report) {
      e.preventDefault();
      return await openReport(d.report);
    }
    if (d.item) return openItem(d.item);
    if (d.log) return showLog(d.log);
    const actions = {
      ...mon.actions(d),
      collapse: () => document.body.classList.toggle(innerWidth <= 820 ? 'menu' : 'mini'),
      close: () => modal.close(),
      generate,
      insight: () => {
        insightTab = d.tab;
        go('insights');
      },
      saveInsight,
      searchArchive,
      readArticle: () => readArticle(d.id),
      enhance,
      runEnhance: () => start({ kind: 'creator', mode: 'enhance', day }),
      refreshX: () => {
        generate();
        $('#mode').value = 'overseas';
        cost();
      },
      search: searchGlobal,
      logs: () => showLog(),
      reload: async () => {
        await load('');
        notify('已重新读取本地文件');
      },
      theme: () => {
        localStorage.setItem('theme', document.body.classList.toggle('night') ? 'night' : 'day');
        b.innerHTML = i(document.body.classList.contains('night') ? 'sun' : 'moon');
      },
      next: () => {
        p++;
        $('#results').innerHTML = contentList();
        scrollTo(0, 0);
      },
      prev: () => {
        p--;
        $('#results').innerHTML = contentList();
        scrollTo(0, 0);
      },
      save: () => saveForm(d.area),
      md: () => download(false),
      html: () => download(true),
      keywords: () => go('keywords'),
      viewMcp: () => go('mcp'),
      viewReports: () => go('reports'),
      start: () =>
        start({
          kind: $('#kind').value,
          mode: $('#mode')?.value || 'default',
          hours: Number(modal.querySelector('input[name=hours]')?.value || 24),
        }),
      mcp: () => showMcp(b),
      execute: () => start(pending),
      stage: () => showStage(d.run, d.stage),
      feed: () =>
        dialog(
          '添加 RSS 订阅',
          field('名称', input('feedName')) +
            field('订阅地址', input('feedURL', '', 'placeholder="https://…"')) +
            modalActions('添加', 'addFeed'),
        ),
      repo: () =>
        dialog(
          '跟踪 GitHub 版本',
          field('仓库', input('repo', '', 'placeholder="owner/repo"')) + modalActions('添加', 'addRepo'),
        ),
      addFeed: () =>
        persist('overseas', {
          feed: { name: $('[name=feedName]').value, url: $('[name=feedURL]').value },
        }),
      addRepo: () => persist('overseas', { repo: $('[name=repo]').value.trim() }),
    };
    if (actions[d.act]) {
      b.disabled = true;
      try {
        await actions[d.act]();
      } finally {
        b.disabled = false;
      }
    }
  } catch (err) {
    fail(err);
  }
});
if (localStorage.getItem('theme') === 'night') document.body.classList.add('night');
window.addEventListener('hashchange', () => go(pageName()));
load().catch((e) => {
  $('#main').innerHTML = blank('无法读取本地数据，请检查服务后刷新页面');
  fail(e);
});
