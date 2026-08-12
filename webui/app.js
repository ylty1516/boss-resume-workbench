const DEFAULT_GREETING =
  '您好，我是园区书味苑培训的，目前在招聘教师，看你的简历蛮符合的，方便发份详细的简历过来吗？';
const DEFAULT_GREETING_2 = '';

const state = {
  csrfToken: '',
  jobs: [],
  candidates: [],
  queue: [],
  stats: {},
  browser: {},
  task: {},
  connected: false,
  eventSource: null,
  reconnectTimer: null,
  jobConfig: {
    active: { schema_version: 2, job_requirements: {} },
    draft: { schema_version: 2, job_requirements: {} },
    dirty: false,
    issues: [],
    global_quota_limit: 60,
    default_greeting_message: DEFAULT_GREETING,
    default_greeting_message_2: DEFAULT_GREETING_2,
    has_active: false,
  },
  currentJob: '',
  features: { scan: true, contact_batch: false, real_messaging: true },
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const PAGES = ['home', 'jobs', 'run', 'results', 'stats', 'settings'];
let resultFilter = 'all';

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>'"]/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;',
  })[char]);
}

function toast(message) {
  const element = $('#toast');
  element.textContent = message;
  element.classList.add('show');
  clearTimeout(element._timer);
  element._timer = setTimeout(() => element.classList.remove('show'), 2800);
}

function setConnection(connected, text) {
  state.connected = connected;
  $('#connection-dot').classList.toggle('offline', !connected);
  $('#connection-text').textContent = text;
}

async function api(path, options = {}) {
  const config = { ...options, headers: { ...(options.headers || {}) } };
  if (config.method && config.method !== 'GET') {
    config.headers['Content-Type'] = 'application/json';
    config.headers['X-Workbench-CSRF'] = state.csrfToken;
    config.body = JSON.stringify(options.body || {});
  }
  const response = await fetch(path, config);
  const payload = await response.json().catch(() => ({ error: `HTTP ${response.status}` }));
  if (!response.ok) {
    const error = new Error(payload.error || `请求失败：${response.status}`);
    error.payload = payload;
    error.status = response.status;
    throw error;
  }
  return payload;
}

function go(page) {
  if (!PAGES.includes(page)) page = 'home';
  $$('.page').forEach(element => element.classList.toggle('active', element.id === `page-${page}`));
  $$('#nav a').forEach(anchor => anchor.classList.toggle('active', anchor.dataset.page === page));
  if (page === 'home') {
    revealAll();
    // 首页从 display:none 切回后，必须重算 WebGL 尺寸；首次进入时初始化波浪。
    requestAnimationFrame(() => {
      if (typeof window.__ensureHeroWave === 'function') window.__ensureHeroWave();
    });
  } else if (window.__heroWave) {
    // 离开首页时暂停，减少后台占用；不销毁，返回时可立即恢复。
    window.__heroWave.paused = true;
  }
  if (page === 'jobs') renderJobEditor();
  if (page === 'results') renderResults();
  if (page === 'settings') loadAiSettings().catch(error => toast(error.message));
  window.scrollTo(0, 0);
}

function revealAll() {
  $$('#page-home .reveal').forEach((element, index) => {
    element.classList.remove('in');
    setTimeout(() => element.classList.add('in'), 50 * index);
  });
}

function levelTag(score) {
  if (score >= 75) return '<span class="tag dark">强烈推荐</span>';
  if (score >= 65) return '<span class="tag">推荐</span>';
  if (score >= 55) return '<span class="tag soft">待定</span>';
  return '<span class="tag ruby">已淘汰</span>';
}

function draftRules() {
  const draft = state.jobConfig.draft || {};
  if (!draft.job_requirements || typeof draft.job_requirements !== 'object') {
    draft.job_requirements = {};
    state.jobConfig.draft = draft;
  }
  return draft.job_requirements;
}

function blankJob() {
  return {
    min_exp: 1,
    edu: '本科',
    work_location: '苏州',
    max_age: '',
    gender: '',
    salary_min: '',
    salary_max: '',
    keywords: [],
    preferred_keywords: [],
    required_conditions: [],
    tech_conditions: [],
    ai_selection_prompt: '',
    greeting_message: state.jobConfig.default_greeting_message || DEFAULT_GREETING,
    greeting_message_2: state.jobConfig.default_greeting_message_2 || DEFAULT_GREETING_2,
    daily_greet_quota: 0,
    offer_greet_after_scan: false,
    original_requirement: '',
  };
}

function currentJobData() {
  const rules = draftRules();
  if (!state.currentJob) return null;
  if (!rules[state.currentJob]) rules[state.currentJob] = blankJob();
  return rules[state.currentJob];
}

function ensureCurrentJob() {
  const names = Object.keys(draftRules());
  if (!names.length) {
    state.currentJob = '';
    return;
  }
  if (!names.includes(state.currentJob)) state.currentJob = names[0];
}

function condToText(cond) {
  if (typeof cond === 'string') return cond;
  if (cond && cond.type === 'or' && Array.isArray(cond.items)) {
    return `{${cond.items.join('|')}}`;
  }
  return JSON.stringify(cond);
}

function parseCustomCondition(text) {
  const line = String(text || '').trim();
  if (!line) return '';
  const match = line.match(/^\{(.+)\}$/);
  if (!match) return line;
  const items = match[1].split('|').map(item => item.trim()).filter(Boolean);
  return items.length > 1 ? { type: 'or', items, category: '复合条件' } : (items[0] || line);
}

function numValue(selector) {
  const value = $(selector).value.trim();
  if (value === '') return '';
  const number = Number(value);
  return Number.isFinite(number) ? number : value;
}

function collectJobFields() {
  return {
    name: $('#j-name').value.trim(),
    min_exp: numValue('#j-exp'),
    edu: $('#j-edu').value,
    max_age: numValue('#j-age'),
    gender: $('#j-gender').value,
    salary_min: numValue('#j-smin'),
    salary_max: numValue('#j-smax'),
    work_location: $('#j-loc').value.trim(),
    daily_greet_quota: numValue('#j-quota') === '' ? 0 : numValue('#j-quota'),
    offer_greet_after_scan: $('#j-offer-greet').value === 'true',
    ai_selection_prompt: $('#j-ai-prompt').value.trim(),
    greeting_message: $('#j-greeting').value.trim() || DEFAULT_GREETING,
    greeting_message_2: ($('#j-greeting-2')?.value || '').trim(),
  };
}

function applyFormToCurrentJob() {
  const job = currentJobData();
  if (!job) return;
  const fields = collectJobFields();
  const nextName = fields.name || state.currentJob;
  job.min_exp = fields.min_exp === '' ? 0 : fields.min_exp;
  job.edu = fields.edu || '不限';
  job.max_age = fields.max_age === '' ? null : fields.max_age;
  job.gender = fields.gender || '';
  job.salary_min = fields.salary_min === '' ? null : fields.salary_min;
  job.salary_max = fields.salary_max === '' ? null : fields.salary_max;
  job.work_location = fields.work_location || '';
  job.daily_greet_quota = Number(fields.daily_greet_quota || 0);
  job.offer_greet_after_scan = fields.offer_greet_after_scan;
  job.ai_selection_prompt = fields.ai_selection_prompt;
  job.greeting_message = fields.greeting_message;
  job.greeting_message_2 = fields.greeting_message_2;
  if (!Array.isArray(job.keywords)) job.keywords = [];
  if (!Array.isArray(job.preferred_keywords)) job.preferred_keywords = [];
  if (!Array.isArray(job.required_conditions)) job.required_conditions = [];
  if (!Array.isArray(job.tech_conditions)) job.tech_conditions = [];
  if (nextName && nextName !== state.currentJob) {
    const rules = draftRules();
    rules[nextName] = job;
    delete rules[state.currentJob];
    state.currentJob = nextName;
  }
  state.jobConfig.dirty = true;
}

function jobToForm(name) {
  state.currentJob = name || '';
  const job = currentJobData() || blankJob();
  $('#j-name').value = state.currentJob || '';
  $('#j-loc').value = job.work_location || '';
  $('#j-edu').value = !job.edu || job.edu === '不限' ? '' : job.edu;
  $('#j-exp').value = job.min_exp ?? '';
  $('#j-age').value = job.max_age ?? '';
  $('#j-gender').value = job.gender || '';
  $('#j-smin').value = job.salary_min ?? '';
  $('#j-smax').value = job.salary_max ?? '';
  $('#j-quota').value = job.daily_greet_quota ?? 0;
  $('#j-offer-greet').value = job.offer_greet_after_scan ? 'true' : 'false';
  $('#j-ai-prompt').value = job.ai_selection_prompt || '';
  $('#j-greeting').value = job.greeting_message || state.jobConfig.default_greeting_message || DEFAULT_GREETING;
  if ($('#j-greeting-2')) {
    $('#j-greeting-2').value = job.greeting_message_2 || state.jobConfig.default_greeting_message_2 || DEFAULT_GREETING_2;
  }
  renderReqChips();
  renderTechChips();
  renderKeywords();
  renderPreferred();
  renderJobJson();
  renderJobMeta();
  renderJobDiag(state.jobConfig.issues || []);
}

function renderReqChips() {
  const job = currentJobData();
  const req = job?.required_conditions || [];
  const texts = req.map(condToText);
  $('#j-req-chips').innerHTML = req.length
    ? req.map((item, index) => `<span class="tag">${escapeHtml(condToText(item))}<span style="cursor:pointer;margin-left:4px" data-rmreq="${index}">✕</span></span>`).join('')
    : '<span class="hint">未设置（不限制）</span>';
  $$('#j-req-chips [data-rmreq]').forEach(node => {
    node.onclick = () => {
      currentJobData()?.required_conditions.splice(Number(node.dataset.rmreq), 1);
      state.jobConfig.dirty = true;
      renderReqChips();
      renderJobJson();
      renderJobMeta();
    };
  });
  $$('#j-req-presets .chip[data-req]').forEach(button => {
    button.classList.toggle('on', texts.includes(button.dataset.req));
  });
}

function renderTechChips() {
  const tech = currentJobData()?.tech_conditions || [];
  $('#j-tech-chips').innerHTML = tech.length
    ? tech.map((item, index) => `<span class="tag">${escapeHtml(item)}<span style="cursor:pointer;margin-left:4px" data-rmtech="${index}">✕</span></span>`).join('')
    : '<span class="hint">未设置（不限制）</span>';
  $$('#j-tech-chips [data-rmtech]').forEach(node => {
    node.onclick = () => {
      currentJobData()?.tech_conditions.splice(Number(node.dataset.rmtech), 1);
      state.jobConfig.dirty = true;
      renderTechChips();
      renderJobJson();
      renderJobMeta();
    };
  });
  $$('#j-tech-presets .chip[data-tech]').forEach(button => {
    button.classList.toggle('on', tech.includes(button.dataset.tech));
  });
}

function renderKeywords() {
  const job = currentJobData() || blankJob();
  const keywords = Array.isArray(job.keywords) ? job.keywords : [];
  $('#j-keywords').innerHTML = keywords.length
    ? keywords.map((item, index) => `<span class="tag">${escapeHtml(item.name)} ×${escapeHtml(item.weight)}<span style="cursor:pointer;margin-left:4px" data-rmkw="${index}">✕</span></span>`).join('')
    : '<span class="hint">暂无关键词</span>';
  $$('#j-keywords [data-rmkw]').forEach(node => {
    node.onclick = () => {
      job.keywords.splice(Number(node.dataset.rmkw), 1);
      state.jobConfig.dirty = true;
      renderKeywords();
      renderJobJson();
      renderJobMeta();
    };
  });
}

function renderPreferred() {
  const job = currentJobData() || blankJob();
  const preferred = Array.isArray(job.preferred_keywords) ? job.preferred_keywords : [];
  $('#j-pref-chips').innerHTML = preferred.length
    ? preferred.map((item, index) => `<span class="tag">${escapeHtml(item.name)} +${escapeHtml(item.bonus)}<span style="cursor:pointer;margin-left:4px" data-rmpref="${index}">✕</span></span>`).join('')
    : '<span class="hint">暂无优先项</span>';
  $$('#j-pref-chips [data-rmpref]').forEach(node => {
    node.onclick = () => {
      job.preferred_keywords.splice(Number(node.dataset.rmpref), 1);
      state.jobConfig.dirty = true;
      renderPreferred();
      renderJobJson();
      renderJobMeta();
    };
  });
}

function totalDraftQuota() {
  return Object.values(draftRules()).reduce((sum, rule) => sum + Number(rule?.daily_greet_quota || 0), 0);
}

function renderJobMeta() {
  const dirty = !!state.jobConfig.dirty;
  const tag = $('#job-dirty-tag');
  tag.textContent = dirty ? '有未启用草稿' : (state.jobConfig.has_active ? '已与启用配置同步' : '尚无启用配置');
  tag.className = dirty ? 'tag amber' : 'tag green';
  const total = totalDraftQuota();
  const limit = Number(state.jobConfig.global_quota_limit || 60);
  const quotaTag = $('#job-quota-tag');
  quotaTag.textContent = `额度合计 ${total} / ${limit}`;
  quotaTag.className = total > limit ? 'tag ruby' : 'tag soft';
  $('#job-preview-name').textContent = state.currentJob || '未选择';
}

function renderJobJson() {
  applyFormToCurrentJob();
  const job = currentJobData();
  if (!job || !state.currentJob) {
    $('#job-json').textContent = JSON.stringify({
      schema_version: 2,
      job_requirements: {},
    }, null, 2);
    return;
  }
  const preview = {
    schema_version: 2,
    job_requirements: {
      [state.currentJob]: {
        job_uuid: job.job_uuid || '(自动生成)',
        min_exp: job.min_exp,
        edu: job.edu || '不限',
        max_age: job.max_age,
        gender: job.gender || '',
        salary_min: job.salary_min,
        salary_max: job.salary_max,
        work_location: job.work_location || '',
        keywords: job.keywords || [],
        preferred_keywords: job.preferred_keywords || [],
        required_conditions: job.required_conditions || [],
        tech_conditions: job.tech_conditions || [],
        ai_selection_prompt: job.ai_selection_prompt || '',
        greeting_message: job.greeting_message || DEFAULT_GREETING,
        greeting_message_2: job.greeting_message_2 || '',
        daily_greet_quota: Number(job.daily_greet_quota || 0),
        offer_greet_after_scan: !!job.offer_greet_after_scan,
        original_requirement: job.original_requirement || '',
      },
    },
  };
  $('#job-json').textContent = JSON.stringify(preview, null, 2);
}

function renderJobDiag(issues) {
  const list = Array.isArray(issues) ? issues : [];
  if (!list.length) {
    $('#job-diag').innerHTML = '<div class="row" style="gap:8px"><span class="tag green">✓</span><span class="t-caption">暂无服务端体检问题</span></div>';
    return;
  }
  $('#job-diag').innerHTML = list.map(issue => {
    const severity = String(issue.severity || 'info');
    const label = severity === 'error' ? '阻断' : severity === 'warning' ? '警告' : '提示';
    const klass = severity === 'error' ? 'ruby' : severity === 'warning' ? 'amber' : 'soft';
    const job = issue.job_name ? `「${issue.job_name}」` : '';
    return `<div class="row" style="gap:8px;align-items:flex-start"><span class="tag ${klass}">${label}</span><span class="t-caption">${escapeHtml(job)}${escapeHtml(issue.message || '')}${issue.suggestion ? `；${escapeHtml(issue.suggestion)}` : ''}</span></div>`;
  }).join('');
}

function renderJobsTable() {
  const activeNames = new Set((state.jobs || []).map(item => item.name));
  const draftNames = Object.keys(draftRules());
  const names = [...new Set([...activeNames, ...draftNames])];
  $('#jobs-body').innerHTML = names.map(name => {
    const rule = draftRules()[name] || {};
    const active = activeNames.has(name);
    return `<tr>
      <td style="font-weight:400">${escapeHtml(name)}</td>
      <td>${escapeHtml(rule.edu || '不限')}</td>
      <td>${escapeHtml(rule.min_exp === '' || rule.min_exp == null ? '不限' : rule.min_exp)}</td>
      <td class="tnum">${Number(rule.daily_greet_quota || 0)}</td>
      <td>${active ? '<span class="tag green">已启用</span>' : '<span class="tag amber">仅草稿</span>'}</td>
    </tr>`;
  }).join('') || '<tr><td colspan="5" class="empty">尚未配置岗位</td></tr>';

  const selected = $('#job-select').value;
  $('#job-select').innerHTML = names.map(name => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join('')
    || '<option value=\"\">暂无岗位</option>';
  if (names.includes(selected)) $('#job-select').value = selected;
  else if (names.includes(state.currentJob)) $('#job-select').value = state.currentJob;
  else if (names.length) {
    state.currentJob = names[0];
    $('#job-select').value = names[0];
  }

  const runSelected = $('#run-job').value;
  $('#run-job').innerHTML = '<option value="">请选择岗位</option>' + (state.jobs || [])
    .filter(job => job.runnable)
    .map(job => `<option value="${escapeHtml(job.name)}">${escapeHtml(job.name)}</option>`).join('');
  if ((state.jobs || []).some(job => job.name === runSelected)) $('#run-job').value = runSelected;
  else if ((state.jobs || []).length === 1) $('#run-job').value = state.jobs[0].name;
}

function renderJobEditor() {
  ensureCurrentJob();
  renderJobsTable();
  if (state.currentJob) jobToForm(state.currentJob);
  else {
    $('#j-name').value = '';
    $('#j-greeting').value = state.jobConfig.default_greeting_message || DEFAULT_GREETING;
    if ($('#j-greeting-2')) {
      $('#j-greeting-2').value = state.jobConfig.default_greeting_message_2 || DEFAULT_GREETING_2;
    }
    renderReqChips();
    renderTechChips();
    renderKeywords();
    renderPreferred();
    renderJobJson();
    renderJobMeta();
    renderJobDiag(state.jobConfig.issues || []);
  }
}

function buildDraftPayload() {
  applyFormToCurrentJob();
  return {
    schema_version: 2,
    requirement_template: state.jobConfig.draft?.requirement_template || '',
    job_requirements: JSON.parse(JSON.stringify(draftRules())),
  };
}

async function loadJobConfig() {
  const view = await api('/api/jobs/config');
  state.jobConfig = {
    active: view.active || { schema_version: 2, job_requirements: {} },
    draft: view.draft || { schema_version: 2, job_requirements: {} },
    dirty: !!view.dirty,
    issues: view.issues || [],
    global_quota_limit: view.global_quota_limit || 60,
    default_greeting_message: view.default_greeting_message || DEFAULT_GREETING,
    default_greeting_message_2: view.default_greeting_message_2 || DEFAULT_GREETING_2,
    has_active: !!view.has_active,
  };
  ensureCurrentJob();
  renderJobEditor();
}

async function saveDraft() {
  try {
    const payload = buildDraftPayload();
    const result = await api('/api/jobs/draft', { method: 'PUT', body: payload });
    state.jobConfig.draft = result.draft || payload;
    state.jobConfig.issues = result.issues || [];
    state.jobConfig.dirty = true;
    renderJobEditor();
    renderJobDiag(state.jobConfig.issues);
    toast('草稿已保存');
  } catch (error) {
    toast(error.message || '保存草稿失败');
  }
}

async function validateDraftOnly() {
  try {
    const payload = buildDraftPayload();
    const result = await api('/api/jobs/draft/validate', { method: 'POST', body: payload });
    state.jobConfig.issues = result.issues || [];
    renderJobDiag(state.jobConfig.issues);
    toast(result.ok ? '体检通过' : '体检发现阻断项');
  } catch (error) {
    toast(error.message || '体检失败');
  }
}

async function activateDraft(confirmWarnings = false) {
  try {
    await saveDraft();
    const result = await api('/api/jobs/activate', {
      method: 'POST',
      body: { confirm_warnings: confirmWarnings },
    });
    state.jobConfig.dirty = false;
    state.jobConfig.issues = result.issues || [];
    await Promise.all([loadJobConfig(), refreshData(false)]);
    toast('配置已启用');
  } catch (error) {
    const payload = error.payload || {};
    state.jobConfig.issues = payload.issues || [];
    renderJobDiag(state.jobConfig.issues);
    if (payload.needs_warning_confirmation) {
      const ok = window.confirm(`${payload.error || '草稿存在警告'}。\n确认后仍将启用，是否继续？`);
      if (ok) return activateDraft(true);
      toast('已取消启用');
      return;
    }
    toast(error.message || '启用失败');
  }
}

async function resetDraft() {
  try {
    const result = await api('/api/jobs/draft/reset', { method: 'POST', body: {} });
    state.jobConfig.draft = result.draft || state.jobConfig.active || { schema_version: 2, job_requirements: {} };
    state.jobConfig.dirty = false;
    state.jobConfig.issues = result.issues || [];
    ensureCurrentJob();
    renderJobEditor();
    toast('已恢复为当前启用配置');
  } catch (error) {
    toast(error.message || '放弃草稿失败');
  }
}

function createJob() {
  const name = window.prompt('新岗位名称');
  if (!name || !name.trim()) return;
  const clean = name.trim();
  const rules = draftRules();
  if (rules[clean]) {
    toast('岗位已存在');
    state.currentJob = clean;
    renderJobEditor();
    return;
  }
  rules[clean] = blankJob();
  state.currentJob = clean;
  state.jobConfig.dirty = true;
  renderJobEditor();
  toast('已创建岗位草稿，请保存并启用');
}

function bindJobEditorEvents() {
  $('#job-select').onchange = event => {
    applyFormToCurrentJob();
    jobToForm(event.target.value);
  };
  $('#btn-job-new').onclick = createJob;
  $('#btn-job-reset').onclick = resetDraft;
  $('#btn-job-save-draft').onclick = saveDraft;
  $('#btn-job-activate').onclick = () => activateDraft(false);
  $('#btn-job-validate').onclick = validateDraftOnly;

  $$('#j-req-presets .chip[data-req]').forEach(button => {
    button.onclick = () => {
      const job = currentJobData();
      if (!job) return toast('请先新建或选择岗位');
      const text = button.dataset.req;
      const list = job.required_conditions;
      const index = list.findIndex(item => condToText(item) === text);
      if (index >= 0) list.splice(index, 1);
      else list.push(text);
      state.jobConfig.dirty = true;
      renderReqChips();
      renderJobJson();
      renderJobMeta();
    };
  });
  $$('#j-tech-presets .chip[data-tech]').forEach(button => {
    button.onclick = () => {
      const job = currentJobData();
      if (!job) return toast('请先新建或选择岗位');
      const text = button.dataset.tech;
      const list = job.tech_conditions;
      const index = list.indexOf(text);
      if (index >= 0) list.splice(index, 1);
      else list.push(text);
      state.jobConfig.dirty = true;
      renderTechChips();
      renderJobJson();
      renderJobMeta();
    };
  });
  $('#btn-req-add').onclick = () => {
    const job = currentJobData();
    if (!job) return toast('请先新建或选择岗位');
    const value = parseCustomCondition($('#j-req-custom').value);
    if (!value) return;
    job.required_conditions.push(value);
    $('#j-req-custom').value = '';
    state.jobConfig.dirty = true;
    renderReqChips();
    renderJobJson();
    renderJobMeta();
  };
  $('#btn-tech-add').onclick = () => {
    const job = currentJobData();
    if (!job) return toast('请先新建或选择岗位');
    const value = $('#j-tech-custom').value.trim();
    if (!value) return;
    job.tech_conditions.push(value);
    $('#j-tech-custom').value = '';
    state.jobConfig.dirty = true;
    renderTechChips();
    renderJobJson();
    renderJobMeta();
  };
  $('#btn-kw-add').onclick = () => {
    const job = currentJobData();
    if (!job) return toast('请先新建或选择岗位');
    const name = $('#j-kw-input').value.trim();
    const weight = Number($('#j-kw-weight').value || 1);
    if (!name) return;
    job.keywords.push({ name, weight: Math.max(1, Math.min(3, weight || 1)) });
    $('#j-kw-input').value = '';
    state.jobConfig.dirty = true;
    renderKeywords();
    renderJobJson();
    renderJobMeta();
  };
  $('#btn-pref-add').onclick = () => {
    const job = currentJobData();
    if (!job) return toast('请先新建或选择岗位');
    const name = $('#j-pref-input').value.trim();
    const bonus = Number($('#j-pref-bonus').value || 2);
    if (!name) return;
    job.preferred_keywords.push({ name, bonus: Math.max(1, Math.min(10, bonus || 2)) });
    $('#j-pref-input').value = '';
    state.jobConfig.dirty = true;
    renderPreferred();
    renderJobJson();
    renderJobMeta();
  };
  $$('#page-jobs .input, #page-jobs textarea, #page-jobs select').forEach(element => {
    element.addEventListener('input', () => {
      applyFormToCurrentJob();
      renderJobJson();
      renderJobMeta();
      renderJobsTable();
    });
  });
}

function renderStats() {
  const stats = state.stats || {};
  $('#st-candidates').textContent = Number(stats.candidate_count || 0).toLocaleString();
  $('#st-passed').textContent = Number(stats.passed_count || 0).toLocaleString();
  $('#st-greeted').textContent = Number(stats.greeted_count || 0).toLocaleString();
  $('#st-resume').textContent = Number(stats.resume_count || 0).toLocaleString();

  const groups = [
    ['强烈推荐 ≥75', state.candidates.filter(item => item.score >= 75).length, 'var(--brand-dark-900)'],
    ['推荐 65–74', state.candidates.filter(item => item.score >= 65 && item.score < 75).length, 'var(--primary)'],
    ['待定 55–64', state.candidates.filter(item => item.score >= 55 && item.score < 65).length, 'var(--primary-subdued)'],
    ['已淘汰 <55', state.candidates.filter(item => item.score < 55).length, 'var(--hairline-input)'],
  ];
  const total = Math.max(1, state.candidates.length);
  $('#level-dist').innerHTML = groups.map(([label, count, color]) => `
    <div>
      <div class="row between t-caption"><span>${label}</span><span>${count}</span></div>
      <div class="progress" style="margin-top:6px"><i style="width:${count / total * 100}%;background:${color}"></i></div>
    </div>`).join('');
  $('#stats-summary').innerHTML = [
    ['候选人总量', stats.candidate_count || 0],
    ['待定及以上', stats.passed_count || 0],
    ['历史已打招呼', stats.greeted_count || 0],
    ['已收简历', stats.resume_count || 0],
  ].map(([label, value]) => `<div class="row between"><span class="mute">${label}</span><span class="num">${value}</span></div>`).join('');
}

function canGreetCandidate(candidate) {
  if (!candidate || candidate.greeted || candidate.blacklisted) return false;
  if (Number(candidate.score || 0) < 55) return false;
  const status = String(candidate.communication_status || '');
  if (status.includes('待核实') || status.includes('已打招呼')) return false;
  return true;
}

function renderResults() {
  const query = $('#result-search').value.trim().toLowerCase();
  const list = state.candidates.filter(candidate => {
    if (resultFilter === 'recommend' && candidate.score < 65) return false;
    if (resultFilter === 'strong' && candidate.score < 75) return false;
    if (resultFilter === 'greeted' && !candidate.greeted) return false;
    const haystack = `${candidate.name} ${candidate.job_name} ${candidate.education}`.toLowerCase();
    return !query || haystack.includes(query);
  });
  $('#result-body').innerHTML = list.map(candidate => {
    const greetLabel = candidate.greeted
      ? '<span class="tag green">已打招呼</span>'
      : '<span class="tag soft">未打招呼</span>';
    const action = canGreetCandidate(candidate)
      ? `<button class="btn btn-secondary btn-sm" data-greet-id="${escapeHtml(candidate.candidate_id)}" data-greet-name="${escapeHtml(candidate.name)}" data-greet-job="${escapeHtml(candidate.job_name || '')}">打招呼</button>`
      : '<span class="t-caption mute">—</span>';
    return `
    <tr>
      <td style="font-weight:400">${escapeHtml(candidate.name)}</td>
      <td>${escapeHtml(candidate.job_name || '未归属')}</td>
      <td class="tnum"><span class="score-bar"><i style="width:${Math.max(0, Math.min(100, candidate.score))}%"></i></span>${candidate.score}</td>
      <td>${levelTag(candidate.score)}</td>
      <td>${escapeHtml(candidate.education || '未记录')}</td>
      <td>${escapeHtml(candidate.experience === '' ? '未记录' : candidate.experience)}</td>
      <td>${escapeHtml(candidate.salary || '未记录')}</td>
      <td>${greetLabel}</td>
      <td>${action}</td>
    </tr>`;
  }).join('') || '<tr><td colspan="9" class="empty">暂无符合条件的候选人</td></tr>';
  $('#result-count').textContent = `共 ${list.length} 人（默认仅显示最近一轮新结果，不含历史旧人）`;
  $$('#result-body [data-greet-id]').forEach(button => {
    button.onclick = () => greetOneFromResults(button.dataset.greetId, button.dataset.greetName, button.dataset.greetJob);
  });
}

async function greetOneFromResults(candidateId, name, jobName) {
  if (!candidateId) return toast('候选人标识缺失');
  if (!jobName) return toast('该候选人没有岗位信息，无法打招呼');
  if (!state.features.real_messaging) return toast('真实打招呼尚未开放');
  if (['queued', 'running', 'stopping'].includes(state.task?.status)) {
    return toast('已有任务在运行，请稍后再试');
  }
  try {
    buttonBusy(true);
    const plan = await api('/api/tasks/greet/dry-run', {
      method: 'POST',
      body: {
        job_name: jobName,
        limit: 1,
        candidate_ids: [candidateId],
      },
    });
    if (!plan.ok) {
      toast(plan.error || '无法向该候选人打招呼');
      return;
    }
    const messages = Array.isArray(plan.greeting_messages) && plan.greeting_messages.length
      ? plan.greeting_messages
      : [plan.greeting_message || DEFAULT_GREETING].concat(plan.greeting_message_2 ? [plan.greeting_message_2] : []);
    const phrase = plan.confirmation_phrase || '确认发送1人';
    const bodyPreview = messages.map((msg, idx) => `第${idx + 1}条：\n${msg}`).join('\n\n');
    const preview = [
      `将向「${name}」发送打招呼（共 ${messages.length} 条）`,
      `岗位：${jobName}`,
      '',
      bodyPreview,
      '',
      `请输入确认短语：${phrase}`,
    ].join('\n');
    const typed = window.prompt(preview, phrase);
    if (typed == null) return;
    if (String(typed).trim() !== phrase) {
      toast(`确认短语不正确，需要：${phrase}`);
      return;
    }
    state.task = await api('/api/tasks/greet', {
      method: 'POST',
      body: {
        job_name: jobName,
        confirm_phrase: phrase,
        limit: 1,
        candidate_ids: [candidateId],
      },
    });
    renderTask();
    toast(`已启动向 ${name} 打招呼`);
  } catch (error) {
    toast(error.message || '打招呼失败');
  } finally {
    buttonBusy(false);
  }
}

function buttonBusy(busy) {
  $$('#result-body [data-greet-id]').forEach(button => {
    button.disabled = !!busy;
  });
}

function fillModelSelect(models = [], selected = '') {
  const select = $('#set-model-select');
  const list = Array.isArray(models) ? models.filter(Boolean) : [];
  const current = selected || $('#set-model').value.trim();
  if (!list.length) {
    select.innerHTML = '<option value="">先拉取模型列表</option>';
    $('#ai-model-count').textContent = '尚未拉取';
    return;
  }
  const options = list.map(model => {
    const active = model === current ? ' selected' : '';
    return `<option value="${escapeHtml(model)}"${active}>${escapeHtml(model)}</option>`;
  });
  if (current && !list.includes(current)) {
    options.unshift(`<option value="${escapeHtml(current)}" selected>${escapeHtml(current)}（当前）</option>`);
  } else if (!current) {
    options.unshift('<option value="">请选择模型</option>');
  }
  select.innerHTML = options.join('');
  if (current) {
    select.value = current;
    $('#set-model').value = current;
  }
  $('#ai-model-count').textContent = `共 ${list.length} 个模型`;
}

function renderAiSettings(config = {}) {
  $('#set-provider').value = config.api_provider || '';
  $('#set-url').value = config.base_url || '';
  $('#set-model').value = config.model || '';
  $('#set-timeout').value = config.llm_read_timeout || 60;
  $('#set-eval-prompt').value = config.eval_system_prompt || '';
  $('#set-auto-ai').checked = !!config.auto_ai_eval_after_scan;
  // never echo key
  $('#set-key').value = '';
  $('#set-key').placeholder = config.has_api_key ? '已保存 Key（留空保留）' : '请输入 API Key';
  fillModelSelect(config.available_models || [], config.model || '');
  $('#ai-status-text').textContent = config.has_api_key
    ? `已配置：${config.api_provider || '-'} / ${config.model || '-'}（Key 已保存）`
    : '尚未保存完整 AI 配置，或 Key 缺失';
  $('#ai-summary-text').textContent = [
    `提供商：${config.api_provider || '未设置'}`,
    `Base URL：${config.base_url || '未设置'}`,
    `模型：${config.model || '未设置'}`,
    `可用模型数：${Number(config.available_model_count || (config.available_models || []).length || 0)}`,
    `超时：${config.llm_read_timeout || 60}s`,
    `筛后自动 AI：${config.auto_ai_eval_after_scan ? '开' : '关'}`,
    `Key：${config.has_api_key ? '已保存到系统凭据' : '未保存'}`,
  ].join('\n');
}

async function loadAiSettings() {
  const config = await api('/api/ai/config');
  renderAiSettings(config);
}

async function saveAiSettings(probeAfterSave = false) {
  const selected = ($('#set-model-select')?.value || '').trim();
  const typed = $('#set-model').value.trim();
  const body = {
    api_provider: $('#set-provider').value.trim(),
    base_url: $('#set-url').value.trim(),
    model: selected || typed,
    llm_read_timeout: Number($('#set-timeout').value || 60),
    auto_ai_eval_after_scan: $('#set-auto-ai').checked,
    eval_system_prompt: $('#set-eval-prompt').value,
    api_key: $('#set-key').value.trim(),
    probe: !!probeAfterSave,
  };
  try {
    const result = await api('/api/ai/config', { method: 'PUT', body });
    renderAiSettings(result.config || body);
    if (result.probe) {
      $('#ai-probe-result').textContent = JSON.stringify(result.probe, null, 2);
      toast(result.probe.ok ? '保存成功，连通测试通过' : `保存成功，但连通失败：${result.probe.message || ''}`);
    } else {
      toast(result.message || 'AI 配置已保存');
    }
    $('#set-key').value = '';
  } catch (error) {
    toast(error.message || '保存失败');
  }
}

async function fetchAiModels() {
  const body = {
    api_provider: $('#set-provider').value.trim(),
    base_url: $('#set-url').value.trim(),
    api_key: $('#set-key').value.trim(),
  };
  if (!body.api_provider || !body.base_url) {
    toast('请先填写提供商和 Base URL');
    return;
  }
  try {
    // Persist endpoint + key first so subsequent probe/save can reuse credentials.
    // allow_empty_model keeps current model if user hasn't chosen one yet.
    if (body.api_key || body.api_provider) {
      await api('/api/ai/config', {
        method: 'PUT',
        body: {
          ...body,
          model: ($('#set-model-select')?.value || $('#set-model').value || '').trim(),
          llm_read_timeout: Number($('#set-timeout').value || 60),
          auto_ai_eval_after_scan: $('#set-auto-ai').checked,
          eval_system_prompt: $('#set-eval-prompt').value,
          allow_empty_model: true,
        },
      }).catch(() => null);
    }
    const result = await api('/api/ai/models', { method: 'POST', body });
    fillModelSelect(result.models || [], ($('#set-model').value || '').trim());
    $('#ai-probe-result').textContent = JSON.stringify({
      ok: true,
      count: result.count,
      message: result.message,
      sample: (result.models || []).slice(0, 20),
    }, null, 2);
    toast(result.message || `已获取 ${result.count || 0} 个模型`);
    // refresh summary/count from server cache
    await loadAiSettings();
  } catch (error) {
    $('#ai-probe-result').textContent = error.message || '拉取模型失败';
    toast(error.message || '拉取模型失败');
  }
}

async function probeAiSettings() {
  try {
    // Save first only if form has required fields; otherwise probe current saved config.
    const provider = $('#set-provider').value.trim();
    const baseUrl = $('#set-url').value.trim();
    const model = ($('#set-model-select')?.value || $('#set-model').value || '').trim();
    if (provider && baseUrl && model) {
      await saveAiSettings(false);
    }
    const result = await api('/api/ai/probe', { method: 'POST', body: {} });
    $('#ai-probe-result').textContent = JSON.stringify(result, null, 2);
    toast(result.ok ? '连通成功' : (result.message || '连通失败'));
  } catch (error) {
    $('#ai-probe-result').textContent = error.message || '连通失败';
    toast(error.message || '连通失败');
  }
}

function renderBrowser() {
  const running = state.browser.status === 'running';
  $('#browser-status').textContent = running ? `已运行 · 端口 ${state.browser.port}` : '未运行';
  $('#browser-status').className = running ? 'tag green' : 'tag soft';
  $('#btn-browser-start').disabled = running;
}

function renderTask() {
  const task = state.task || {};
  const active = ['queued', 'running', 'stopping'].includes(task.status);
  const labels = {
    idle: '空闲', queued: '已排队', running: '运行中', stopping: '停止中',
    completed: '已完成', stopped: '已停止', failed: '失败',
  };
  $('#run-status').textContent = labels[task.status] || '空闲';
  $('#run-status').className = task.status === 'failed' ? 'tag ruby' : active ? 'tag amber' : task.status === 'completed' ? 'tag green' : 'tag soft';
  $('#run-progress').style.width = `${Math.max(0, Math.min(100, Number(task.progress || 0)))}%`;
  $('#btn-run-start').disabled = active || !state.connected;
  $('#btn-run-stop').disabled = !active;
  $('#run-job').disabled = active;
  $('#run-aieval').disabled = active;
  const logs = Array.isArray(task.logs) ? task.logs : [];
  const lines = logs.map(log => `<div class="ln">${escapeHtml(log.at || '')} ${escapeHtml(log.message || '')}</div>`);
  if (task.error) lines.push(`<div class="ln warn">${escapeHtml(task.error)}</div>`);
  $('#console').innerHTML = lines.join('') || '<div class="ln mute">等待任务。</div>';
  $('#console').scrollTop = $('#console').scrollHeight;
}

async function refreshData(includeJobConfig = true) {
  const tasks = [
    api('/api/jobs'),
    api('/api/candidates?scope=latest'),
    api('/api/contact-queue'),
    api('/api/stats'),
  ];
  if (includeJobConfig) tasks.push(api('/api/jobs/config'));
  const results = await Promise.all(tasks);
  const [jobs, candidates, queue, stats] = results;
  state.jobs = jobs.items || [];
  state.candidates = candidates.items || [];
  state.queue = queue.items || [];
  state.stats = stats || {};
  if (includeJobConfig) {
    const view = results[4];
    state.jobConfig = {
      active: view.active || { schema_version: 2, job_requirements: {} },
      draft: view.draft || { schema_version: 2, job_requirements: {} },
      dirty: !!view.dirty,
      issues: view.issues || [],
      global_quota_limit: view.global_quota_limit || 60,
      default_greeting_message: view.default_greeting_message || DEFAULT_GREETING,
      default_greeting_message_2: view.default_greeting_message_2 || DEFAULT_GREETING_2,
      has_active: !!view.has_active,
    };
    ensureCurrentJob();
  }
  renderJobsTable();
  if (location.hash.slice(1) === 'jobs') renderJobEditor();
  renderResults();
  renderStats();
}

async function startBrowser() {
  try {
    state.browser = await api('/api/browser/start', { method: 'POST', body: {} });
    renderBrowser();
    toast('专用浏览器已启动');
  } catch (error) {
    toast(error.message);
  }
}

async function startRun() {
  const jobName = $('#run-job').value;
  if (!jobName) {
    toast('请先选择目标岗位');
    return;
  }
  try {
    state.task = await api('/api/tasks/scan', {
      method: 'POST',
      body: { job_name: jobName, ai_eval: $('#run-aieval').checked },
    });
    renderTask();
    toast('筛选任务已启动');
  } catch (error) {
    toast(error.message);
  }
}

async function stopRun() {
  try {
    state.task = await api('/api/tasks/current/stop', { method: 'POST', body: {} });
    renderTask();
  } catch (error) {
    toast(error.message);
  }
}

function connectEvents() {
  if (state.eventSource) state.eventSource.close();
  const source = new EventSource('/api/events');
  state.eventSource = source;
  source.addEventListener('task', event => {
    state.task = JSON.parse(event.data);
    setConnection(true, '本机服务已连接');
    renderTask();
  });
  source.addEventListener('data_changed', async () => {
    try { await refreshData(true); } catch (error) { toast(error.message); }
  });
  source.addEventListener('heartbeat', () => setConnection(true, '本机服务已连接'));
  source.onopen = () => setConnection(true, '本机服务已连接');
  source.onerror = () => {
    setConnection(false, '实时连接已断开，正在重连');
    source.close();
    clearTimeout(state.reconnectTimer);
    state.reconnectTimer = setTimeout(connectEvents, 2000);
  };
}

async function initialize() {
  try {
    const bootstrap = await fetch('/api/bootstrap').then(async response => {
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || '初始化失败');
      return payload;
    });
    state.features = bootstrap.features || state.features;
    state.csrfToken = bootstrap.csrf_token;
    state.task = bootstrap.task || {};
    state.browser = bootstrap.browser || {};
    setConnection(true, '本机服务已连接');
    renderBrowser();
    renderTask();
    await refreshData(true);
    connectEvents();
  } catch (error) {
    setConnection(false, '无法连接本机服务');
    toast(error.message);
  }
}

window.addEventListener('hashchange', () => go(location.hash.slice(1)));
window.addEventListener('DOMContentLoaded', () => {
  go(location.hash.slice(1) || 'home');
  bindJobEditorEvents();
  $('#btn-browser-start').onclick = startBrowser;
  $('#btn-run-start').onclick = startRun;
  $('#btn-run-stop').onclick = stopRun;
  $('#btn-ai-save').onclick = () => saveAiSettings(false);
  $('#btn-ai-probe').onclick = () => probeAiSettings();
  $('#btn-ai-fetch-models').onclick = () => fetchAiModels();
  $('#set-model-select').onchange = () => {
    const value = $('#set-model-select').value.trim();
    if (value) $('#set-model').value = value;
  };
  $('#result-search').oninput = renderResults;
  $$('#result-filters button').forEach(button => button.onclick = () => {
    resultFilter = button.dataset.filter;
    $$('#result-filters button').forEach(item => item.className = `btn btn-sm ${item === button ? 'btn-primary' : 'btn-secondary'}`);
    renderResults();
  });
  initialize();
});
