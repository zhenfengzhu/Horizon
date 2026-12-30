// Analysis and sampling are explicit actions. Rendering only reads local files.
import { icon as i } from './icons.js';
const platforms = ['douyin', 'xiaohongshu'];
const tabs = {
  trend: ['历史趋势分析', '历史趋势', 'chart'],
  cross: ['跨天去重', '跨天去重', 'layers'],
  growth: ['热点增长监控', '热点增长', 'bolt'],
  comments: ['评论区需求分析', '评论需求', 'topics'],
  video: ['视频内容解析', '视频解析', 'play'],
  pages: ['国内平台多页采集', '多页采集', 'sources'],
  douyin: ['抖音博主追踪', '抖音追踪', 'monitor'],
  xiaohongshu: ['小红书博主追踪', '小红书追踪', 'monitor'],
  weekly: ['周报', '周报', 'reports'],
};
export function pageCount(s, k, opt = s.monitor[k]) {
  const cfg = s.social[k];
  if (!s.social.sources?.[k]?.[0]?.enabled) return 0;
  return (
    cfg.keywords.reduce((n, w) => n + (opt.keyword_pages[w] || opt.pages), 0) +
    opt.author_pages * opt.authors.length
  );
}
export function monitoring({
  state,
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
}) {
  const $ = (s) => document.querySelector(s);
  let tab = 'trend',
    uid = '',
    days = '7',
    platform = '',
    query = '',
    prefill = '',
    request = 0;
  const config = () => state().settings.monitor;
  const title = (k) => tabs[k][0];
  const paid = () => ['comments', 'video', 'growth'].includes(tab);
  const link = (k) =>
    `<button class="future" data-act="monitorTab" data-tab="${k}">${title(k)}${i('right', 15)}</button>`;
  const links = (q = '') =>
    Object.keys(tabs)
      .filter((k) => title(k).includes(q.trim()))
      .map(link);
  const itemActions = (x) =>
    platforms.includes(x.platform)
      ? `<div class="row wrap detail-actions">${['comments', 'growth', ...(x.format === 'video' ? ['video'] : []), ...(x.authorId ? [x.platform] : [])].map((k) => btn('monitorTab', title(k), '', '', 'data-tab="' + k + '" data-uid="' + esc(x.id) + '"')).join('')}</div>`
      : '';
  const num = (name, label, value, min, max) =>
    field(label, input(name, value, `type="number" min="${min}" max="${max}" required`));
  const enabled = (p) => state().settings.social.sources?.[p]?.[0]?.enabled;
  const toggle = (key, label) =>
    `<label class="mon-toggle">${label}<input class="switch" name="${key}" type="checkbox" ${config()[key] ? 'checked' : ''}></label>`;
  const entry = (x, extra = '') =>
    `<button class="insight-source" data-item="${esc(x.id)}">${pill(names[x.platform], 'blue')}<strong>${esc(x.title)}</strong><span>${esc(extra)}</span>${i('right', 14)}</button>`;
  const panel = (name, stuff, end = '') => `<section class="panel">${head(name, end)}${stuff}</section>`;
  const save = () => btn('saveMonitor', '保存设置', 'check', 'primary');
  const budget = () => btn('monitorBudget', '每次预算 ' + config().budget + ' 积分', 'edit');
  function render() {
    const view = state();
    const menu = Object.entries(tabs)
      .map(
        ([k, [full, short, icon]]) =>
          `<button title="${full}" data-act="monitorTab" data-tab="${k}" aria-pressed="${k === tab}">${i(icon, 16)}${short}</button>`,
      )
      .join('');
    const bar = `<nav class="insight-tabs" aria-label="分析与监控功能">${menu}</nav>`;
    const working = busy() ? btn('logs', '查看运行中任务', 'sync') : '';
    const status = working
      ? `<div class="row wrap mon-working">${working}${view.jobs[0]?.mode === 'growth' ? btn('stopGrowth', '停止采样') : ''}</div>`
      : '';
    let content = '';
    if (tab === 'pages' || platforms.includes(tab)) content = collection();
    else {
      const target = `<div id="monitorView" aria-live="polite" class="findings">${blank('正在读取本地快照…')}</div>`;
      content =
        tab === 'trend'
          ? trendFilters() + target
          : tab === 'weekly'
            ? target
            : `<div class="insight-layout"><section class="panel mon-config" id="monitorForm">${controls()}</section><div class="findings">${paid() ? runBar() : ''}${target}</div></div>`;
      queueMicrotask(() => refresh().catch(fail));
    }
    return `<div class="insight-workspace monitor-work">${bar}${status}${content}</div>`;
  }
  function trendFilters() {
    return `<div class="row wrap mon-filter">${select('monDays', { 7: '近 7 天', 30: '近 30 天', 90: '近 90 天' }, days)}${select('monPlatform', { '': '五个平台', ...Object.fromEntries([...platforms, 'github', 'rss', 'twitter'].map((k) => [k, names[k]])) }, platform)}${input('monQuery', query, 'id="monQuery" maxlength="80" placeholder="筛选标题、摘要或关键词" aria-label="搜索趋势"')}${btn('filterMonitor', '筛选', 'search')}${budget()}</div>`;
  }
  function plot(series) {
    const max = Math.max(4, ...series.map((x) => x.total)),
      unit = 10 ** Math.floor(Math.log10(max / 4)),
      ceiling = Math.ceil(max / (4 * unit)) * 4 * unit;
    const xx = (n) => 52 + (684 * n) / (series.length - 1),
      yy = (n) => 186 - (158 * n) / ceiling;
    let svg = Array.from(
      { length: 5 },
      (_, n) =>
        `<path d="M52 ${yy((n * ceiling) / 4)}H736" stroke="var(--line)" stroke-dasharray="4 4"/><text x="40" y="${yy((n * ceiling) / 4) + 4}" text-anchor="end">${(n * ceiling) / 4}</text>`,
    ).join('');
    for (let j = 0; j < 7; j++) {
      const k = Math.round((j * (series.length - 1)) / 6);
      svg += `<text x="${xx(k)}" y="212" text-anchor="middle">${series[k].day.slice(5)}</text>`;
    }
    for (const [key, color] of [
      ['total', '#6179ea'],
      ['selected', '#f5763e'],
    ]) {
      series.forEach((x, n) => {
        if (x[key] === null) return;
        const prev = series[n - 1];
        if (prev?.[key] != null)
          svg += `<path d="M${xx(n - 1)} ${yy(prev[key])} L${xx(n)} ${yy(x[key])}" stroke="${color}" stroke-width="2.5" fill="none"/>`;
        svg += `<circle cx="${xx(n)}" cy="${yy(x[key])}" r="${series.length > 30 ? 3 : 5}" fill="${color}" stroke="var(--card)" stroke-width="1.3"><title>${x.day} · 采集 ${x.total} · 入选 ${x.selected}</title></circle>`;
      });
    }
    return `<div class="mon-plot"><svg viewBox="0 0 774 225" role="img" aria-label="每日采集与入选数量">${svg}</svg></div>`;
  }
  function trend(r) {
    const total = r.series.reduce((n, s) => n + s.total, 0),
      selected = r.series.reduce((n, s) => n + s.selected, 0);
    const stats = [
      ['有快照的日期', r.available + ' / ' + days + ' 天'],
      ['累计采集', total],
      ['累计入选', selected],
      ['入选作品去重后', r.unique],
    ];
    const range = r.series[0].day + ' 至 ' + state().day;
    const lines = `<div class="mon-stats">${stats.map(([k, v]) => `<div><small>${k}</small><b>${v}</b></div>`).join('')}</div>${plot(r.series)}<small>${range} · 缺少快照的日期留空。${r.available < 2 ? '至少两个采集日才能比较变化。' : '悬停在数据点查看当日数量。'}</small>`;
    const bars = (list) =>
      list
        .map(
          ({ name, count }) =>
            `<div class="mon-bar"><span>${esc(name)}</span><progress value="${count}" max="${list[0].count || 1}"></progress><b>${count}</b></div>`,
        )
        .join('') || blank('暂无入选记录');
    const ranks = Object.entries(r.platforms)
      .map(([k, count]) => ({ name: names[k], count }))
      .sort((a, b) => b.count - a.count);
    const best = r.best
      .map(
        (x) =>
          `<a class="insight-source" ${x.url ? 'href="' + esc(x.url) + '" target="_blank" rel="noopener noreferrer"' : ''}>${pill(names[x.platform], 'blue')}<strong>${esc(x.title)}</strong><span>${x.day} · ${x.score} 分</span></a>`,
      )
      .join('');
    return (
      panel(
        '每日变化',
        lines,
        `<div class="row">${pill('采集', 'blue')}${pill('入选', 'orange')}</div>`,
      ) +
      `<div class="mon-grid">${panel('各平台入选数', bars(ranks))}${panel('入选关键词', bars(r.keywords.slice(0, 8)))}</div>` +
      panel('高分内容', best || blank())
    );
  }
  function controls() {
    const o = config(),
      n = (k, label, lo, hi) => num(k, label, o[k], lo, hi);
    const options = {
      cross:
        toggle('cross_day', '启用跨天去重') +
        n('window', '回看天数（1–90）', 1, 90) +
        n('similarity', '标题相似度阈值（60–100%）', 60, 100),
      comments: n('comments_pages', '每条作品的评论页数（1–10）', 1, 10),
      video: n('max_minutes', '单条视频时长上限（1–90 分钟）', 1, 90),
      growth: n('rounds', '采样轮数（1–12）', 1, 12) + n('interval', '轮次间隔（1–1440 分钟）', 1, 1440),
    };
    const desc = {
      cross:
        '用作品 ID、链接和相似标题对照此前入选内容。保留有版本更新的作品。保存后，下次生成或深度分析五平台日报时生效。',
      video:
        '先查详情，每条 10 积分。时长未知或超过上限时跳过转写。口播转写每分钟 10 积分，不足一分钟按一分钟计，不解析画面。',
      comments:
        '每页 10 积分。每条作品最多分析 120 条评论，引用样本说明需求。相同日期、作品及页数复用缓存。',
      growth:
        '每条每轮 10 积分。对比最近两次采样共有的互动指标。多轮采样期间请保持后台运行，其他任务需要等待。',
    };
    return (
      head(title(tab)) +
      `<p>${desc[tab]}</p>` +
      (paid() ? toggle(tab + '_enabled', '允许手动运行') : '') +
      options[tab] +
      (paid()
        ? n('batch', '批量条数上限（1–20）', 1, 20) +
          n('min_score', '批量最低评分（0–10）', 0, 10) +
          '<small>三个付费分析任务共用批量设置。单条分析不限分数。</small>'
        : '') +
      save() +
      (paid() ? budget() : '')
    );
  }
  function pool() {
    return state()
      .items.filter((x) => platforms.includes(x.platform) && (tab !== 'video' || x.format === 'video'))
      .sort((a, b) => b.score - a.score);
  }
  function runBar() {
    const rows = pool(),
      on = config()[tab + '_enabled'];
    if (!rows.some((x) => x.id === uid)) uid = '';
    const opts = {
      '': '批量分析 · 按入选作品评分排序',
      ...Object.fromEntries(
        rows.map((x) => [x.id, names[x.platform] + ' · ' + (x.score ?? '—') + ' 分 · ' + x.title]),
      ),
    };
    return `<div class="insight-run mon-target"><div><b>${state().day} · ${rows.length} 条可选作品</b><small>${on ? '使用已保存的设置。运行前可查看预计用量。' : '手动任务已关闭，启用并保存后可运行。'}</small></div>${select('monTarget', opts, uid)}${btn('quoteMonitor', '查看用量并运行', 'play', 'primary', !on || busy() || !rows.length ? 'disabled' : '')}</div>`;
  }
  function results(r) {
    if (tab === 'trend') return trend(r);
    if (tab === 'weekly') {
      const reports = state().reports.filter((x) => x.kind === 'weekly');
      return (
        panel(
          '五平台周报',
          `<p>${r.series[0].day} 至 ${state().day}，已有 ${r.available} / 7 天快照。汇总入选内容、平台与关键词、跨平台选题、互动增长和评论需求。缺少的日期标为未采集。</p>
       <div class="row wrap">${btn('quoteMonitor', reports.some((x) => x.day === state().day) ? '重新生成周报' : '生成周报', 'reports', 'primary', busy() || !r.available ? 'disabled' : '')}${pill('仅使用本地缓存')}</div>`,
        ) + panel('历史周报', reports.map(reportRow).join('') || blank('还没有周报'))
      );
    }
    if (tab === 'cross') {
      const hits = r.repeats.map((x) => {
        const row = state().items.find((v) => v.id === x.id);
        return `<div class="mon-result">${entry(row, x.hide ? '折叠' : '保留')}<small>${x.day} · ${x.reason} · ${x.score}%　${esc(x.prior)}</small></div>`;
      });
      return (
        panel(
          '本期去重预览',
          hits.join('') ||
            blank(config().cross_day ? '未发现重复，或此前没有可比较的入选快照' : '跨天去重已关闭'),
          pill(hits.length + ' 条', 'blue'),
        ) +
        (state().canEnhance
          ? `<div class="insight-run"><span>使用已保存的规则更新五平台日报</span>${btn('enhance', '缓存深度分析', 'spark')}</div>`
          : '')
      );
    }
    const rows = pool().filter((x) => !uid || uid === x.id);
    if (tab === 'growth') {
      const metrics = {
        like_count: '赞',
        collect_count: '收藏',
        comment_count: '评论',
        share_count: '转发',
      };
      const ranked = r.growth
        .filter((g) => !uid || g.id === uid)
        .map(
          (g) =>
            `<div class="mon-result">${entry(g, (g.per_hour > 0 ? '+' : '') + g.per_hour + ' 次 / 小时')}<small>${stamp(g.start)} → ${stamp(g.end)} · ${g.observations} 次记录</small><p>${Object.entries(
              g.delta,
            )
              .map(
                ([k, v]) =>
                  metrics[k] +
                  ' ' +
                  (v > 0 ? '+' : '') +
                  v +
                  (g.rates[k] === null ? '' : '（' + g.rates[k] + '%）'),
              )
              .join('　')}</p></div>`,
        )
        .join('');
      return (
        panel(
          '互动增长排行',
          ranked || blank('需要同一作品两次有效记录。首次采集的互动数可作为基准。'),
          pill('近 7 天', 'gray'),
        ) +
        panel(
          '可采样作品',
          rows
            .slice(0, 8)
            .map((x) => entry(x, (x.metrics.like_count ?? '—') + ' 赞'))
            .join('') || blank(),
        )
      );
    }
    const cards = rows
      .map((x) => {
        const result = r.results[x.id]?.[tab];
        if (!result) return '';
        let body;
        if (tab === 'comments')
          body =
            `<small>有效样本 ${result.samples} 条 · ${result.needs.length} 项需求</small>` +
            result.needs
              .map(
                (v) =>
                  `<details><summary>${esc(v.need)} · ${v.count} 条</summary><p>选题　${esc(v.idea)}</p>${v.evidence.map((t) => `<small>“${esc(t)}”</small>`).join('')}</details>`,
              )
              .join('');
        else
          body = result.summary
            ? `<p>${esc(result.summary)}</p>${result.steps.length ? '<b>操作步骤</b><ol>' + result.steps.map((t) => '<li>' + esc(t) + '</li>').join('') + '</ol>' : ''}<p>延伸选题　${result.ideas.map(esc).join('、')}</p><details><summary>查看口播转写</summary><p>${esc(result.transcript)}</p></details>`
            : `<small>${esc(result.error || '再次运行可继续查询转写或完成内容分析。')}</small>`;
        return `<div class="mon-result">${entry(x)}${body}</div>`;
      })
      .join('');
    return panel('分析结果', cards || blank('暂无本地分析结果。选择单条作品或批量运行后，在这里查看。'));
  }
  async function refresh() {
    const target = $('#monitorView'),
      id = ++request;
    if (!target) return;
    const p = new URLSearchParams({
      day: state().day,
      days: tab === 'trend' ? days : '7',
      ...(tab === 'trend' ? { platform, q: query } : {}),
    });
    try {
      const r = await api('monitor?' + p);
      if (id === request && target.isConnected) target.innerHTML = results(r);
    } catch (e) {
      if (id === request && target.isConnected) target.innerHTML = blank(esc(e.message));
    }
  }

  function collection() {
    const opt = config(),
      pages = tab === 'pages';
    const values = pages
      ? platforms
          .map((p) => {
            const s = opt[p],
              words = state().settings.social[p].keywords;
            return panel(
              names[p],
              num(p + '_pages', '每个关键词默认页数（1–10）', s.pages, 1, 10) +
                num(p + '_cap', '每次最多保留作品数（0 为不限）', s.max_items, 0, 2000) +
                `<details open><summary>单独指定页数 · 留空沿用默认</summary><div class="mon-words">${words.map((w, n) => field(esc(w), input(p + '_k' + n, s.keyword_pages[w] ?? '', 'type="number" min="1" max="10" placeholder="默认"'))).join('')}</div></details>`,
              pill(enabled(p) ? '已启用' : '平台已关闭', enabled(p) ? 'green' : 'gray'),
            );
          })
          .join('')
      : null;
    let fields;
    if (pages) fields = `<div class="mon-grid">${values}</div>`;
    else {
      const conf = opt[tab],
        authors = [...new Set([...conf.authors, ...(prefill ? [prefill] : [])])];
      const tracked = state().items.filter((x) => x.platform === tab && x.tracked);
      fields = `<div class="mon-grid">${panel(title(tab), `<p>每行一个${tab === 'douyin' ? ' sec_user_id' : '用户 ID'} 或完整 HTTPS 主页地址，最多 50 位。保存后下次采集生效，清空名单即可停止追踪。</p>${field('博主名单', `<textarea rows="7" name="authors" placeholder="${tab === 'douyin' ? 'https://www.douyin.com/user/…' : 'https://www.xiaohongshu.com/user/profile/…'}">${esc(authors.join('\n'))}</textarea>`)}${num('author_pages', '每位博主的作品页数（1–10）', conf.author_pages, 1, 10)}`, pill(enabled(tab) ? '平台已启用' : '请先启用平台', enabled(tab) ? 'green' : 'gray'))}
       ${panel('当日命中的作品', tracked.map((x) => entry(x, x.author || x.tracked)).join('') || blank('该日缓存没有追踪到的作品'), pill(tracked.length + ' 条', 'blue'))}</div>`;
    }
    return `<div id="monitorForm" class="findings"><div class="insight-run"><div><b id="estimate"></b><small>关键词与博主命中同一作品时合并。达到作品上限或没有下一页时停止。保存不会启动采集。</small></div><div class="row wrap">${budget()}${save()}</div></div>${fields}<div class="row wrap"><button class="btn" data-nav="keywords">关键词与排序</button><button class="btn" data-nav="sources">信息源开关</button>${btn('generate', '使用已保存设置生成日报', 'play')}</div></div>`;
  }
  function values() {
    const f = $('#monitorForm');
    const val = (name) => f.querySelector('[name="' + name + '"]').value;
    if (tab === 'pages')
      return Object.fromEntries(
        platforms.map((p) => [
          p,
          {
            ...config()[p],
            pages: +val(p + '_pages'),
            max_items: +val(p + '_cap'),
            keyword_pages: Object.fromEntries(
              state()
                .settings.social[p].keywords.map((w, n) => [w, +val(p + '_k' + n)])
                .filter(([, v]) => v),
            ),
          },
        ]),
      );
    if (platforms.includes(tab))
      return {
        [tab]: {
          ...config()[tab],
          authors: [
            ...new Set(
              val('authors')
                .split(/[\s,，]+/)
                .filter(Boolean),
            ),
          ],
          author_pages: +val('author_pages'),
        },
      };
    return Object.fromEntries(
      [...f.querySelectorAll('[name]')].map((el) => [
        el.name,
        el.type === 'checkbox' ? el.checked : +el.value,
      ]),
    );
  }
  function estimate() {
    if (!$('#estimate')) return;
    const s = state().settings,
      opts = { ...config(), ...values() };
    const n = platforms.reduce((a, k) => a + pageCount(s, k, opts[k]), 0);
    const x =
      s.overseas.sources?.twitter?.[0]?.enabled && s.overseas.metered
        ? s.overseas.keywords.length + s.overseas.users.length
        : 0;
    const total = 10 * (n + x);
    $('#estimate').textContent =
      `国内最多 ${n} 页 · 含 X 的五平台刷新最多 ${total} 积分${total > opts.budget ? '，已超过预算' : ''}`;
  }
  function navigate(k, id = '') {
    tab = k;
    uid = id;
    prefill = platforms.includes(tab) ? state().items.find((x) => x.id === id)?.authorId || '' : '';
    go('monitor');
  }
  async function quote() {
    if (busy()) return;
    const currentUid = uid;
    const mode = tab,
      day = state().day;
    const plan = await api('quote?' + new URLSearchParams({ day, mode, uid }));
    if (mode !== tab || day !== state().day || uid !== currentUid || !$('.monitor-work')) return;
    const free = mode === 'weekly',
      ai = ['comments', 'video'].includes(mode);
    const rows = plan.items.map((x) => `<li>${names[x.platform]} · ${esc(x.title)}</li>`).join('');
    const note = free
      ? '只读取本地文件。若已有相同截止日期的周报，将更新该周报。'
      : `预计最多 ${plan.cost} 个 SocialDataX 积分，本次预算 ${config().budget}。${ai ? '优先复用已有分析。如需模型分析，将发送过滤过常见联系方式的评论或转写文本，模型费用另计。' : '从现在开始查询最新互动数据，共 ' + config().rounds + ' 轮，每轮都会查询平台。'}`;
    dialog(
      title(mode),
      `<p>${day} · ${note}</p>${rows ? '<ol>' + rows + '</ol>' : ''}<footer>${btn('close', '取消')}${btn('runMonitor', '确认运行', 'play', 'primary', `data-mode="${mode}" data-day="${day}" data-uid="${esc(uid)}" data-revision="${esc(state().settings.revision)}" data-cost="${plan.cost}"`)}</footer>`,
    );
  }
  function filter() {
    days = $('#monDays').value;
    platform = $('#monPlatform').value;
    query = $('#monQuery').value;
    return refresh();
  }
  document.addEventListener('input', (e) => {
    if (e.target.closest('#monitorForm')) estimate();
  });
  document.addEventListener('change', (e) => {
    if (e.target.id === 'monTarget') {
      uid = e.target.value;
      refresh().catch(fail);
    }
    if (['monDays', 'monPlatform'].includes(e.target.id)) filter().catch(fail);
  });
  document.addEventListener('keydown', (e) => {
    if (e.target.id === 'monQuery' && e.key === 'Enter') filter().catch(fail);
  });
  const actions = (d) => ({
    monitorTab: () => navigate(d.tab, d.uid),
    saveMonitor: async () => {
      if ([...$('#monitorForm').querySelectorAll('[name]')].every((x) => x.reportValidity())) {
        const v = values();
        prefill = '';
        await persist('monitor', v);
      }
    },
    monitorBudget: () =>
      dialog(
        'SocialDataX 任务预算',
        `<p>适用于五平台、国内日报刷新和单次监控任务。0 表示禁止消耗积分。仅限制 SocialDataX，模型调用另计。</p>${num('budget', '每次任务上限（积分）', config().budget, 0, 100000)}${modalActions('保存预算', 'saveBudget')}`,
      ),
    saveBudget: () => {
      const b = $('#modal [name=budget]');
      if (b.reportValidity()) return persist('monitor', { budget: +b.value });
    },
    filterMonitor: filter,
    quoteMonitor: quote,
    runMonitor: () =>
      start({
        kind: 'monitor',
        day: d.day,
        mode: d.mode,
        uid: d.uid,
        revision: d.revision,
        cost: +d.cost,
      }),
    stopGrowth: async () => {
      await api('stop', {});
      notify('已请求停止，当前查询完成后退出');
    },
    viewMonitor: async () => {
      if (d.mode === 'weekly') return openReport('weekly/' + d.day);
      if (d.day !== state().day) await load(d.day);
      navigate(d.mode);
    },
  });
  return {
    render: () => {
      const html = render();
      queueMicrotask(estimate);
      return html;
    },
    actions,
    links,
    itemActions,
  };
}
