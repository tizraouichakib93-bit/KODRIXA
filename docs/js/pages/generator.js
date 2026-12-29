/* KODRIXA · Code Generator page controller */
(function () {
  'use strict';
  const K = window.KX;
  const { $, toast, sleep, escapeHtml } = K.core;
  K.ui.injectChrome();
  K.ui.mountModeNote($('#modeNote'));

  const urlParams = new URLSearchParams(location.search);
  const initialLang = K.languages.byId[urlParams.get('lang')] ? urlParams.get('lang') : 'python';
  const langDd = K.dropdown.create($('#genLang'), { value: initialLang, onChange: (id) => { if (editor) editor.setLanguage(id); scheduleSave(); } });
  let editor = null;
  const stateEl = $('#genState'), wrapEl = $('#genEditorWrap'), notesEl = $('#genNotes');
  const desc = $('#genDesc');
  const projectSelect = $('#genProjectSelect');
  const saveStatus = $('#genSaveStatus');
  const revisionSelect = $('#genRevisionSelect');
  const restoreRevisionButton = $('#genRestoreRevision');
  let currentProject = null;
  let saveTimer = null;
  let saving = false;
  let pendingSave = false;
  let loadingProject = false;
  if (urlParams.get('prompt')) desc.value = urlParams.get('prompt');
  desc.addEventListener('input', scheduleSave);

  function setSaveStatus(message) { if (saveStatus) saveStatus.textContent = message; }
  function projectTitle() {
    const first = (desc.value.trim().split(/[\r\n.!?]/)[0] || 'Untitled project').trim();
    return first.slice(0, 120) || 'Untitled project';
  }
  function renderProjects(projects) {
    if (!projectSelect) return;
    const selected = currentProject ? String(currentProject.id) : '';
    projectSelect.innerHTML = '<option value="">New project</option>' + projects.map((p) =>
      '<option value="' + escapeHtml(String(p.id)) + '">' + escapeHtml(p.title) + '</option>'
    ).join('');
    projectSelect.value = selected;
  }
  async function refreshRevisions() {
    if (!currentProject || !revisionSelect) {
      revisionSelect.innerHTML = '<option value="">No versions</option>';
      revisionSelect.disabled = true;
      restoreRevisionButton.disabled = true;
      return;
    }
    try {
      const revisions = (await K.api.workspace.revisions(currentProject.id))
        .filter((revision) => revision.version < currentProject.version);
      revisionSelect.innerHTML = '<option value="">Choose previous version…</option>' + revisions.map((revision) =>
        '<option value="' + revision.version + '">v' + revision.version + ' · ' +
        escapeHtml(new Date(revision.created_at * 1000).toLocaleString()) + '</option>'
      ).join('');
      revisionSelect.disabled = revisions.length === 0;
      restoreRevisionButton.disabled = true;
    } catch (error) {
      revisionSelect.innerHTML = '<option value="">Versions unavailable</option>';
      revisionSelect.disabled = true;
      restoreRevisionButton.disabled = true;
    }
  }
  async function refreshProjects() {
    const user = await K.api.getSession();
    if (!user) { setSaveStatus('Sign in to sync projects across devices.'); return; }
    try {
      const projects = await K.api.workspace.list();
      renderProjects(projects);
      setSaveStatus(projects.length ? 'Projects synced to your account.' : 'Your first project will be saved automatically.');
    } catch (error) { setSaveStatus(error.message || 'Project sync is unavailable.'); }
  }
  async function persistProject() {
    if (loadingProject || !editor) return;
    if (saving) { pendingSave = true; return; }
    clearTimeout(saveTimer);
    saveTimer = null;
    if (currentProject &&
        currentProject.description === desc.value &&
        currentProject.language === langDd.getValue() &&
        currentProject.code === editor.getValue()) {
      setSaveStatus('Saved · version ' + currentProject.version);
      return;
    }
    saving = true;
    pendingSave = false;
    setSaveStatus('Saving…');
    try {
      const saved = await K.api.workspace.save({
        id: currentProject ? currentProject.id : undefined,
        version: currentProject ? currentProject.version : undefined,
        title: currentProject ? currentProject.title : projectTitle(),
        description: desc.value.slice(0, 20000),
        language: langDd.getValue(),
        code: editor.getValue()
      });
      currentProject = saved;
      renderProjects(await K.api.workspace.list());
      await refreshRevisions();
      setSaveStatus('Saved · version ' + saved.version);
    } catch (error) {
      setSaveStatus(error.message || 'Save failed.');
      if (error.message && /changed elsewhere/i.test(error.message)) {
        toast('This project changed on another device. Reload it before continuing.', { tone: 'warn' });
      }
    } finally {
      saving = false;
      if (pendingSave) scheduleSave();
    }
  }
  function scheduleSave() {
    if (loadingProject || !editor) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(persistProject, 900);
    setSaveStatus('Changes pending…');
  }
  async function openProject(id) {
    if (!id) {
      currentProject = null;
      loadingProject = true;
      desc.value = '';
      if (editor) { editor.setValue(''); editor.setFilename('generated.' + K.languages.get(langDd.getValue()).ext); }
      loadingProject = false;
      setSaveStatus('New project · it will save as you edit.');
      await refreshRevisions();
      return;
    }
    try {
      loadingProject = true;
      const project = await K.api.workspace.get(id);
      if (!project) throw new Error('Project not found.');
      currentProject = project;
      desc.value = project.description || '';
      langDd.setValue(project.language);
      if (!editor) {
        editor = K.editor.create(wrapEl, { language: project.language, value: project.code, filename: project.title + '.' + K.languages.get(project.language).ext, onChange: scheduleSave });
      } else {
        editor.setLanguage(project.language);
        editor.setFilename(project.title + '.' + K.languages.get(project.language).ext);
        editor.setValue(project.code);
      }
      wrapEl.hidden = false;
      stateEl.innerHTML = '';
      notesEl.textContent = 'Opened saved project · version ' + project.version;
      loadingProject = false;
      setSaveStatus('Project loaded from your account.');
      await refreshRevisions();
    } catch (error) {
      loadingProject = false;
      setSaveStatus(error.message || 'Could not open project.');
    }
  }
  if (projectSelect) projectSelect.addEventListener('change', () => openProject(projectSelect.value));
  if (revisionSelect) revisionSelect.addEventListener('change', () => {
    restoreRevisionButton.disabled = !revisionSelect.value;
  });
  if (restoreRevisionButton) restoreRevisionButton.addEventListener('click', async () => {
    if (!currentProject || !revisionSelect.value || !editor) return;
    const selectedVersion = Number(revisionSelect.value);
    if (!Number.isSafeInteger(selectedVersion) || selectedVersion < 1) return;
    clearTimeout(saveTimer);
    loadingProject = true;
    restoreRevisionButton.disabled = true;
    setSaveStatus('Restoring version…');
    try {
      const revision = await K.api.workspace.revision(currentProject.id, selectedVersion);
      const saved = await K.api.workspace.save({
        id: currentProject.id, version: currentProject.version,
        title: revision.title, description: revision.description,
        language: revision.language, code: revision.code
      });
      currentProject = saved;
      desc.value = revision.description || '';
      langDd.setValue(revision.language);
      editor.setLanguage(revision.language);
      editor.setFilename(revision.title + '.' + K.languages.get(revision.language).ext);
      editor.setValue(revision.code);
      renderProjects(await K.api.workspace.list());
      setSaveStatus('Restored as new version ' + saved.version);
    } catch (error) {
      setSaveStatus(error.message || 'Could not restore this version.');
    } finally {
      loadingProject = false;
      await refreshRevisions();
    }
  });
  $('#genNewProject').addEventListener('click', () => {
    currentProject = null;
    projectSelect.value = '';
    openProject('');
  });
  refreshProjects();

  // quick language chips (C featured first)
  $('#genLangChips').innerHTML = ['c', 'python', 'javascript', 'cpp', 'java'].map((id) => {
    const L = K.languages.get(id);
    return '<button type="button" class="chip" data-lang="' + id + '">' + (id === 'c' ? '★ ' : '') + L.name + '</button>';
  }).join('');
  $('#genLangChips').addEventListener('click', (e) => {
    const b = e.target.closest('[data-lang]'); if (!b) return;
    langDd.setValue(b.dataset.lang); if (editor) editor.setLanguage(b.dataset.lang);
  });
  function updateCount() { $('#genCount').textContent = desc.value.length + ' chars'; }
  desc.addEventListener('input', updateCount); updateCount();

  K.ui.showEmpty(stateEl, 'Your code appears here', 'Choose from the 15 supported languages and describe what you want to build. Local demo patterns cover common requests; Live AI can provide more complete code.');
  K.ui.bindCopy($('#genCopy'), () => editor ? editor.getValue() : '');
  K.ui.bindDownload($('#genDownload'), () => editor ? editor.getValue() : '', () => editor ? editor.getFilename() : 'code.txt');

  async function run() {
    const text = desc.value.trim();
    const lang = langDd.getValue();
    if (!text) { toast('Describe what you want to build first.', { tone: 'warn' }); K.ui.showError(stateEl, 'The description is empty. Add a sentence or two describing the program you want.', run); wrapEl.hidden = true; return; }
    wrapEl.hidden = true; notesEl.innerHTML = '';
    K.ui.showLoading(stateEl, 'Composing ' + K.languages.get(lang).name + ' code…');
    $('#genRun').disabled = true;
    await sleep(420);
    try {
      let code = null, notes = [];
      if (K.api.isLive()) {
        const r = await K.api.call('generate', { description: text, language: lang });
        code = r.code;
        notes = ['Source: live AI backend'].concat(Array.isArray(r.notes) ? r.notes : []);
      } else {
        const r = K.generate.run(text, lang);
        if (!r.supported) {
          $('#genRun').disabled = false;
          const why = (r.notes && r.notes[0]) || 'The local engine could not compose code from this description.';
          K.ui.showError(stateEl, why + ' Connect the AI backend for fully open-ended generation.', run);
          return;
        }
        code = r.code; notes = r.notes;
      }
      notes.push('KODRIXA did not compile or execute this code. Verify it with the target language toolchain.');
      if (!editor) { editor = K.editor.create(wrapEl, { language: lang, value: code, filename: 'generated.' + K.languages.get(lang).ext, onChange: scheduleSave }); }
      else { editor.setLanguage(lang); editor.setFilename('generated.' + K.languages.get(lang).ext); editor.setValue(code); }
      await persistProject();
      stateEl.innerHTML = ''; wrapEl.hidden = false;
      notesEl.innerHTML = '<div class="note-box"><strong>How this was built:</strong> ' + notes.map(escapeHtml).join(' · ') + '</div>';
      K.core.announce('Code generated in ' + K.languages.get(lang).name);
      toast('Generated ' + K.languages.get(lang).name + ' code.', { tone: 'ok' });
    } catch (err) {
      K.ui.showError(stateEl, err.message || 'The backend request failed.', run);
    }
    $('#genRun').disabled = false;
  }
  $('#genRun').addEventListener('click', run);
})();