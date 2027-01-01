/* Frontend controller for Elden Ring Achievement Toolbox */
(() => {
  let state = null;
  let activePage = 'overview';
  let guideFilter = 'all';
  let selectedAchId = '';
  let gearCat = 'all';
  let keyCat = 'all';
  let bossGroup = 'all';
  let selectedSnapshotId = '';

  const dropUi = {
    enemyEnabled: false,
    runeEnabled: false,
    runeMultiplier: 99,
    bossRemEnabled: false,
    bossRemMultiplier: 2,
    expandedCat: null,
    busy: false,
    pathBarForced: false,
    syncedOnce: false,
  };

  const $ = (id) => document.getElementById(id);
  const api = () => window.pywebview && window.pywebview.api;

  function toast(msg) {
    const el = $('toast');
    if (!el || !msg) return;
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add('hidden'), 3200);
  }

  function escapeHtml(str) {
    return String(str || '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  /* ── Custom Modals (DS3 Style, replacing native confirm/prompt) ── */
  let confirmResolver = null;
  function showConfirmModal({ title, body, okLabel, danger = false }) {
    const modal = $('confirm-modal');
    if (!modal) return Promise.resolve(false);
    $('confirm-modal-title').textContent = title || I18N.t('modal.confirm');
    $('confirm-modal-body').textContent = body || '';
    const okBtn = $('btn-ok-confirm-modal');
    okBtn.textContent = okLabel || I18N.t('modal.confirm');
    okBtn.className = danger ? 'danger-outline-btn' : 'gold-solid-btn';
    modal.classList.remove('hidden');
    return new Promise((resolve) => {
      confirmResolver = resolve;
    });
  }

  function closeConfirmModal(result) {
    const modal = $('confirm-modal');
    if (modal) modal.classList.add('hidden');
    if (confirmResolver) {
      const fn = confirmResolver;
      confirmResolver = null;
      fn(Boolean(result));
    }
  }

  let renameResolver = null;
  function showRenameModal(initialValue) {
    const modal = $('rename-modal');
    const inp = $('input-rename-snapshot');
    if (!modal || !inp) return Promise.resolve(null);
    inp.value = initialValue || '';
    modal.classList.remove('hidden');
    setTimeout(() => { inp.focus(); inp.select(); }, 20);
    return new Promise((resolve) => {
      renameResolver = resolve;
    });
  }

  function closeRenameModal(val) {
    const modal = $('rename-modal');
    if (modal) modal.classList.add('hidden');
    if (renameResolver) {
      const fn = renameResolver;
      renameResolver = null;
      fn(val);
    }
  }

  function switchPage(page) {
    activePage = page;
    document.querySelectorAll('.nav-item').forEach((b) => {
      b.classList.toggle('active', b.dataset.nav === page);
    });
    document.querySelectorAll('.page').forEach((p) => {
      p.classList.toggle('active', p.id === 'page-' + page);
    });
  }

  function syncClearBtn(inputId, btnId) {
    const inp = $(inputId);
    const btn = $(btnId);
    if (inp && btn) btn.classList.toggle('hidden', !inp.value);
  }

  function renderHeader() {
    if (!state) return;
    $('app-version').textContent = 'v' + state.version;
    $('about-version').textContent = 'v' + state.version;

    const dot = $('save-status-dot');
    const lbl = $('save-status-label');
    dot.classList.toggle('ok', !!state.save_detected);
    lbl.textContent = state.save_detected ? I18N.t('title.save_ok') : I18N.t('title.save_missing');

    // Custom character picker dropdown
    const btn = $('char-btn');
    const btnText = $('char-btn-text');
    const dd = $('char-dropdown');
    const chars = state.characters || [];
    if (!chars.length) {
      btnText.textContent = I18N.t('cli.no_char');
      btn.disabled = true;
      dd.innerHTML = '';
      dd.classList.add('hidden');
    } else {
      btn.disabled = false;
      const active = chars.find((c) => c.selected) || chars[0];
      btnText.textContent = `${active.name} (Lv.${active.level} · ${active.ng})`;
      dd.innerHTML = chars.map((c) => `
        <button class="char-option ${c.selected ? 'active' : ''}" data-char-idx="${c.index}" type="button">
          <span>${escapeHtml(c.name)}</span>
          <span class="char-option-meta">Lv.${c.level} · ${escapeHtml(c.ng)}</span>
        </button>`).join('');
      dd.querySelectorAll('.char-option').forEach((opt) => {
        opt.addEventListener('click', async () => {
          dd.classList.add('hidden');
          if (api()) applyState(await api().select_character(Number(opt.dataset.charIdx)));
        });
      });
    }
  }

  function renderOverview() {
    if (!state) return;
    const total = state.total_count || 42;
    const done = state.unlocked_count || 0;
    const pct = total ? (done / total) * 100 : 0;
    $('ov-pct').textContent = pct.toFixed(1) + '%';
    $('ov-frac').textContent = `(${done} / ${total})`;
    $('ov-bar').style.width = pct + '%';
    $('ov-done').textContent = I18N.t('ov.unit', { n: done });
    $('ov-todo').textContent = I18N.t('ov.unit', { n: Math.max(0, total - done) });

    const launchBtn = $('btn-launch-game');
    launchBtn.disabled = !state.game_detected;
    launchBtn.title = state.game_detected ? I18N.t('ov.launch_game_ready') : I18N.t('ov.launch_game_missing');

    const g = state.gear || {};
    $('ov-gear-val').textContent = g.scan_ok ? `${g.owned_count || 0} / ${g.total_count || 0}` : I18N.t('gear.unknown');
    $('ov-gear-bar').style.width = (g.total_count ? ((g.owned_count || 0) / g.total_count) * 100 : 0) + '%';

    const k = state.keys || {};
    $('ov-keys-val').textContent = k.scan_ok ? `${k.owned_count || 0} / ${k.total_count || 0}` : I18N.t('gear.unknown');
    $('ov-keys-bar').style.width = (k.total_count ? ((k.owned_count || 0) / k.total_count) * 100 : 0) + '%';

    const b = state.bosses || {};
    $('ov-boss-val').textContent = b.scan_ok ? `${b.defeated_count || 0} / ${b.total_count || 0}` : I18N.t('boss.unknown');
    $('ov-boss-bar').style.width = (b.total_count ? ((b.defeated_count || 0) / b.total_count) * 100 : 0) + '%';

    const d = state.drop || {};
    $('ov-drop-val').textContent = !d.file_exists
      ? I18N.t('ov.drop_missing')
      : (d.file_kind === 'modified' || d.file_kind === 'modified_no_backup')
      ? (d.status_text || I18N.t('ov.drop_mod'))
      : I18N.t('ov.drop_ready');

    const snaps = (state.save_backup && state.save_backup.snapshots) || [];
    $('ov-save-val').textContent = I18N.t('ov.snapshots_cnt', { n: snaps.length });

    const pinned = (state.achievements || []).find((a) => a.ach_id === state.pinned_id);
    const body = $('ov-pinned-body');
    if (!pinned) {
      body.textContent = I18N.t('hud.all_done');
    } else {
      const progress = pinned.total_count ? ` (${pinned.owned_count}/${pinned.total_count})` : '';
      body.innerHTML = `<div class="sub-item-title">★ ${escapeHtml(pinned.name)}${progress}</div><div class="sub-item-how">${escapeHtml(pinned.hint || pinned.guide)}</div>`;
    }
  }

  function renderGuide() {
    if (!state) return;
    syncClearBtn('guide-search', 'guide-search-clear');
    const q = ($('guide-search').value || '').trim().toLowerCase();
    const list = (state.achievements || []).filter((a) => {
      if (guideFilter === 'todo' && a.unlocked) return false;
      if (guideFilter === 'done' && !a.unlocked) return false;
      if (guideFilter === 'collection' && !a.collect_category) return false;
      if (guideFilter === 'boss' && a.group !== 'boss') return false;
      if (guideFilter === 'ending' && a.group !== 'ending') return false;
      if (q) {
        const hay = `${a.name} ${a.desc} ${a.guide} ${(a.missing || []).map((m) => m.name).join(' ')}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!selectedAchId || !list.some((a) => a.ach_id === selectedAchId)) {
      selectedAchId = list[0] ? list[0].ach_id : '';
    }

    const container = $('guide-list');
    container.innerHTML = list.map((a) => {
      const sub = a.total_count ? `${a.owned_count}/${a.total_count}` : a.desc;
      const badge = a.unlocked
        ? `<span class="badge ok">${escapeHtml(I18N.t('status.unlocked'))}</span>`
        : `<span class="badge todo">${escapeHtml(I18N.t('status.locked'))}</span>`;
      return `
        <div class="ach-row ${a.ach_id === selectedAchId ? 'selected' : ''}" data-ach="${a.ach_id}">
          <img class="ach-icon" src="${a.icon}" alt="" />
          <div class="ach-meta">
            <div class="ach-name">${a.pinned ? '★ ' : ''}${escapeHtml(a.name)}</div>
            <div class="ach-sub">${escapeHtml(sub)}</div>
          </div>
          ${badge}
        </div>`;
    }).join('');

    container.querySelectorAll('.ach-row').forEach((row) => {
      row.addEventListener('click', () => {
        selectedAchId = row.dataset.ach;
        renderGuide();
      });
    });

    const cur = (state.achievements || []).find((a) => a.ach_id === selectedAchId);
    const detail = $('guide-detail');
    if (!cur) {
      detail.innerHTML = '';
      return;
    }
    let itemsHtml = '';
    if (cur.missing && cur.missing.length) {
      itemsHtml += `<h4>${escapeHtml(I18N.t('guide.missing_title', { n: cur.missing.length }))}</h4>`;
      itemsHtml += cur.missing.map((m) => `
        <div class="sub-item">
          ${m.icon ? `<img class="sub-icon" src="${m.icon}" alt="" />` : ''}
          <div class="sub-item-main">
            <div class="sub-item-title">
              <span>${escapeHtml(m.name)}</span>
              ${m.missable ? `<span class="badge miss">${escapeHtml(I18N.t('guide.missable_badge'))}</span>` : ''}
            </div>
            <div class="sub-item-how">${escapeHtml(m.how)}</div>
          </div>
        </div>`).join('');
    }
    if (cur.owned && cur.owned.length) {
      itemsHtml += `<h4>${escapeHtml(I18N.t('guide.owned_title', { n: cur.owned.length }))}</h4>`;
      itemsHtml += cur.owned.map((m) => `
        <div class="sub-item">
          ${m.icon ? `<img class="sub-icon" src="${m.icon}" alt="" />` : ''}
          <div class="sub-item-main">
            <div class="sub-item-title"><span>✓ ${escapeHtml(m.name)}</span></div>
            <div class="sub-item-how">${escapeHtml(m.how)}</div>
          </div>
        </div>`).join('');
    }
    detail.innerHTML = `
      <div class="detail-head">
        <div>
          <h3 style="margin:0 0 4px;color:var(--gold-bright);">${escapeHtml(cur.name)}</h3>
          <div class="muted-label">${escapeHtml(cur.desc)}</div>
        </div>
        <button class="ghost-btn compact-btn" id="btn-pin-ach" type="button">${escapeHtml(cur.pinned ? I18N.t('guide.pinned') : I18N.t('guide.pin'))}</button>
      </div>
      <div class="detail-guide">${escapeHtml(cur.guide)}</div>
      <div class="muted-label" style="margin-bottom:10px;">${escapeHtml(cur.hint)}</div>
      ${itemsHtml}
    `;
    const pinBtn = $('btn-pin-ach');
    if (pinBtn) {
      pinBtn.addEventListener('click', async () => {
        if (!api()) return;
        applyState(await api().pin_achievement(cur.ach_id));
      });
    }
  }

  /* ── Compact Item Cards: Icon Left | Title + Badge (top) & Tags (directly under title) ── */
  function renderGear() {
    if (!state || !state.gear) return;
    syncClearBtn('gear-search', 'gear-search-clear');
    const q = ($('gear-search').value || '').trim().toLowerCase();
    const onlyMissing = $('gear-only-missing').checked;
    const allItems = state.gear.items || [];
    const items = allItems.filter((it) => {
      if (gearCat !== 'all' && it.category !== gearCat) return false;
      if (onlyMissing && it.owned) return false;
      if (q) {
        const hay = `${it.name} ${it.how} ${(it.tags || []).join(' ')}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    const sumEl = $('gear-summary');
    if (sumEl) {
      sumEl.textContent = !state.gear.scan_ok ? I18N.t('gear.unknown') : I18N.t('gear.summary', {
        shown: items.length,
        total: allItems.length,
        owned: state.gear.owned_count || 0,
      });
    }
    if (!items.length) {
      $('gear-grid').innerHTML = `<div class="empty-state">${escapeHtml(I18N.t('gear.empty'))}</div>`;
      return;
    }
    $('gear-grid').innerHTML = items.map((it) => {
      const badge = it.owned === null
        ? `<span class="badge">${escapeHtml(I18N.t('gear.unknown'))}</span>`
        : it.owned
        ? `<span class="badge ok">${escapeHtml(I18N.t('gear.owned'))}</span>`
        : `<span class="badge todo">${escapeHtml(I18N.t('gear.missing'))}</span>`;
      const tags = (it.tags || []).map((tg) => `<span class="tag ${tg === 'DLC' ? 'tag-dlc' : ''}">${escapeHtml(tg)}</span>`).join('');
      return `
        <div class="item-card ${it.owned ? 'owned' : ''}">
          <div class="item-card-head">
            <img class="item-icon" src="${it.icon}" alt="" />
            <div class="item-head-main">
              <div class="item-title-row">
                <div class="item-title">${escapeHtml(it.name)}</div>
                ${badge}
              </div>
              ${tags ? `<div class="tag-row">${tags}</div>` : ''}
            </div>
          </div>
          <div class="item-how">${escapeHtml(it.how)}</div>
        </div>`;
    }).join('');
  }

  function renderKeys() {
    if (!state || !state.keys) return;
    syncClearBtn('keys-search', 'keys-search-clear');
    const q = ($('keys-search').value || '').trim().toLowerCase();
    const onlyMissing = $('keys-only-missing').checked;
    const allItems = state.keys.items || [];
    const items = allItems.filter((it) => {
      if (keyCat !== 'all' && it.category !== keyCat) return false;
      if (onlyMissing && it.owned) return false;
      if (q) {
        const catLabel = I18N.t('keys.cat_' + it.category);
        const hay = `${it.name} ${it.how} ${catLabel}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    const sumEl = $('keys-summary');
    if (sumEl) {
      sumEl.textContent = !state.keys.scan_ok ? I18N.t('gear.unknown') : I18N.t('keys.summary', {
        shown: items.length,
        total: allItems.length,
        owned: state.keys.owned_count || 0,
      });
    }
    if (!items.length) {
      $('keys-grid').innerHTML = `<div class="empty-state">${escapeHtml(I18N.t('keys.empty'))}</div>`;
      return;
    }
    $('keys-grid').innerHTML = items.map((it) => {
      const badge = it.owned === null
        ? `<span class="badge">${escapeHtml(I18N.t('gear.unknown'))}</span>`
        : it.owned
        ? `<span class="badge ok">${escapeHtml(I18N.t('keys.owned'))}</span>`
        : `<span class="badge todo">${escapeHtml(I18N.t('keys.missing'))}</span>`;
      const catTag = `<span class="tag">${escapeHtml(I18N.t('keys.cat_' + it.category))}</span>`;
      const dlcTag = it.dlc ? `<span class="tag tag-dlc">DLC</span>` : '';
      return `
        <div class="item-card ${it.owned ? 'owned' : ''}">
          <div class="item-card-head">
            <img class="item-icon" src="${it.icon}" alt="" />
            <div class="item-head-main">
              <div class="item-title-row">
                <div class="item-title">${escapeHtml(it.name)}</div>
                ${badge}
              </div>
              <div class="tag-row">${catTag}${dlcTag}</div>
            </div>
          </div>
          <div class="item-how">${escapeHtml(it.how)}</div>
        </div>`;
    }).join('');
  }

  function renderBosses() {
    if (!state || !state.bosses) return;
    syncClearBtn('boss-search', 'boss-search-clear');
    const q = ($('boss-search').value || '').trim().toLowerCase();
    const onlyRemaining = $('boss-only-remaining').checked;
    const allBosses = state.bosses.bosses || [];
    const list = allBosses.filter((b) => {
      if (bossGroup !== 'all' && b.group !== bossGroup) return false;
      if (onlyRemaining && b.defeated) return false;
      if (q) {
        const hay = `${b.name} ${b.area} ${b.note}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    const sumEl = $('boss-summary');
    if (sumEl) {
      sumEl.textContent = !state.bosses.scan_ok ? I18N.t('boss.unknown') : I18N.t('boss.summary', {
        shown: list.length,
        total: allBosses.length,
        defeated: state.bosses.defeated_count || 0,
      });
    }
    if (!list.length) {
      $('boss-grid').innerHTML = `<div class="empty-state">${escapeHtml(I18N.t('boss.empty'))}</div>`;
      return;
    }
    $('boss-grid').innerHTML = list.map((b) => {
      const badge = b.defeated === null
        ? `<span class="badge">${escapeHtml(I18N.t('boss.unknown'))}</span>`
        : b.defeated
        ? `<span class="badge ok">${escapeHtml(I18N.t('boss.defeated'))}</span>`
        : `<span class="badge todo">${escapeHtml(I18N.t('boss.remaining'))}</span>`;
      const dlcTag = b.group === 'dlc_sote' ? `<span class="tag tag-dlc">DLC</span>` : '';
      return `
        <div class="item-card ${b.defeated ? 'owned' : ''}">
          <div class="item-card-head">
            ${b.icon ? `<img class="boss-icon" src="${b.icon}" alt="" />` : ''}
            <div class="item-head-main">
              <div class="item-title-row">
                <div class="item-title">${escapeHtml(b.name)}</div>
                ${badge}
              </div>
              <div class="tag-row"><span class="tag">${escapeHtml(b.area)}</span>${dlcTag}</div>
            </div>
          </div>
          <div class="item-how">${escapeHtml(b.note)}</div>
        </div>`;
    }).join('');
  }

  /* ── Drop Rate Studio ── */
  function syncDropStateFromBackend(dropData) {
    const d = dropData || {};
    if (d.file_kind === 'modified' || d.file_kind === 'modified_no_backup') {
      dropUi.enemyEnabled = Boolean(d.enemy_all_drop);
      const rm = Number(d.rune_multiplier || 0);
      dropUi.runeEnabled = rm >= 2;
      if (rm >= 2) dropUi.runeMultiplier = Math.max(2, Math.min(99, rm));
      const bm = Number(d.boss_remembrance_multiplier || 0);
      dropUi.bossRemEnabled = bm >= 2;
      if (bm >= 2) dropUi.bossRemMultiplier = Math.max(2, Math.min(99, bm));
    } else {
      dropUi.enemyEnabled = false;
      dropUi.runeEnabled = false;
      dropUi.bossRemEnabled = false;
    }
    dropUi.syncedOnce = true;
  }

  function setDropRuneMultiplier(mult) {
    const clean = Math.max(2, Math.min(99, Number(mult) || 99));
    dropUi.runeMultiplier = clean;
    const inp = $('drop-rune-multiplier');
    if (inp && Number(inp.value) !== clean) inp.value = String(clean);
    document.querySelectorAll('#drop-rune-mult-segments .rune-mult-btn').forEach((btn) => {
      btn.classList.toggle('active', Number(btn.dataset.runeMult) === clean);
    });
    renderDropCategories();
  }

  function setDropBossRemMultiplier(mult) {
    const clean = Math.max(2, Math.min(99, Number(mult) || 2));
    dropUi.bossRemMultiplier = clean;
    const inp = $('drop-boss-rem-multiplier');
    if (inp && Number(inp.value) !== clean) inp.value = String(clean);
    document.querySelectorAll('#drop-boss-rem-mult-segments .boss-rem-mult-btn').forEach((btn) => {
      btn.classList.toggle('active', Number(btn.dataset.bossRemMult) === clean);
    });
    renderDropCategories();
  }

  function renderDropCategories() {
    const cats = {
      enemy: Boolean(dropUi.enemyEnabled),
      rune: Boolean(dropUi.runeEnabled),
      'boss-rem': Boolean(dropUi.bossRemEnabled),
    };
    const activeCount = Object.values(cats).filter(Boolean).length;

    const dot = $('drop-global-dot');
    const status = $('drop-global-status');
    if (dot) dot.classList.toggle('on', activeCount > 0);
    if (status) {
      status.textContent = activeCount > 0 ? I18N.t('drop.active_count', { n: activeCount }) : I18N.t('drop.active_none');
      status.classList.toggle('on', activeCount > 0);
    }

    document.querySelectorAll('#page-drop .drop-cat-card').forEach((card) => {
      const cat = card.dataset.cat;
      const isOn = Boolean(cats[cat]);
      const isOpen = dropUi.expandedCat === cat;
      card.classList.toggle('active', isOn);
      card.classList.toggle('expanded', isOpen);

      const trigger = card.querySelector('.drop-cat-trigger');
      if (trigger) trigger.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
      const panel = card.querySelector('.drop-cat-panel');
      if (panel) panel.hidden = !isOpen;
      const hint = card.querySelector('.drop-expand-hint');
      if (hint) {
        hint.textContent = isOpen ? I18N.t('drop.collapse_params') : I18N.t('drop.expand_params');
        hint.classList.toggle('active', isOpen);
      }
      const sw = card.querySelector('.drop-switch');
      if (sw) {
        sw.classList.toggle('on', isOn);
        sw.setAttribute('aria-checked', isOn ? 'true' : 'false');
      }
    });

    const sumEnemy = $('summary-enemy');
    if (sumEnemy) {
      sumEnemy.textContent = cats.enemy ? I18N.t('drop.cat_enemy_summary') : I18N.t('drop.default_rate');
      sumEnemy.classList.toggle('active', cats.enemy);
    }
    const sumRune = $('summary-rune');
    if (sumRune) {
      sumRune.textContent = cats.rune
        ? I18N.t('drop.cat_rune_summary_mult', { mult: dropUi.runeMultiplier })
        : I18N.t('drop.default_rate');
      sumRune.classList.toggle('active', cats.rune);
    }
    const sumBoss = $('summary-boss-rem');
    if (sumBoss) {
      sumBoss.textContent = cats['boss-rem']
        ? I18N.t('drop.cat_boss_rem_summary_mult', { mult: dropUi.bossRemMultiplier })
        : I18N.t('drop.default_rate');
      sumBoss.classList.toggle('active', cats['boss-rem']);
    }
  }

  function setDropBusyUI(busy, hintText) {
    dropUi.busy = busy;
    const hint = $('drop-busy-hint');
    if (hint) {
      hint.textContent = hintText || (busy ? I18N.t('drop.busy') : I18N.t('drop.ready'));
      hint.classList.toggle('hidden', !busy);
    }
    ['btn-drop-apply', 'btn-drop-restore', 'btn-drop-enable-all', 'btn-drop-disable-all', 'btn-drop-gen'].forEach((id) => {
      const btn = $(id);
      if (btn) btn.disabled = busy;
    });
  }

  function renderDrop() {
    if (!state || !state.drop) return;
    const d = state.drop;
    const pathInput = $('drop-reg-path');
    if (pathInput) pathInput.value = d.regulation_path || '';
    const pathBar = $('drop-path-bar');
    if (pathBar) pathBar.classList.toggle('hidden', Boolean(d.file_exists) && !dropUi.pathBarForced);

    const fileEl = $('drop-file-status');
    if (fileEl) {
      fileEl.textContent = d.status_text || I18N.t('drop.file_missing');
      const kind = d.file_kind || '';
      fileEl.className = 'mini-tag ' + (
        kind === 'original' ? 'tag-ok' : (kind === 'modified' || kind === 'modified_no_backup' || kind === 'unknown' ? 'tag-warn' : 'tag-muted')
      );
    }
    const gameEl = $('drop-game-status');
    if (gameEl) {
      const running = Boolean(d.game_running);
      gameEl.textContent = running ? I18N.t('drop.game_running') : I18N.t('drop.game_closed');
      gameEl.className = 'mini-tag ' + (running ? 'tag-warn' : 'tag-ok');
    }

    setDropRuneMultiplier(dropUi.runeMultiplier);
    setDropBossRemMultiplier(dropUi.bossRemMultiplier);
    setDropBusyUI(dropUi.busy);
  }

  async function confirmIfGameRunning(actionLabel) {
    if (state && state.drop && state.drop.game_running) {
      return await showConfirmModal({
        title: I18N.t('drop.confirm_title'),
        body: I18N.t('drop.confirm_game_running', { action: actionLabel }),
        okLabel: I18N.t('modal.confirm'),
      });
    }
    return true;
  }

  async function runDropApply() {
    const enemyOn = Boolean(dropUi.enemyEnabled);
    const runeMult = dropUi.runeEnabled ? Math.max(2, Math.min(99, Number(dropUi.runeMultiplier) || 99)) : 0;
    const bossMult = dropUi.bossRemEnabled ? Math.max(2, Math.min(99, Number(dropUi.bossRemMultiplier) || 2)) : 0;
    if (!enemyOn && !runeMult && !bossMult) {
      toast(I18N.t('drop.need_option'));
      return false;
    }
    if (!(await confirmIfGameRunning(I18N.t('drop.apply_changes')))) return false;
    setDropBusyUI(true, I18N.t('drop.installing'));
    const res = await api().apply_drop_mod(enemyOn, runeMult, bossMult);
    setDropBusyUI(false);
    if (res) {
      if (res.state) applyState(res.state, { syncDrop: true });
      toast(res.message);
      return Boolean(res.ok);
    }
    return false;
  }

  async function runDropRestore() {
    if (!(await confirmIfGameRunning(I18N.t('drop.restore_simple')))) return false;
    setDropBusyUI(true, I18N.t('drop.restoring'));
    const res = await api().restore_regulation();
    setDropBusyUI(false);
    if (res) {
      if (res.state) applyState(res.state, { syncDrop: true });
      if (res.ok) {
        dropUi.enemyEnabled = false;
        dropUi.runeEnabled = false;
        dropUi.bossRemEnabled = false;
        renderDropCategories();
      }
      toast(res.message);
      return Boolean(res.ok);
    }
    return false;
  }

  /* ── Refactored Save Backup Studio (DS3 Two-Column Architecture) ── */
  function renderSnapshotDetail(snaps) {
    const cur = snaps.find((s) => s.snapshot_id === selectedSnapshotId) || null;
    const autoTag = $('snapshot-detail-auto-tag');
    const nameEl = $('detail-bk-name');
    const metaEl = $('detail-bk-meta');
    const hashEl = $('detail-bk-hash');
    const applyBtn = $('btn-apply-selected-bk');
    const revealBtn = $('btn-reveal-selected-bk');
    const delBtn = $('btn-delete-selected-bk');

    if (!cur) {
      autoTag.classList.add('hidden');
      nameEl.textContent = I18N.t('save.no_snapshot');
      metaEl.textContent = I18N.t('save.no_snapshot_hint');
      hashEl.classList.add('hidden');
      hashEl.textContent = '';
      applyBtn.disabled = true;
      revealBtn.disabled = true;
      delBtn.disabled = true;
      return;
    }

    autoTag.classList.toggle('hidden', !cur.is_auto);
    nameEl.textContent = cur.name;
    const charPart = cur.character_name
      ? `${cur.character_name}${cur.character_level ? ' (Lv.' + cur.character_level + ')' : ''}${cur.ng_label ? ' · ' + cur.ng_label : ''}`
      : '-';
    metaEl.textContent = `${cur.created_at} · ${charPart} · ${cur.size_mb} MB`;
    if (cur.sha256) {
      hashEl.textContent = `SHA-256: ${cur.sha256}`;
      hashEl.classList.remove('hidden');
    } else {
      hashEl.classList.add('hidden');
    }
    applyBtn.disabled = false;
    revealBtn.disabled = false;
    delBtn.disabled = false;
  }

  function renderSaveBackup() {
    if (!state || !state.save_backup) return;
    const sb = state.save_backup;
    $('save-live-path').value = sb.live_save || '';
    $('save-backup-dir').value = sb.backup_dir || '';
    $('chk-auto-startup').checked = !!sb.auto_backup_on_startup;
    $('chk-lock-running').checked = !!sb.lock_while_game_running;

    const snaps = sb.snapshots || [];
    if (!selectedSnapshotId || !snaps.some((s) => s.snapshot_id === selectedSnapshotId)) {
      selectedSnapshotId = snaps[0] ? snaps[0].snapshot_id : '';
    }

    const list = $('save-snapshots-list');
    if (!snaps.length) {
      list.innerHTML = `<div class="muted-label" style="padding:18px 8px;text-align:center;">${escapeHtml(I18N.t('save.empty'))}</div>`;
    } else {
      list.innerHTML = snaps.map((s) => {
        const isSel = s.snapshot_id === selectedSnapshotId;
        const autoPill = s.is_auto ? `<span class="mini-tag tag-ok">${escapeHtml(I18N.t('save.auto_protect'))}</span>` : '';
        return `
          <div class="backup-row ${isSel ? 'selected' : ''}" data-snap-id="${s.snapshot_id}">
            <div class="backup-row-info">
              <div class="backup-row-title">
                <span>${escapeHtml(s.name)}</span>
                ${autoPill}
              </div>
              <div class="backup-meta-mono">${escapeHtml(s.created_at)} · ${escapeHtml(s.character_name || '-')} · ${s.size_mb} MB</div>
            </div>
            <div class="backup-row-actions">
              <button class="inline-chip-btn" data-snap-rename="${s.snapshot_id}" data-snap-name="${escapeHtml(s.name)}" type="button">${escapeHtml(I18N.t('save.btn_rename'))}</button>
            </div>
          </div>`;
      }).join('');

      list.querySelectorAll('.backup-row').forEach((row) => {
        row.addEventListener('click', () => {
          selectedSnapshotId = row.dataset.snapId;
          renderSaveBackup();
        });
      });

      list.querySelectorAll('[data-snap-rename]').forEach((b) => {
        b.addEventListener('click', async (e) => {
          e.stopPropagation();
          const next = await showRenameModal(b.dataset.snapName);
          if (!next || !next.trim()) return;
          const res = await api().rename_save_snapshot(b.dataset.snapRename, next.trim());
          if (res.state) applyState(res.state);
          toast(res.ok ? I18N.t('save.rename_ok') : res.message);
        });
      });
    }

    renderSnapshotDetail(snaps);
  }

  function renderOverlay() {
    if (!state || !state.overlay) return;
    $('chk-topmost').checked = !!state.overlay.topmost;
    $('chk-click-through').checked = !!state.overlay.mini_click_through;
    $('sel-dock-side').value = state.overlay.dock_side || 'right';
    const s = state.overlay.setup || {};
    $('overlay-setup-info').textContent = `GraphicsConfig.xml: ${s.screen_mode || 'unknown'} ${s.resolution || ''} | Window: ${s.game_window_found ? 'Detected' : 'Not running'}`;
  }

  function renderSettings() {
    if (!state || !state.i18n) return;
    $('sel-language').value = state.i18n.preference || 'system';
  }

  function applyState(nextState, opts = {}) {
    if (!nextState) return;
    const prevKind = state && state.drop ? state.drop.file_kind : '';
    const nextKind = nextState.drop ? nextState.drop.file_kind : '';
    state = nextState;
    if (!dropUi.syncedOnce || opts.syncDrop || prevKind !== nextKind) {
      syncDropStateFromBackend(state.drop);
    }
    I18N.apply(state.i18n);
    renderHeader();
    renderOverview();
    renderGuide();
    renderGear();
    renderKeys();
    renderBosses();
    renderDrop();
    renderSaveBackup();
    renderOverlay();
    renderSettings();
  }

  function bindSearchClear(inputId, clearId, renderFn) {
    const inp = $(inputId);
    const clr = $(clearId);
    if (inp) inp.addEventListener('input', renderFn);
    if (clr) {
      clr.addEventListener('click', () => {
        if (inp) {
          inp.value = '';
          inp.focus();
        }
        renderFn();
      });
    }
  }

  function bindEvents() {
    document.querySelectorAll('.nav-item').forEach((btn) => {
      btn.addEventListener('click', () => switchPage(btn.dataset.nav));
    });
    document.querySelectorAll('[data-jump]').forEach((btn) => {
      btn.addEventListener('click', () => switchPage(btn.dataset.jump));
    });
    $('btn-goto-save').addEventListener('click', () => switchPage('save'));
    $('btn-ov-done').addEventListener('click', () => { guideFilter = 'done'; switchPage('guide'); renderGuide(); });
    $('btn-ov-todo').addEventListener('click', () => { guideFilter = 'todo'; switchPage('guide'); renderGuide(); });

    $('btn-refresh').addEventListener('click', async () => api() && applyState(await api().refresh()));
    $('btn-mini-hud').addEventListener('click', () => api() && api().switch_mini());
    $('btn-overlay-mini').addEventListener('click', () => api() && api().switch_mini());
    $('win-min').addEventListener('click', () => api() && api().window_action('minimize'));
    $('win-max').addEventListener('click', () => api() && api().window_action('maximize'));
    $('win-close').addEventListener('click', () => api() && api().window_action('close'));
    $('btn-launch-game').addEventListener('click', async () => {
      if (!api()) return;
      const res = await api().launch_game();
      toast(res.message);
    });

    // Character picker toggle & outside click
    $('char-btn').addEventListener('click', (e) => {
      e.stopPropagation();
      $('char-dropdown').classList.toggle('hidden');
    });
    document.addEventListener('click', (e) => {
      const picker = $('char-picker');
      if (picker && !picker.contains(e.target)) {
        $('char-dropdown').classList.add('hidden');
      }
    });

    // Modals
    $('btn-close-confirm-modal').addEventListener('click', () => closeConfirmModal(false));
    $('btn-cancel-confirm-modal').addEventListener('click', () => closeConfirmModal(false));
    $('btn-ok-confirm-modal').addEventListener('click', () => closeConfirmModal(true));
    $('confirm-modal').addEventListener('click', (e) => { if (e.target === $('confirm-modal')) closeConfirmModal(false); });

    $('btn-close-rename-modal').addEventListener('click', () => closeRenameModal(null));
    $('btn-cancel-rename-modal').addEventListener('click', () => closeRenameModal(null));
    $('btn-confirm-rename-modal').addEventListener('click', () => closeRenameModal($('input-rename-snapshot').value));
    $('input-rename-snapshot').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') closeRenameModal($('input-rename-snapshot').value);
      if (e.key === 'Escape') closeRenameModal(null);
    });
    $('rename-modal').addEventListener('click', (e) => { if (e.target === $('rename-modal')) closeRenameModal(null); });

    // Guide / Gear / Keys / Bosses search & filters
    bindSearchClear('guide-search', 'guide-search-clear', renderGuide);
    $('guide-filters').querySelectorAll('.chip').forEach((c) => {
      c.addEventListener('click', () => {
        guideFilter = c.dataset.filter;
        $('guide-filters').querySelectorAll('.chip').forEach((x) => x.classList.toggle('active', x === c));
        renderGuide();
      });
    });

    bindSearchClear('gear-search', 'gear-search-clear', renderGear);
    $('gear-only-missing').addEventListener('change', renderGear);
    $('gear-filters').querySelectorAll('.chip').forEach((c) => {
      c.addEventListener('click', () => {
        gearCat = c.dataset.cat;
        $('gear-filters').querySelectorAll('.chip').forEach((x) => x.classList.toggle('active', x === c));
        renderGear();
      });
    });

    bindSearchClear('keys-search', 'keys-search-clear', renderKeys);
    $('keys-only-missing').addEventListener('change', renderKeys);
    $('keys-filters').querySelectorAll('.chip').forEach((c) => {
      c.addEventListener('click', () => {
        keyCat = c.dataset.cat;
        $('keys-filters').querySelectorAll('.chip').forEach((x) => x.classList.toggle('active', x === c));
        renderKeys();
      });
    });

    bindSearchClear('boss-search', 'boss-search-clear', renderBosses);
    $('boss-only-remaining').addEventListener('change', renderBosses);
    $('boss-filters').querySelectorAll('.chip').forEach((c) => {
      c.addEventListener('click', () => {
        bossGroup = c.dataset.group;
        $('boss-filters').querySelectorAll('.chip').forEach((x) => x.classList.toggle('active', x === c));
        renderBosses();
      });
    });

    // Drop helper
    $('btn-browse-reg').addEventListener('click', async () => api() && applyState(await api().browse_regulation(), { syncDrop: true }));
    $('drop-reg-path').addEventListener('change', async (e) => api() && applyState(await api().set_regulation_path(e.target.value), { syncDrop: true }));
    $('btn-drop-toggle-path').addEventListener('click', () => {
      dropUi.pathBarForced = !dropUi.pathBarForced;
      renderDrop();
    });

    document.querySelectorAll('#drop-rune-mult-segments .rune-mult-btn').forEach((btn) => {
      btn.addEventListener('click', () => setDropRuneMultiplier(Number(btn.dataset.runeMult)));
    });
    const runeInp = $('drop-rune-multiplier');
    if (runeInp) runeInp.addEventListener('change', () => setDropRuneMultiplier(Number(runeInp.value)));

    document.querySelectorAll('#drop-boss-rem-mult-segments .boss-rem-mult-btn').forEach((btn) => {
      btn.addEventListener('click', () => setDropBossRemMultiplier(Number(btn.dataset.bossRemMult)));
    });
    const bossRemInp = $('drop-boss-rem-multiplier');
    if (bossRemInp) bossRemInp.addEventListener('change', () => setDropBossRemMultiplier(Number(bossRemInp.value)));

    document.querySelectorAll('#page-drop .drop-cat-card').forEach((card) => {
      const cat = card.dataset.cat;
      const toggleExpand = () => {
        dropUi.expandedCat = dropUi.expandedCat === cat ? null : cat;
        renderDropCategories();
      };
      const trigger = card.querySelector('.drop-cat-trigger');
      const hint = card.querySelector('.drop-expand-hint');
      if (trigger) trigger.addEventListener('click', toggleExpand);
      if (hint) hint.addEventListener('click', toggleExpand);

      const sw = card.querySelector('.drop-switch');
      if (sw) {
        sw.addEventListener('click', (e) => {
          e.stopPropagation();
          if (cat === 'enemy') dropUi.enemyEnabled = !dropUi.enemyEnabled;
          else if (cat === 'rune') dropUi.runeEnabled = !dropUi.runeEnabled;
          else if (cat === 'boss-rem') dropUi.bossRemEnabled = !dropUi.bossRemEnabled;
          renderDropCategories();
        });
      }
    });

    $('btn-drop-enable-all').addEventListener('click', async () => {
      dropUi.enemyEnabled = true;
      dropUi.runeEnabled = true;
      dropUi.bossRemEnabled = true;
      renderDropCategories();
      await runDropApply();
    });

    $('btn-drop-disable-all').addEventListener('click', async () => {
      dropUi.enemyEnabled = false;
      dropUi.runeEnabled = false;
      dropUi.bossRemEnabled = false;
      renderDropCategories();
      const d = state && state.drop;
      if (d && (d.file_kind === 'modified' || d.file_kind === 'modified_no_backup')) {
        await runDropRestore();
      }
    });

    $('btn-drop-apply').addEventListener('click', runDropApply);
    $('btn-drop-restore').addEventListener('click', runDropRestore);
    $('btn-drop-gen').addEventListener('click', async () => {
      const enemyOn = Boolean(dropUi.enemyEnabled);
      const runeMult = dropUi.runeEnabled ? Math.max(2, Math.min(99, Number(dropUi.runeMultiplier) || 99)) : 0;
      const bossMult = dropUi.bossRemEnabled ? Math.max(2, Math.min(99, Number(dropUi.bossRemMultiplier) || 2)) : 0;
      if (!enemyOn && !runeMult && !bossMult) {
        toast(I18N.t('drop.need_option'));
        return;
      }
      setDropBusyUI(true, I18N.t('drop.busy'));
      const res = await api().generate_drop_mod_only(enemyOn, runeMult, bossMult);
      setDropBusyUI(false);
      if (res && res.state) applyState(res.state);
      if (res) toast(res.message);
    });
    $('btn-drop-out').addEventListener('click', () => api() && api().open_output_folder());

    // Save backup studio
    $('btn-browse-save').addEventListener('click', async () => api() && applyState(await api().browse_save_file()));
    $('btn-open-save-dir').addEventListener('click', async () => {
      if (!api()) return;
      const res = await api().open_save_folder();
      if (res && !res.ok && res.message) toast(res.message);
    });
    $('btn-browse-bakdir').addEventListener('click', async () => api() && applyState(await api().browse_backup_dir()));
    $('btn-open-bakdir').addEventListener('click', () => api() && api().open_backup_folder());
    $('btn-create-snap').addEventListener('click', async () => {
      if (!api()) return;
      const res = await api().create_save_snapshot($('save-snap-name').value);
      if (res.state) applyState(res.state);
      if (res.ok) {
        $('save-snap-name').value = '';
        if (res.snapshot) selectedSnapshotId = res.snapshot.snapshot_id;
        renderSaveBackup();
        toast(I18N.t('save.created_ok', { name: (res.snapshot && res.snapshot.name) || '' }));
      } else if (res.message) {
        toast(res.message);
      }
    });
    $('btn-apply-selected-bk').addEventListener('click', async () => {
      if (!api() || !selectedSnapshotId || !state || !state.save_backup) return;
      const cur = (state.save_backup.snapshots || []).find((s) => s.snapshot_id === selectedSnapshotId);
      if (!cur) return;
      const ok = await showConfirmModal({
        title: I18N.t('save.confirm_restore_title'),
        body: I18N.t('save.confirm_restore', { name: cur.name }),
        okLabel: I18N.t('save.btn_apply'),
      });
      if (!ok) return;
      const res = await api().restore_save_snapshot(cur.snapshot_id);
      if (res.state) applyState(res.state);
      toast(res.ok ? I18N.t('save.restore_ok') : res.message);
    });
    $('btn-reveal-selected-bk').addEventListener('click', async () => {
      if (!api() || !selectedSnapshotId) return;
      await api().reveal_save_snapshot(selectedSnapshotId);
    });
    $('btn-delete-selected-bk').addEventListener('click', async () => {
      if (!api() || !selectedSnapshotId || !state || !state.save_backup) return;
      const cur = (state.save_backup.snapshots || []).find((s) => s.snapshot_id === selectedSnapshotId);
      if (!cur) return;
      const ok = await showConfirmModal({
        title: I18N.t('save.confirm_delete_title'),
        body: I18N.t('save.confirm_delete', { name: cur.name }),
        okLabel: I18N.t('save.btn_delete'),
        danger: true,
      });
      if (!ok) return;
      const res = await api().delete_save_snapshot(cur.snapshot_id);
      if (res.state) applyState(res.state);
      toast(res.ok ? I18N.t('save.delete_ok') : (res.message || ''));
    });

    $('chk-auto-startup').addEventListener('change', async (e) => applyState(await api().update_save_backup_config({ auto_backup_on_startup: e.target.checked })));
    $('chk-lock-running').addEventListener('change', async (e) => applyState(await api().update_save_backup_config({ lock_while_game_running: e.target.checked })));

    // Overlay, Settings & About
    $('chk-topmost').addEventListener('change', async (e) => applyState(await api().set_overlay_prefs({ topmost: e.target.checked })));
    $('chk-click-through').addEventListener('change', async (e) => applyState(await api().set_overlay_prefs({ mini_click_through: e.target.checked })));
    $('sel-dock-side').addEventListener('change', async (e) => applyState(await api().set_overlay_prefs({ dock_side: e.target.value })));
    $('btn-cfg-xml').addEventListener('click', async () => { const r = await api().configure_graphics_xml(); if (r.state) applyState(r.state); toast(r.message); });
    $('btn-apply-borderless').addEventListener('click', async () => { const r = await api().apply_borderless(); if (r.state) applyState(r.state); toast(r.message); });
    $('btn-restore-windowed').addEventListener('click', async () => { const r = await api().restore_windowed(); if (r.state) applyState(r.state); toast(r.message); });
    $('sel-language').addEventListener('change', async (e) => applyState(await api().set_language(e.target.value)));
    $('btn-open-maingamers').addEventListener('click', () => api() && api().open_external_url('https://maingamers.com'));
  }

  window.__onBackendState = (next) => applyState(next);

  async function init() {
    bindEvents();
    if (api()) {
      const initial = await api().get_state();
      applyState(initial);
      if (initial && initial.initial_tab) switchPage(initial.initial_tab);
    }
  }

  window.addEventListener('pywebviewready', init);
  if (api()) init();
})();
