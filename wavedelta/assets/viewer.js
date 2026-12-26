'use strict'
const $ = (id) => document.getElementById(id)
const add = (tag, text = '', cls = '') => {
  const el = document.createElement(tag)
  el.textContent = text
  el.className = cls
  return el
}
const set = (id, t) => ($(id).textContent = t)
const labels = {
  value: '数值不同',
  missing: '缺少事务',
  extra: '多出事务',
  key: '键不一致',
  equal: '一致',
}
const colors = {
  value: '#ef6672',
  missing: '#f1af48',
  extra: '#7671df',
  key: '#519998',
  equal: '#c6d0e1',
}
let doc, issues, at, field
const badge = (s) => add('span', labels[s], 'badge ' + s)
const number = (x) => String(x).padStart(2, '0')
function fmt(bits, radix = $('radix').value) {
  if (!bits) return '—'
  if (radix === 'bin' || /[xz]/.test(bits)) return bits
  const n = BigInt('0b' + bits)
  if (radix === 'hex')
    return (
      '0x' +
      n
        .toString(16)
        .toUpperCase()
        .padStart(Math.ceil(bits.length / 4), '0')
    )
  return (radix === 'sdec' ? BigInt.asIntN(bits.length, n) : n).toString()
}
function time(x) {
  if (!x) return '—'
  const n = BigInt(x.fs)
  for (const [unit, scale] of [
    ['ms', 1000000000000n],
    ['µs', 1000000000n],
    ['ns', 1000000n],
    ['ps', 1000n],
    ['fs', 1n],
  ]) {
    if (n >= scale && n % scale === 0n) return n / scale + ' ' + unit
  }
  return '0 fs'
}
function key(row) {
  if (!row) return '—'
  if (!row.key.length) return '事务 ' + row.n
  return row.key.map((v, i) => doc.policy.key[i] + ' ' + fmt(v, 'hex')).join(' · ')
}
function validate(r) {
  const valid = (ok) => {
    if (!ok) throw Error('只支持 WaveDelta 生成的 wavedelta/1 JSON。')
  }
  const nat = (n) => Number.isSafeInteger(n) && n >= 0
  const obj = (v) => v && typeof v === 'object' && !Array.isArray(v)
  const bitstr = (v) => typeof v === 'string' && /^[01xz]{1,4096}$/.test(v)
  valid(
    r?.format === 'wavedelta/1' &&
      obj(r.widths) &&
      obj(r.signals) &&
      Array.isArray(r.rows) &&
      r.rows.length <= 20000,
  )
  valid(
    nat(r.total) &&
      r.total > 0 &&
      nat(r.differences) &&
      r.differences <= r.total &&
      nat(r.omitted) &&
      obj(r.counts),
  )
  valid(
    Array.isArray(r.sides) &&
      r.sides.length === 2 &&
      r.sides.every((s) => typeof s.file === 'string' && nat(s.accepted) && nat(s.skipped)),
  )
  valid(obj(r.policy) && obj(r.policy.when) && Array.isArray(r.policy.key) && obj(r.alignment))
  valid(
    nat(r.context) &&
      r.context <= 50 &&
      ['rising', 'falling'].includes(r.policy.edge) &&
      ['pre', 'post'].includes(r.policy.sample) &&
      ['strict', 'literal', 'ref-wildcard'].includes(r.policy.unknown),
  )
  valid(
    Object.keys(labels).every((k) => nat(r.counts[k])) &&
      Object.keys(labels).reduce((sum, k) => sum + r.counts[k], 0) === r.total &&
      r.total - r.counts.equal === r.differences,
  )
  valid(
    r.policy.key.every((k) => typeof k === 'string' && k.length <= 48) && r.policy.key.length <= 64,
  )
  valid(Object.values(r.policy.when).every((v) => v === '0' || v === '1'))
  valid(
    r.rows.every(
      (row) =>
        typeof row.status === 'string' &&
        (row.status === 'missing'
          ? row.a && row.b === null
          : row.status === 'extra'
            ? row.b && row.a === null
            : row.a && row.b),
    ),
  )
  const names = Object.keys(r.widths)
  valid(names.length > 0 && names.length <= 64)
  for (const n of names)
    valid(
      /^[A-Za-z]\w{0,47}$/.test(n) &&
        nat(r.widths[n]) &&
        r.widths[n] > 0 &&
        r.widths[n] <= 4096 &&
        nat(r.signals[n]?.count),
    )
  let last = 0
  for (const row of r.rows) {
    valid(
      nat(row.index) &&
        row.index > last &&
        row.index <= r.total &&
        Object.hasOwn(labels, row.status) &&
        obj(row.diff),
    )
    last = row.index
    valid(row.a || row.b)
    for (const k of ['a', 'b']) {
      const v = row[k]
      if (v === null) continue
      valid(
        nat(v.n) &&
          nat(v.cycle) &&
          typeof v.fs === 'string' &&
          /^\d{1,100}$/.test(v.fs) &&
          Array.isArray(v.key) &&
          v.key.every(bitstr) &&
          v.key.length === r.policy.key.length,
      )
      for (const n of names) valid(bitstr(v.values[n]) && v.values[n].length === r.widths[n])
    }
    for (const [name, arr] of Object.entries(row.diff))
      valid(
        names.includes(name) &&
          Array.isArray(arr) &&
          arr.every((i) => nat(i) && i < r.widths[name]),
      )
  }
  const diff = r.rows.filter((row) => row.status !== 'equal')
  valid((r.first === null && r.differences === 0) || (r.first === diff[0]?.index && nat(r.first)))
  valid(diff.length + r.omitted === r.differences)
}
function openReport(report) {
  validate(report)
  doc = report
  issues = doc.rows.filter((r) => r.status !== 'equal')
  const p = doc.policy
  const warnings = []
  if (doc.alignment.ignored_bits)
    warnings.push('忽略了 ' + doc.alignment.ignored_bits + ' 个参考侧未知位')
  if (doc.alignment.ties) warnings.push('存在 ' + doc.alignment.ties + ' 次同等距离的匹配')
  if (doc.omitted) warnings.push('完整统计另有 ' + doc.omitted + ' 处差异未收录详情')
  $('notes').hidden = !warnings.length
  set('notes', warnings.join('。'))
  set('eyebrow', 'WAVE COMPARISON   /   ' + p.edge.toUpperCase() + '  ·  ' + p.sample.toUpperCase())
  set('headline', doc.first ? '首个差异在第 ' + doc.first + ' 行' : '本次对比通过')
  set(
    'subtitle',
    doc.sides.map((s) => s.file + '  ·  ' + s.accepted + ' 笔').join('   /   ') +
      '  ·  ' +
      (p.key.length ? '按 ' + p.key.join(' + ') + ' 对齐' : '按采样顺序对齐'),
  )
  $('stats').replaceChildren()
  for (const [n, t] of [
    [doc.total, '对齐行'],
    [doc.differences, '差异'],
    [doc.counts.missing, '漏项'],
    [doc.counts.extra, '多项'],
  ]) {
    const info = add('div', t)
    info.prepend(add('b', n))
    $('stats').append(info)
  }
  set('caption', '已收录 ' + doc.rows.length + ' / ' + doc.total + ' 行')
  const policy = $('policy')
  policy.replaceChildren(
    add(
      'p',
      '采样 ' +
        p.edge +
        ' / ' +
        p.sample +
        ' · 门控 ' +
        (Object.entries(p.when)
          .map(([k, v]) => k + '=' + v)
          .join(' 且 ') || '无') +
        ' · 未知值规则 ' +
        p.unknown +
        ' · 向前查找 ' +
        p.window +
        ' 笔。',
    ),
    add(
      'p',
      doc.sides
        .map(
          (s, i) =>
            (i ? 'B ' : 'A ') +
            s.file +
            '，时标 ' +
            s.scale_fs +
            ' fs，检查 ' +
            s.edges +
            ' 个时钟沿，跳过 ' +
            s.skipped +
            ' 个。',
        )
        .join(' '),
    ),
    add(
      'p',
      '比较 ' +
        doc.alignment.compared_bits +
        ' 位，忽略 ' +
        doc.alignment.ignored_bits +
        ' 位。等距锚点 ' +
        doc.alignment.ties +
        ' 次，未找到锚点 ' +
        doc.alignment.no_anchor +
        ' 次。未收录的差异 ' +
        doc.omitted +
        ' 处。',
    ),
    add(
      'p',
      Object.entries(doc.signals)
        .map(([name, s]) => name + ' 有 ' + s.count + ' 处数值差异')
        .join('，') + '。有重复键时对齐可能不唯一。',
    ),
  )
  $('field').replaceChildren()
  for (const [name, width] of Object.entries(doc.widths)) {
    const option = add('option', name + ' · ' + width + ' bit')
    option.value = name
    $('field').append(option)
  }
  const list = $('list')
  list.replaceChildren()
  if (!issues.length) list.append(add('div', '所有已比较的事务均一致。', 'empty'))
  for (const item of issues) {
    const button = add('button', '', 'issue')
    button.dataset.row = item.index
    const label = add('div')
    const signal = Object.keys(item.diff).join(', ')
    label.append(add('strong', signal || labels[item.status]), add('small', key(item.a || item.b)))
    button.append(add('span', '#' + number(item.index), 'no'), label, badge(item.status))
    button.onclick = () => choose(item)
    list.append(button)
  }
  if (doc.omitted)
    list.append(
      add('div', doc.omitted + ' 处差异未收录。提高 --limit 重新生成，或缩小信号集。', 'empty'),
    )
  $('error').hidden = true
  choose(issues[0] || doc.rows.at(-1))
}
function choose(item) {
  at = item
  const name = at && Object.keys(at.diff)[0]
  if (name) $('field').value = name
  for (const b of $('list').children)
    b.classList.toggle('active', Number(b.dataset.row) === at?.index)
  $('prev').disabled = !issues.some((r) => r.index < at?.index)
  $('next').disabled = !issues.some((r) => r.index > at?.index)
  $('inspector').hidden = !at
  document.querySelector('.context').hidden = !at
  draw()
  if (at) renderPair()
}
function draw() {
  if (!doc) return
  const c = $('timeline'),
    g = c.getContext('2d'),
    w = c.clientWidth,
    h = c.clientHeight,
    d = devicePixelRatio || 1
  c.width = w * d
  c.height = h * d
  g.scale(d, d)
  const width = w / doc.total,
    cell = Math.max(1, width - Math.min(width * 0.16, 5))
  g.fillStyle = '#f1f3f7'
  g.fillRect(0, 15, w, 17)
  for (const r of [...doc.rows.filter((r) => r.status === 'equal'), ...issues]) {
    const issue = r.status !== 'equal'
    g.fillStyle = colors[r.status]
    const x = (r.index - 0.5) * width
    g.beginPath()
    g.roundRect(
      x - cell / 2,
      issue ? 8 : 12,
      issue ? Math.max(3, cell) : cell,
      issue ? 27 : 21,
      Math.min(cell / 2, 3),
    )
    g.fill()
    if (
      width >= 32 ||
      (width > 11 && (r.index === 1 || r.index % 5 === 0 || r.index === at?.index))
    ) {
      g.fillStyle = '#727889'
      g.textAlign = 'center'
      g.font = '11px Consolas,monospace'
      g.fillText(r.index, x, 50)
    }
  }
  if (at) {
    const x = (at.index - 0.5) * width
    g.fillStyle = '#292542'
    g.beginPath()
    g.moveTo(x - 5, 0)
    g.lineTo(x + 5, 0)
    g.lineTo(x, 6)
    g.fill()
  }
}
function renderPair() {
  if (!at) return
  field = $('field').value
  const before = at.a,
    after = at.b
  const changed = at.diff[field] || []
  const bad = new Set(changed)
  set('rowtitle', '第 ' + at.index + ' 行')
  $('kind').replaceChildren(badge(at.status))
  set('identity', at.status === 'key' ? key(before) + ' → ' + key(after) : key(before || after))
  const cards = $('sides')
  cards.replaceChildren()
  for (const [i, v] of [before, after].entries()) {
    const block = add('div', '', 'side')
    const head = add('div', '', 'line')
    head.append(add('b', i ? 'B · 待测' : 'A · 参考'), add('span', doc.sides[i].file))
    block.append(
      head,
      add('div', fmt(v?.values[field]), 'reading'),
      add('p', v ? '#' + v.n + '  /  ' + time(v) + '  /  edge ' + v.cycle : '此处无对应事务'),
    )
    cards.append(block)
  }
  const width = doc.widths[field]
  set(
    'bitnote',
    before && after && at.status !== 'key'
      ? changed.length + ' / ' + width + ' 位不同'
      : '无可比值',
  )
  const grid = $('bits')
  grid.replaceChildren()
  grid.style.setProperty('--width', width)
  grid.append(add('span', 'BIT'))
  for (let i = width - 1; i >= 0; i--) grid.append(add('span', i))
  for (const [i, v] of [before, after].entries()) {
    grid.append(add('i', i ? 'B' : 'A', 'sideLabel'))
    for (let j = 0; j < width; j++) {
      const skipped =
        doc.policy.unknown === 'ref-wildcard' && /[xz]/.test(before?.values[field][j] || '')
      grid.append(
        add(
          'i',
          v?.values[field][j] ?? '–',
          bad.has(width - 1 - j) ? 'bad' : skipped ? 'skipped' : '',
        ),
      )
    }
  }
  const reason = {
    value: changed.length
      ? field + ' 的位 ' + changed.join('、') + ' 未通过比较。位 0 为最右位。'
      : '此信号一致。请检查 ' + Object.keys(at.diff).join('、') + '。',
    missing: '待测侧没有匹配到这笔事务。请检查 valid、ready 和事务键的变化。',
    extra: '待测侧多出一笔事务。重复发送、排序变化或参考侧缺失都可能造成这种情况。',
    key: '两个键不同，未对载荷逐位计分。检查事务顺序、重复键和查找窗口。',
    equal: '两个采样点的已比较字段一致。',
  }[at.status]
  set('reason', reason)
  const tr = add('tr')
  for (const n of [
    '行号',
    '键 / 事务',
    '参考时间',
    '待测时间',
    'A · ' + field,
    'B · ' + field,
    '判定',
  ])
    tr.append(add('th', n))
  $('header').replaceChildren(tr)
  $('rows').replaceChildren()
  const around = doc.rows
    .filter((r) => Math.abs(r.index - at.index) <= doc.context && r.index > 0)
    .slice(0, 101)
  set('interval', '左右各 ' + doc.context + ' 行内已收录的记录')
  for (const r of around) {
    const line = add('tr', '', '' + (r.index === at.index ? 'active' : ''))
    const no = add('td')
    no.append(add('button', r.index, 'link'))
    line.append(no)
    for (const v of [
      key(r.a || r.b),
      time(r.a),
      time(r.b),
      fmt(r.a?.values[field]),
      fmt(r.b?.values[field]),
    ]) {
      const cell = add('td', v)
      cell.title = v
      line.append(cell)
    }
    const status = add('td')
    status.append(badge(r.status))
    line.append(status)
    line.onclick = () => choose(r)
    $('rows').append(line)
  }
  $('export').onclick = () => {
    const a = add('a')
    a.download = 'wavedelta-' + at.index + '.json'
    const excerpt = {
      format: 'wavedelta-excerpt/1',
      sides: doc.sides,
      policy: doc.policy,
      focus: at.index,
      rows: around,
    }
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(excerpt, null, 2)], { type: 'application/json' }),
    )
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 30000)
  }
}
function jump(dir) {
  const target =
    dir > 0
      ? issues.find((r) => r.index > at?.index)
      : [...issues].reverse().find((r) => r.index < at?.index)
  if (target) {
    choose(target)
    $('list').querySelector('.active')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }
}
$('timeline').onclick = (e) => {
  const n = 1 + Math.floor((e.offsetX * doc.total) / e.currentTarget.clientWidth)
  const hit = doc.rows.find((r) => r.index === n)
  if (hit) choose(hit)
  else if (doc.rows.length && doc.total > e.currentTarget.clientWidth)
    choose(
      doc.rows.reduce((best, r) => (Math.abs(best.index - n) < Math.abs(r.index - n) ? best : r)),
    )
}
$('prev').onclick = () => jump(-1)
$('next').onclick = () => jump(1)
document.addEventListener('keydown', (e) => {
  if ($('help').open || e.target.closest('input,select')) return
  if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
    e.preventDefault()
    jump(e.key === 'ArrowUp' ? -1 : 1)
  }
})
$('field').onchange = renderPair
$('radix').onchange = renderPair
$('how').onclick = () => $('help').showModal()
$('load').onclick = () => $('file').click()
$('file').onchange = async (e) => {
  const file = e.target.files[0]
  e.target.value = ''
  if (!file) return
  try {
    if (file.size > 32000000) throw Error('报告超过 32 MB，请调整 --limit 和 --context。')
    openReport(JSON.parse(await file.text()))
  } catch (error) {
    set('error', '无法载入 · ' + error.message)
    $('error').hidden = false
  }
}
window.addEventListener('resize', draw)
openReport(JSON.parse($('report').textContent))
