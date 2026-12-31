const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');

// Compile the actual source in memory, with controlled service/hook boundaries.
// No credentials, live writes, workflows or paid-provider calls are used by these tests.
function load(relative, mocks = {}) {
  const filename = path.resolve(__dirname, '..', relative);
  const source = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const mod = { exports: {} };
  const localRequire = (name) => {
    if (Object.hasOwn(mocks, name)) return mocks[name];
    if (name.startsWith('@/lib/') && fs.existsSync(path.resolve(__dirname, '..', name.slice(2) + '.ts'))) return load(name.slice(2) + '.ts', mocks);
    if (name === '@/lib/scene-repair') return load('lib/scene-repair.ts');
    return require(name);
  };
  new Function('require', 'module', 'exports', source)(localRequire, mod, mod.exports);
  return mod.exports;
}

function harness(relative, apiData, extraMocks = {}, exportName = 'default', props) {
  const states = [];
  const requests = [];
  let cursor = 0;
  const ui = {
    useApi: (url) => ({ data: typeof apiData === 'function' ? apiData(url) : apiData, loading: false, error: '', refresh: async () => {}, setData: () => {} }),
    postJson: async (url, payload) => { requests.push({ url, payload }); },
    Notice: 'notice', Loading: 'loading', PageHeader: 'header', StatusPill: 'status',
    useTabs: (items, fallback) => ({ active: fallback || items[0].id, select() {}, prefix: 'tab' }),
    TabList: 'tab-list', TabPanel: 'tab-panel',
  };
  const page = load(relative, {
    react: { useEffect: () => {}, useRef: current => ({ current }), useMemo: (build) => build(), useState: (initial) => { const i = cursor++; if (!(i in states)) states[i] = initial; return [states[i], (v) => { states[i] = typeof v === 'function' ? v(states[i]) : v; }]; } },
    '@/components/ui': ui,
    '@/components/app-shell': { AppShell: 'shell' },
    '@/components/actions-history': { ActionsHistory: 'actions-history' },
    '@/components/authored-intake': { AuthoredIntake: 'authored-intake' },
    '@/components/lesson-editor': { LessonEditor: 'lesson-editor' },
    '@/components/run-estimate-panel': { RunEstimatePanel: 'run-estimate-panel' },
    ...extraMocks,
  })[exportName];
  function render() { cursor = 0; return page(props); }
  function nodes(root, predicate) {
    const found = [];
    function visit(node) {
      if (Array.isArray(node)) return node.forEach(visit);
      if (!node || typeof node !== 'object') return;
      if (predicate(node)) found.push(node);
      visit(node.props?.children);
    }
    visit(root); return found;
  }
  return { render, nodes, requests };
}

test('AI episode JSON validates every scene and preserves the full draft', () => {
  const { parseEpisode } = load('lib/episode-import.ts');
  const { example } = load('lib/episode-examples.ts');
  const raw = fs.readFileSync(path.resolve(__dirname, '../../docs/episode-example.json'), 'utf8');
  assert.deepEqual(parseEpisode('```json\n' + raw + '\n```', false).draft, example);
  assert.throws(() => parseEpisode('{', false), /Invalid JSON/);
  const broken = structuredClone(example);
  delete broken.scenes[1].chapter;
  assert.throws(() => parseEpisode(JSON.stringify(broken), false), /Scene 2.*chapter/);
  assert.throws(() => parseEpisode(JSON.stringify({ ...example, preset: 'kids_story' }), false), /Made for Kids/);
});

test('both template downloads preserve scene add-ons through the queue and match the AI prompts', () => {
  const { episodeTemplate } = load('lib/episode-examples.ts');
  const { parseEpisode } = load('lib/episode-import.ts');
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const doc = name => fs.readFileSync(path.resolve(__dirname, '../../docs', name), 'utf8').replaceAll('\r\n', '\n').trim();
  for (const mode of ['cinematic', 'sound']) {
    const { json, prompt, filename } = episodeTemplate(mode);
    assert.equal(doc(filename), json);
    assert.equal(doc(mode === 'sound' ? 'story-sound-ai-prompt.txt' : 'story-ai-prompt.txt'), prompt);
    assert.ok(prompt.includes(json));
    const { draft } = parseEpisode(json, false);
    const submission = authoredQueueEntry(draft, 'sample', false).content_submission;
    assert.deepEqual(submission.scenes, draft.scenes);
    assert.deepEqual(submission.story_bible, draft.story_bible);
    assert.deepEqual(submission.story_profile, draft.story_profile);
    assert.deepEqual(submission.directions, draft.directions);
  }
});

test('import explains broken scene anchors and unsupported scene fields', () => {
  const { example, soundExample } = load('lib/episode-examples.ts');
  const { parseEpisode } = load('lib/episode-import.ts');
  const check = draft => parseEpisode(JSON.stringify(draft), false);
  example.scenes[1].shot_plan[0].anchor = 'missing';
  assert.throws(() => check(example), /Scene 2.*shot_plan.*anchor/);
  example.scenes[1].shot_plan[0].anchor = 'लगाया। दीदी';
  assert.throws(() => check(example), /Scene 2.*speaker turn/);
  soundExample.scenes[0].visual_pool = [];
  assert.throws(() => check(soundExample), /Scene 1.*visual_pool/);
  delete soundExample.scenes[0].visual_pool;
  soundExample.directions[1].cues[1].occurrence = 3;
  assert.throws(() => check(soundExample), /Scene 2.*occurrence/);
});

test('pooled scenes reject missing frames, duplicate IDs, unvoiced speakers and imported filenames', () => {
  const { example } = load('lib/episode-examples.ts');
  const { parseEpisode } = load('lib/episode-import.ts');
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  for (const change of [
    scene => { scene.shot_plan[0].visual_id = 'absent'; },
    scene => { scene.visual_pool[0].visual_id = scene.visual_pool[1].visual_id; },
    scene => { scene.visual_pool[1].speaker = 'unknown'; },
    scene => { scene.visual_pool[0].image_file = 'private.png'; },
  ]) {
    const draft = structuredClone(example);
    change(draft.scenes[1]);
    assert.throws(() => parseEpisode(JSON.stringify(draft), false), /Scene 2/);
    assert.equal(authoredQueueEntry(draft, 'test', false), null);
  }
  assert.equal(authoredQueueEntry(example, 'test', false, 'en'), null);
});

test('import retries after a queue failure and clears JSON only on success', async () => {
  const { example } = load('lib/episode-examples.ts');
  const calls = [];
  let refreshed = 0;
  const { render, nodes } = harness('components/authored-intake.tsx', null, {
    '@/components/ui': {
      useApi: () => ({}), Notice: 'notice',
      postJson: async (url, data) => {
        calls.push([url, data]);
        if (calls.length === 1) throw new Error('Offline');
        return { episodeId: 'ep_test' };
      },
    },
    '@/components/cue-editor': {}, '@/components/story-concepts': {}, '@/components/story-profile-fields': {},
    '@/components/story-bible-editor': { StoryBibleEditor: 'story-bible-editor', cleanBible: (bible) => bible, emptyBible: () => ({}) },
    '@/components/part-planner': { PartPlanner: 'part-planner' },
  }, 'AuthoredIntake', { onSave: async () => { refreshed++; } });
  const paste = () => nodes(render(), n => n.props.placeholder?.startsWith('Paste your complete'))[0].props;
  const submit = () => nodes(render(), n => n.props.children === 'Import and add to queue')[0].props;
  const download = () => nodes(render(), n => n.props.download)[0].props;
  assert.equal(download().download, 'episode-example.json');
  nodes(render(), n => n.type === 'select' && n.props.value === 'cinematic')[0].props.onChange({ target: { value: 'sound' } });
  assert.equal(download().download, 'episode-sound-example.json');
  const soundJson = decodeURIComponent(download().href.split(',')[1]);
  assert.ok(nodes(render(), n => n.props['aria-label'] === 'AI prompt')[0].props.value.includes(soundJson));
  assert.equal(submit().disabled, true);
  const value = JSON.stringify(example);
  const fileInput = nodes(render(), n => n.props.type === 'file')[0].props;
  fileInput.onChange({ target: { files: [{ size: value.length, text: async () => value }] } });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(paste().value, value);
  assert.equal(calls.length, 0);
  paste().onChange({ target: { value } });
  for (const expected of [value, '']) {
    assert.equal(submit().disabled, false);
    submit().onClick();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(paste().value, expected);
  }
  assert.equal(refreshed, 1);
  assert.deepEqual(calls, Array(2).fill(['/api/authored', example]));
});

test('audio catalog looks up the packaged file and supports repositories before the source move', async () => {
  const paths = [];
  const track = { track: 'Night Train', artist: 'Artist' };
  const content = Buffer.from(JSON.stringify({ music: { suspense: [track, track] } })).toString('base64');
  const packaged = '/repos/owner/repo/contents/src/foliocase/audio/youtube_audio_library.json';
  const previous = '/repos/owner/repo/contents/src/youtube_audio_library.json';
  let preMigration = false;
  const { expectedMusicFiles } = load('lib/audio-library.ts', {
    '@/lib/github': {
      repositoryPath: () => 'owner/repo',
      githubFetch: async (url) => {
        paths.push(url);
        if (preMigration && url === packaged) throw new Error('GitHub API 404: file not found');
        return { content };
      },
    },
  });
  assert.deepEqual([...await expectedMusicFiles()], ['Night Train - Artist.mp3']);
  assert.deepEqual(paths, [packaged]);
  preMigration = true;
  assert.deepEqual([...await expectedMusicFiles()], ['Night Train - Artist.mp3']);
  assert.deepEqual(paths, [packaged, packaged, previous]);
});

test('scoped lesson approval matches the Python writer fingerprint', () => {
  const { approveLesson } = load('lib/lesson-approval.ts');
  const lesson = { id: 'poem-1', stage: 'opening', instruction: 'पहली पंक्ति से शुरू करें।',
    rationale: 'Clear opening', episode_ids: ['ep_rain_p1'], format: 'poetry', language: 'hi' };
  assert.equal(approveLesson(lesson, 'Editor').approval.sha256, '27e75105e8b6df5aed5e6fb6c56733d0695af53c0d6dffd68e3f360bcd0e0c6d');
  assert.equal(approveLesson(lesson, ''), null);
  assert.equal(approveLesson({ ...lesson, episode_ids: [] }, 'Editor'), null);
});

test('saving untouched editorial lessons preserves the loaded rules', async () => {
  const lessons = [{ rule: 'Do not invent citations' }];
  const h = harness('app/queue/page.tsx', { books: { queue: [] }, lessons });
  const save = h.nodes(h.render(), (n) => n.type === 'button' && n.props.children === 'Save lessons')[0];
  await save.props.onClick();
  assert.deepEqual(h.requests[0].payload, { action: 'saveLessons', lessons });
});

test('empty lesson edits stay empty and cannot silently erase rules', async () => {
  const h = harness('app/queue/page.tsx', { books: { queue: [] }, lessons: ['keep me'] });
  h.nodes(h.render(), (n) => n.props?.className === 'json-editor')[0].props.onChange({ target: { value: '' } });
  const tree = h.render();
  assert.equal(h.nodes(tree, (n) => n.props?.className === 'json-editor')[0].props.value, '');
  await h.nodes(tree, (n) => n.type === 'button' && n.props.children === 'Save lessons')[0].props.onClick();
  assert.equal(h.requests.length, 0);
});

test('queue links only pending parts to M1 and never starts a workflow on navigation', () => {
  const h = harness('app/queue/page.tsx', { books: { queue: [
    { id: 'authored_1', status: 'pending', title: 'Imported story' },
    { id: 'book_1', status: 'pending', parts_done: 1, parts_total: 3 },
    { id: 'done', status: 'buffered' }, { id: 'stale', status: 'pending', parts_done: 1, parts_total: 1 },
  ] } });
  assert.deepEqual(h.nodes(h.render(), n => n.props?.href?.startsWith('/commands?m1_episode=')).map(n => n.props.href),
    ['/commands?m1_episode=ep_authored_1_p1', '/commands?m1_episode=ep_book_1_p2']);
  assert.equal(h.requests.length, 0);
});

test('Drive episode and scene choices dispatch only inputs for the selected action', async () => {
  const episode = 'ep_book_014_p1';
  const driveFolder = 'buffer-folder-14';
  const code = 'a'.repeat(64);
  const urls = [];
  const data = (url) => {
    urls.push(url);
    if (!url) return null;
    if (url.endsWith('music=true')) return { tracks: [{ id: 'music-fixture-01', name: 'Dark Piano.mp3' }] };
    if (url.includes('&id=')) return { scenes: [{ id: 3, chapter: 'Choice' }], approvals: [{ code, title: 'Reviewed title' }] };
    return { items: [{ id: driveFolder, episode, title: 'Selected book' }] };
  };
  const form = (stage) => harness('components/pipeline-run-form.tsx', data, {}, 'PipelineRunForm', { stage });
  const field = (h, label) => h.nodes(h.render(), (n) => n.props?.label === label)[0]?.props;
  const set = (h, label, value) => field(h, label).onChange(value);
  const run = (h) => h.render().props.onSubmit({ preventDefault() {} });
  const originalWindow = global.window;
  global.window = { dispatchEvent() {} };
  try {
    const m2 = form('m2');
    set(m2, 'Episode', episode);
    set(m2, 'Voice provider', 'edge-tts');
    await run(m2);
    set(m2, 'Render action', 'preview');
    assert.equal(field(m2, 'Episode').value, '');
    assert.ok(field(m2, 'Background music').options.some(([value, name]) => value === 'file:music-fixture-01' && name === 'Dark Piano.mp3'));
    set(m2, 'Background music', 'file:music-fixture-01');
    await run(m2);
    assert.equal(m2.requests.length, 1);
    set(m2, 'Episode', episode);
    await run(m2);
    for (const [index, mode] of ['prod', 'preview'].entries()) {
      assert.deepEqual(m2.requests[index].payload, { workflow: 'm2_render_upload.yml', inputs: {
        mode, episode, voice_provider: 'edge-tts', narrator_avatar: 'auto',
        ...(mode === 'preview' ? { background_music: 'file:music-fixture-01' } : {}),
      } });
    }
    set(m2, 'Render action', 'trial');
    set(m2, 'Episode folder', 'buffer');
    set(m2, 'Episode', episode);
    assert.deepEqual(field(m2, 'Trial scene').options, [['', 'Whole episode'], ['3', 'Scene 3 · Choice']]);
    assert.ok(urls.includes(`/api/workflow-options?section=buffer&id=${driveFolder}&trial=true`));
    await run(m2);
    set(m2, 'Trial scene', '3');
    await run(m2);
    for (const [index, scene] of ['', '3'].entries()) {
      assert.deepEqual(m2.requests[index + 2].payload.inputs, { mode: 'trial', trial_episode: episode,
        trial_scene: scene, trial_art: 'reuse', narrator_avatar: 'auto' });
    }
    set(m2, 'Trial output', 'takelab');
    await run(m2);
    assert.deepEqual(m2.requests[4].payload.inputs, { mode: 'trial', trial_episode: episode,
      trial_scene: '3', trial_art: 'reuse', narrator_avatar: 'auto', trial_takelab: true });
    set(m2, 'Trial scene', '');
    assert.equal(field(m2, 'Trial output'), undefined);
    set(m2, 'Render action', 'approve');
    set(m2, 'Episode', episode);
    await run(m2);
    assert.equal(m2.requests.length, 5);
    set(m2, 'Saved preview title', code);
    await run(m2);
    assert.deepEqual(m2.requests[5], { url: '/api/episodes', payload: { action: 'approvePreview', id: driveFolder, code } });

    const m1 = form('m1');
    set(m1, 'Draft action', 'refresh');
    set(m1, 'Episode', episode);
    set(m1, 'Artwork to refresh', 'scene:3');
    await run(m1);
    assert.deepEqual(m1.requests[0].payload.inputs, { refresh_episode: episode, refresh_scene: '3' });
    set(m1, 'Draft action', 'selected');
    await run(m1);
    assert.ok(urls.includes('/api/workflow-options?section=queue'));
    assert.equal(m1.requests.length, 1);
    set(m1, 'Episode', episode);
    await run(m1);
    assert.deepEqual(m1.requests[1].payload.inputs, { episode, editorial_review: 'report' });
    set(m1, 'Draft action', 'draft');
    await run(m1);
    assert.deepEqual(m1.requests[2].payload.inputs, { editorial_review: 'report' });
    const linked = harness('components/pipeline-run-form.tsx', data, {}, 'PipelineRunForm', { stage: 'm1', initialEpisode: episode });
    assert.equal(field(linked, 'Episode').value, episode);
    assert.equal(linked.requests.length, 0);
    await run(linked);
    assert.deepEqual(linked.requests[0].payload.inputs, { episode, editorial_review: 'report' });
  } finally { global.window = originalWindow; }
});

test('ideation accepts a standalone brief and uses only its dedicated key', async () => {
  const { POST } = load('app/api/ideation/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }) },
  });
  const beforeFetch = global.fetch;
  const before = process.env.GEMINI_IDEATION_API_KEY;
  const beforeProd = process.env.GEMINI_API_KEY;
  const calls = [];
  process.env.GEMINI_API_KEY = 'normal-production-key';
  const request = () => new Request('http://localhost/api/ideation', { method: 'POST', body: JSON.stringify({ brief: 'A story about an overlooked decision' }) });
  const angle = { title: 'One Decision', hook: 'उसने मौका क्यों छोड़ा?', audiencePayoff: 'A clear way to weigh a decision',
    beats: ['Show the choice', 'Show the consequence', 'Return to the opening'], researchQuestions: ['Is the chronology supported?'] };
  try {
    delete process.env.GEMINI_IDEATION_API_KEY;
    global.fetch = async (url, init) => {
      calls.push({ url, init });
      if (calls.length === 1) return new Response('', { status: 429 });
      const angles = [angle, { ...angle, title: 'An Unexpected Result', hook: 'उस फैसले के बाद क्या बदला?' },
        { ...angle, title: 'The Cost of Waiting', hook: 'क्या इंतज़ार करना भी एक फैसला था?' }];
      return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify({ angles }) }] } }] });
    };
    assert.equal((await POST(request())).status, 503);
    assert.equal(calls.length, 0);
    process.env.GEMINI_IDEATION_API_KEY = 'separate-test-key';
    const response = await POST(request());
    assert.equal(response.status, 200);
    const data = await response.json();
    assert.equal(data.model, 'gemini-3.5-flash-lite');
    assert.equal(data.angles.length, 3);
    assert(calls[0].url.includes('gemini-3.8-flash'));
    assert(calls.every(({ init }) => init.headers['x-goog-api-key'] === 'separate-test-key'));
  } finally {
    global.fetch = beforeFetch;
    if (before === undefined) delete process.env.GEMINI_IDEATION_API_KEY; else process.env.GEMINI_IDEATION_API_KEY = before;
    if (beforeProd === undefined) delete process.env.GEMINI_API_KEY; else process.env.GEMINI_API_KEY = beforeProd;
  }
});

test('advisory dispatch targets the saved episode and performs no Drive write', async () => {
  const calls = [];
  const { POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (error) => { throw error; } },
    '@/lib/github': { dispatchWorkflow: async (...args) => { calls.push(args); } },
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }), listFiles: async () => [{ id: 'episode' }],
      getNamedJson: async () => ({ data: { episode_id: 'ep_saved_p1' } }),
      putFile: () => { throw new Error('Advisory dispatch must not write to Drive'); },
    },
  });
  const response = await POST(new Request('http://localhost/api/drive', { method: 'POST', body: JSON.stringify({
    action: 'requestAdvisoryReview', id: 'episode', episodeName: 'ep_wrong_p1',
  }) }));
  assert.equal(response.status, 202);
  assert.deepEqual(calls, [['m1_write_buffer.yml', { review_episode: 'ep_saved_p1' }]]);
});

test('evidence recheck opens the saved hold in report mode without editing the narration', async () => {
  const calls = [];
  const draft = { episode_id: 'ep_saved_p1', status: 'awaiting_visuals', editorial_review: { claim_hold: true } };
  const { POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (error) => { throw error; } },
    '@/lib/github': { dispatchWorkflow: async (...args) => { calls.push(args); } },
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }), listFiles: async () => [{ id: 'episode' }],
      getNamedJson: async () => ({ data: draft }), putFile: () => { throw new Error('Evidence recheck must not edit Drive'); },
    },
  });
  const request = () => new Request('http://localhost/api/drive', { method: 'POST', body: JSON.stringify({
    action: 'requestEvidenceReview', id: 'episode', episodeName: 'ep_wrong_p1',
  }) });
  assert.equal((await POST(request())).status, 202);
  draft.youtube_upload = { approved_preview_sha256: 'preview' };
  assert.equal((await POST(request())).status, 409);
  assert.deepEqual(calls, [['m1_write_buffer.yml', { review_episode: 'ep_saved_p1', editorial_review: 'report' }]]);
});

test('scene repair sends the finding and editor direction, tries a fallback model, and returns only the proposal', async () => {
  const { POST } = load('app/api/scene-repair/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }) },
  });
  const before = [process.env.GEMINI_IDEATION_API_KEY, process.env.GEMINI_API_KEY, global.fetch];
  process.env.GEMINI_IDEATION_API_KEY = 'dedicated-key';
  process.env.GEMINI_API_KEY = 'fallback-key';
  const calls = [];
  const packet = { sceneId: 2, issue: 'Unlabeled example', instruction: 'Keep the dialogue intact.',
    storyDisclosure: 'original_example',
    segments: [{ text: 'फोन बजा।', speaker: 'narrator' }, { text: 'क्या हुआ?', speaker: 'meera' }] };
  let after = 'तभी फोन बजा।';
  global.fetch = async (url, init) => {
    calls.push([url, init]);
    if (calls.length === 1) return new Response(null, { status: 503 });
    return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [
      { thought: true, text: 'internal' },
      { text: JSON.stringify({ patches: [{ segment: 1, before: 'फोन बजा।', after }],
        summary: 'Tightened the action.' }) },
    ] } }] });
  };
  const generate = (body = packet) => POST(new Request('http://localhost/api/scene-repair', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }));
  try {
    assert.equal((await generate({ ...packet, quotedLine: 'यह लाइन अब नहीं है।' })).status, 409);
    assert.equal(calls.length, 0);
    const response = await generate();
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), { model: 'gemini-3.8-flash',
      segments: ['तभी फोन बजा।', 'क्या हुआ?'], summary: 'Tightened the action.' });
    assert.equal(calls.length, 2);
    for (const [, init] of calls) {
      assert.equal(init.headers['x-goog-api-key'], 'dedicated-key');
      const request = JSON.parse(init.body);
      const scene = JSON.parse(request.contents[0].parts[0].text);
      assert.equal(scene.issue, packet.issue);
      assert.equal(scene.storyDisclosure, packet.storyDisclosure);
      assert.equal(scene.instruction, packet.instruction);
      assert.deepEqual(scene.segments, packet.segments);
      assert.equal(request.generationConfig.responseJsonSchema.properties.patches.items.properties.segment.maximum, 2);
      assert.equal(init.body.includes('fallback-key'), false);
    }
    delete process.env.GEMINI_IDEATION_API_KEY;
    const fallback = await generate();
    assert.equal(fallback.status, 200);
    assert.equal(calls.at(-1)[1].headers['x-goog-api-key'], 'fallback-key');
    after = 'सोचिए, एक काल्पनिक कहानी में फोन बजा।';
    assert.equal((await generate()).status, 422);
  } finally {
    if (before[0] === undefined) delete process.env.GEMINI_IDEATION_API_KEY; else process.env.GEMINI_IDEATION_API_KEY = before[0];
    if (before[1] === undefined) delete process.env.GEMINI_API_KEY; else process.env.GEMINI_API_KEY = before[1];
    global.fetch = before[2];
  }
});

test('localized repair preserves other sentences and rejects stale, repeated or broader rewrites', () => {
  const { applyScenePatches } = load('lib/scene-repair.ts');
  const original = ['मीरा की दुकान खाली थी। अचानक फोन बजा।', 'क्या हुआ?'];
  const patch = { segment: 1, before: 'अचानक फोन बजा।', after: 'तभी फोन बजा।' };
  assert.deepEqual(applyScenePatches(original, [patch], 'अचानक फोन बजा।'), ['मीरा की दुकान खाली थी। तभी फोन बजा।', 'क्या हुआ?']);
  assert.equal(applyScenePatches(original, [patch], 'दुकान खाली थी'), null);
  assert.equal(applyScenePatches(original, [{ ...patch, before: original[0] }]), null);
  assert.equal(applyScenePatches(['फोन बजा। फिर फोन बजा।'], [{ ...patch, before: 'फोन बजा' }]), null);
  assert.equal(applyScenePatches(original, [patch, patch]), null);
  assert.equal(applyScenePatches(original, [{ ...patch, segment: 2, before: 'क्या हुआ?', after: '' }]), null);
  assert.deepEqual(applyScenePatches(original, []), original);
});

test('applying a repair closes the modal and stages it until the toolbar save', () => {
  const scene = { scene_id: 2, narration: 'फोन बजा। क्या हुआ?', visual_prompt: 'Phone',
    beats: [{ beat_id: 'phone', speaker: 'narrator', text: 'फोन बजा।' },
      { beat_id: 'reaction', speaker: 'meera', text: 'क्या हुआ?' }] };
  const folder = { id: 'episode', name: 'ep_book_010_p1' };
  let current = { folder, files: [], episode: { script: { scenes: [scene] } }, editRevision: 'original',
    review: { issues: [{ id: 1, scene_id: 2, issue: 'Original example not labeled' }] } };
  const writes = [];
  const h = harness('app/buffer/page.tsx', null, {
    '@/components/cue-editor': { CueEditor: 'cue-editor' },
    '@/components/pronunciation-editor': { PronunciationEditor: 'pronunciation-editor' },
    '@/components/draft-review': { DraftReview: 'draft-review', hasDraftReview: () => false },
    'next/image': { __esModule: true, default: 'image' },
    '@/components/scene-repair-dialog': { SceneRepairDialog: 'scene-repair' },
    '@/components/story-review-panel': { StoryReviewPanel: 'story-review-panel' },
    '@/components/cast-review-panel': { CastReviewPanel: 'cast-review-panel' },
    '@/components/episode-history-panel': { EpisodeHistoryPanel: 'episode-history-panel' },
    '@/components/auto-repair-panel': { AutoRepairPanel: 'auto-repair-panel' },
    '@/components/visual-checks': { VisualChecks: 'visual-checks' },
    '@/components/ui': {
      Loading: 'loading', Notice: 'notice', PageHeader: 'header', StatusPill: 'status',
      useTabs: (items, fallback) => ({ active: fallback || items[0].id, select() {}, prefix: 'review' }),
      TabList: 'tab-list', TabPanel: 'tab-panel',
      useApi: (url) => ({ data: url.includes('action=buffer') ? { episodes: [folder] } : current,
        setData: (value) => { current = value; }, refresh: async () => {} }),
      postJson: async (_, payload) => { writes.push(payload); },
    },
  });
  const button = (label) => h.nodes(h.render(), (node) => node.type === 'button' && node.props.children === label)[0];
  h.nodes(h.render(), (node) => node.type === 'button' && node.props.className?.includes('episode-item'))[0].props.onClick();
  button('Repair with Gemini').props.onClick();
  const modal = h.nodes(h.render(), (node) => node.type === 'scene-repair')[0];
  assert.equal(modal.props.finding.issue, 'Original example not labeled');
  modal.props.onApply(['एक काल्पनिक मिसाल में फोन बजा।', 'क्या हुआ?']);
  assert.equal(h.nodes(h.render(), (node) => node.type === 'scene-repair').length, 0);
  assert.equal(writes.length, 0);
  assert.equal(current.episode.script.scenes[0].beats[1].speaker, 'meera');
  button('Save edits').props.onClick();
  assert.equal(writes[0].editRevision, 'original');
  assert.equal(writes[0].episode.script.scenes[0].narration, 'एक काल्पनिक मिसाल में फोन बजा। क्या हुआ?');
});

test('writing briefs keep sources and cannot silently replace a supplied script', () => {
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const draft = { title: 'Cooling', author: 'Creator', category: 'Science', preset: 'explainer',
    input_kind: 'brief', brief: 'Explain cooling.', rights_reference: 'Own work' };
  assert.equal(authoredQueueEntry(draft, 'a', false), null);
  const valid = { ...draft, reference: 'Notes', excerpt: 'Water evaporates.' };
  assert.equal(authoredQueueEntry({ ...valid, scenes: [{}] }, 'a', false), null);
  const item = authoredQueueEntry(valid, 'a', false);
  assert.equal(item.content_submission.standalone_short, undefined);
  assert.equal(authoredQueueEntry({ ...valid, standalone_short: true }, 'a', false).content_submission.standalone_short, true);
  assert.equal(authoredQueueEntry({ ...valid, standalone_short: 'yes' }, 'a', false), null);
  assert.equal(item.content_submission.brief, draft.brief);
  assert.equal(item.editorial_sources[0].excerpt, 'Water evaporates.');
});

test('authored directions keep repeated Hindi words distinct and reject missing anchors', () => {
  const { spokenWords, emptyDirection } = load('lib/production-plan.ts');
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const scene = { narration: '“रानी, सुनो!” रानी।', chapter: 'टेप', visual_prompt: 'A cassette' };
  const cue = { kind: 'glass_clink', anchor: 'रानी', occurrence: 2, offset_ms: -500, duration_ms: 300 };
  const draft = { preset: 'original_story', title: 'Tape', author: 'Author', category: 'Family',
    rights_reference: 'Original', scenes: [scene, scene], directions: [{ ...emptyDirection(), cues: [cue] }, emptyDirection()] };
  assert.equal(spokenWords(scene.narration)[2].occurrence, 2);
  assert.deepEqual(authoredQueueEntry(draft, 'a', false).content_submission.directions, draft.directions);
  for (const change of [{ occurrence: 3 }, { kind: '__proto__' }, { offset_ms: 1001 }, { duration_ms: 0 }]) {
    const invalid = structuredClone(draft);
    Object.assign(invalid.directions[0].cues[0], change);
    assert.equal(authoredQueueEntry(invalid, 'a', false), null);
  }
});

test('buffer saves only direction edits to a locked plan and refuses stale or released changes', async () => {
  const writes = [];
  const history = [];
  const stored = { production_plan: { schema_version: 1, revision: 1, input_kind: 'authored',
    locks: ['spoken_text'], directions: [{ cues: [], protect: ['रानी'], silent: false }] },
    script: { scenes: [{ scene_id: 1, narration: 'रानी।', visual_prompt: 'Kitchen' }] } };
  const { GET, POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (error) => { throw error; } },
    '@/lib/github': {},
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }),
      listFiles: async (_, folder) => folder ? [{ id: 'episode' }] : [{ id: 'file', name: 'episode.json' }],
      getJson: async () => stored, getNamedJson: async () => ({ data: stored }),
      ensureFolder: async () => 'episode_history',
      putFile: async (folder, name, value) => { (folder === 'episode_history' ? history : writes).push([name, JSON.parse(value)]); },
    },
  });
  const { NextRequest } = require('next/server');
  const { episode, editRevision } = await (await GET(new NextRequest('http://localhost/api/drive?action=episode&id=episode'))).json();
  const save = () => POST(new Request('http://localhost/api/drive', { method: 'POST',
    body: JSON.stringify({ id: 'episode', action: 'saveEpisode', episode, editRevision }) }));
  episode.production_plan.locks = [];
  episode.script.scenes[0].narration = 'नया।';
  assert.equal((await save()).status, 409);
  episode.script.scenes[0].narration = 'रानी।';
  episode.production_plan.directions[0].protect = ['नया'];
  assert.equal((await save()).status, 400);
  episode.production_plan.directions[0].protect = [];
  episode.script.scenes[0].pronunciations = [{ anchor: 'रानी', occurrence: 1, say: 'नई पंक्ति' }];
  assert.equal((await save()).status, 400);
  episode.script.scenes[0].pronunciations[0].say = 'राणी';
  assert.equal((await save()).status, 200);
  assert.deepEqual(writes.map(([name]) => name), ['episode.json', 'production_plan.json']);
  assert.deepEqual(writes[0][1].script, episode.script);
  assert.deepEqual(writes[1][1], writes[0][1].production_plan);
  assert.deepEqual(writes[1][1].locks, ['spoken_text']);
  assert.equal(writes[1][1].revision, 2);
  stored.production_plan = writes[1][1];
  assert.equal((await save()).status, 409);
  stored.youtube_upload = { approved_preview_sha256: 'confirmed' };
  assert.equal((await save()).status, 409);
  assert.equal(writes.length, 2);
});

test('final scene save preserves beat speakers and cues, invalidates review, and rejects stale saves', async () => {
  const writes = [];
  const scene = { scene_id: 1, narration: 'फोन बजा। क्या हुआ?', visual_prompt: 'Close-up of a phone',
    beats: [{ beat_id: 'phone', speaker: 'narrator', text: 'फोन बजा।', pause_after_ms: 180 },
      { beat_id: 'reaction', speaker: 'meera', text: 'क्या हुआ?', performance_tags: ['tense'] }],
    shots: [{ beat_id: 'phone', anchor: 'फोन बजा।' }] };
  const stored = { editorial_review: { script_sha256: 'old-review', claim_hold: true },
    script: { cast: { meera: { name: 'मीरा' } }, scenes: [scene] } };
  const { GET, POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (error) => { throw error; } },
    '@/lib/github': {},
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }),
      listFiles: async (_, folder) => folder ? [{ id: 'episode' }] : [{ id: 'file', name: 'episode.json' }],
      getJson: async () => stored, getNamedJson: async () => ({ data: stored }),
      ensureFolder: async () => 'episode_history',
      putFile: async (folder, __, value) => { if (folder !== 'episode_history') writes.push(JSON.parse(value)); },
    },
  });
  const { NextRequest } = require('next/server');
  const snapshot = await (await GET(new NextRequest('http://localhost/api/drive?action=episode&id=episode'))).json();
  const edited = { ...scene, narration: 'एक काल्पनिक मिसाल में फोन बजा। क्या हुआ?',
    beats: [{ ...scene.beats[0], text: 'एक काल्पनिक मिसाल में फोन बजा।', speaker: 'wrong-role' }, scene.beats[1]] };
  const save = (editRevision) => POST(new Request('http://localhost/api/drive', { method: 'POST',
    body: JSON.stringify({ id: 'episode', action: 'saveEpisode', episode: { script: { scenes: [edited] } }, editRevision }) }));
  assert.equal((await save('invalid-revision')).status, 409);
  assert.equal(writes.length, 0);
  assert.equal((await save(snapshot.editRevision)).status, 200);
  assert.deepEqual(writes[0].script.scenes[0], { ...scene, narration: edited.narration,
    beats: [{ ...scene.beats[0], text: edited.beats[0].text }, scene.beats[1]] });
  assert.deepEqual(writes[0].script.cast, stored.script.cast);
  assert.deepEqual(writes[0].editorial_review, { script_sha256: null, claim_hold: true });
});

test('quota output calculates remaining characters and drops private provider fields', () => {
  const { quotaSummary, quotaDetail } = load('lib/quota.ts');
  const data = quotaSummary('elevenLabs', { character_count: 25, character_limit: 100, tier: 'creator', api_key: 'NEVER_RETURN', email: 'private@example.test' });
  assert.equal(data.remaining, 75);
  assert.equal(data.tier, 'creator');
  assert.equal(JSON.stringify(data).includes('NEVER_RETURN'), false);
  assert.equal(JSON.stringify(data).includes('private@example.test'), false);
  assert.match(quotaDetail(data, 'ok'), /75 characters remaining/);
  assert.equal(quotaSummary('elevenLabs', { character_count: 120, character_limit: 100 }).remaining, 0);
});

test('balance-only and zero balances are displayed; Quest balance is separate', () => {
  const { quotaSummary, quotaDetail } = load('lib/quota.ts');
  assert.match(quotaDetail(quotaSummary('pollinations', { balance: 0 }), 'ok'), /0 USD balance/);
  const data = quotaSummary('pollinations', { balance: 4, accountBalance: { tier: 1, paid: 3 }, key: 'secret' });
  assert.equal(data.quest, 1);
  assert.equal(data.paid, 3);
  assert.match(quotaDetail(data, 'ok'), /Quest: \$1/);
  assert.equal(quotaSummary('elevenLabs', { character_count: null, character_limit: 'not a number' }).remaining, undefined);
});

test('media byte ranges are bounded and reject malformed/unsatisfiable requests', () => {
  const { mediaRange, MEDIA_CHUNK_BYTES } = load('lib/media-range.ts');
  assert.deepEqual(mediaRange(null, 10_000_000), { start: 0, end: MEDIA_CHUNK_BYTES - 1 });
  assert.deepEqual(mediaRange('bytes=20-30', 100), { start: 20, end: 30 });
  assert.deepEqual(mediaRange('bytes=-10', 100), { start: 90, end: 99 });
  assert.deepEqual(mediaRange('bytes=90-', 100), { start: 90, end: 99 });
  for (const value of ['bytes=100-', 'bytes=40-20', 'bytes=0-1,5-9', 'invalid', 'bytes=-0']) assert.equal(mediaRange(value, 100), null);
});

test('authenticated non-allow-listed users and anonymous APIs receive 403', async () => {
  const { NextRequest } = require('next/server');
  for (const token of [null, { login: 'someone-else' }]) {
    const { middleware } = load('middleware.ts', { 'next-auth/jwt': { getToken: async () => token } });
    assert.equal((await middleware(new NextRequest('http://localhost/api/settings'))).status, 403);
    assert.equal((await middleware(new NextRequest('http://localhost/settings'))).status, token ? 403 : 307);
  }
  const { middleware } = load('middleware.ts', { 'next-auth/jwt': { getToken: async () => ({ login: 'KRAZY527' }) } });
  assert.equal((await middleware(new NextRequest('http://localhost/settings'))).status, 200);
});

test('secret rotation sends sealed ciphertext and never returns the secret value', async () => {
  const sodium = require('libsodium-wrappers');
  await sodium.ready;
  const pair = sodium.crypto_box_keypair();
  const calls = [];
  const { PUT } = load('app/api/settings/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (e) => { throw e; } },
    '@/lib/github': { repositoryPath: () => 'owner/repo', githubFetch: async (url, init) => {
      calls.push({ url, init });
      return init ? null : { key: sodium.to_base64(pair.publicKey, sodium.base64_variants.ORIGINAL), key_id: 'test-key' };
    } },
  });
  const secret = 'regression-test-secret';
  const response = await PUT(new Request('http://localhost/api/settings', { method: 'PUT', body: JSON.stringify({ name: 'GOOGLE_YT_REFRESH_TOKEN', value: secret }) }));
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { ok: true });
  const payload = JSON.parse(calls[1].init.body);
  assert.equal(payload.key_id, 'test-key');
  assert.notEqual(payload.encrypted_value, secret);
  const opened = sodium.crypto_box_seal_open(sodium.from_base64(payload.encrypted_value, sodium.base64_variants.ORIGINAL), pair.publicKey, pair.privateKey);
  assert.equal(sodium.to_string(opened), secret);
});

test('unauthorized settings and workflow writes do not reach external services', async () => {
  const forbidden = { requireUser: async () => ({ response: new Response('Forbidden', { status: 403 }) }) };
  const unexpected = () => { throw new Error('External service must not be called'); };
  const settings = load('app/api/settings/route.ts', { '@/lib/api-auth': forbidden,
    '@/lib/github': { githubFetch: unexpected, repositoryPath: unexpected } });
  assert.equal((await settings.PUT(new Request('http://localhost/api/settings', { method: 'PUT' }))).status, 403);
  const workflow = load('app/api/workflows/route.ts', { '@/lib/api-auth': forbidden,
    '@/lib/github': { dispatchWorkflow: unexpected, githubFetch: unexpected, repositoryPath: unexpected },
    '@/lib/workflows': load('lib/workflows.ts') });
  assert.equal((await workflow.POST(new Request('http://localhost/api/workflows', { method: 'POST' }))).status, 403);
});

test('invalid workflow inputs and inherited object names never dispatch', async () => {
  const { POST } = load('app/api/workflows/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (e) => { throw e; } },
    '@/lib/github': { dispatchWorkflow: () => { throw new Error('Must not dispatch'); }, repositoryPath: () => 'owner/repo' },
    '@/lib/workflows': load('lib/workflows.ts'),
  });
  for (const body of [
    { workflow: 'toString', inputs: {} },
    { workflow: 'm2_render_upload.yml', inputs: { voice_provider: 'unsupported' } },
    { workflow: 'm1_write_buffer.yml', inputs: { selection_only: 'false' } },
    { workflow: 'm3_autonomous_loop.yml', inputs: { unexpected: true } },
  ]) {
    const response = await POST(new Request('http://localhost/api/workflows', { method: 'POST', body: JSON.stringify(body) }));
    assert.equal(response.status, 400);
  }
});

test('stale editorial fingerprint rejects approval without writing a decision', async () => {
  const { POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (e) => { throw e; } },
    '@/lib/github': { dispatchWorkflow: () => { throw new Error('Must not dispatch'); } },
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }), listFiles: async () => [{ id: 'episode' }],
      getNamedJson: async (_, name) => name === 'episode.json'
        ? { data: { status: 'awaiting_visuals', editorial_review: { status: 'held', script_sha256: 'old' } } }
        : { data: { final_sha256: 'new' } },
      putFile: () => { throw new Error('Must not write stale approval'); },
    },
  });
  const response = await POST(new Request('http://localhost/api/drive', { method: 'POST', body: JSON.stringify({ action: 'approveEpisode', id: 'episode' }) }));
  assert.equal(response.status, 409);
});

test('an evidence hold rejects approval even with a matching fingerprint', async () => {
  const { POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (e) => { throw e; } },
    '@/lib/github': { dispatchWorkflow: () => { throw new Error('Must not dispatch'); } },
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }), listFiles: async () => [{ id: 'episode' }],
      getNamedJson: async (_, name) => name === 'episode.json'
        ? { data: { status: 'awaiting_visuals', editorial_review: { status: 'held', script_sha256: 'current', claim_hold: true } } }
        : { data: { final_sha256: 'current' } },
      putFile: () => { throw new Error('Must not approve an evidence hold'); },
    },
  });
  const response = await POST(new Request('http://localhost/api/drive', { method: 'POST', body: JSON.stringify({ action: 'approveEpisode', id: 'episode' }) }));
  assert.equal(response.status, 409);
  assert.match((await response.json()).error, /evidence/);
});

test('scene refresh uses the saved variable scene count and episode ID', async () => {
  const dispatched = [];
  const { POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (e) => { throw e; } },
    '@/lib/github': { dispatchWorkflow: async (...args) => { dispatched.push(args); } },
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }), listFiles: async () => [{ id: 'episode' }],
      getNamedJson: async () => ({ data: { episode_id: 'ep_saved_p1', script: {
        scenes: Array.from({ length: 12 }, (_, index) => ({ scene_id: index + 1 })),
      } } }),
    },
  });
  const refresh = (scene) => POST(new Request('http://localhost/api/drive', { method: 'POST',
    body: JSON.stringify({ action: 'refreshScene', id: 'episode', episodeName: 'ep_stale_p1', scene }),
  }));
  assert.equal((await refresh('13')).status, 400);
  assert.equal((await refresh('12')).status, 202);
  assert.deepEqual(dispatched, [['m1_write_buffer.yml', { refresh_episode: 'ep_saved_p1', refresh_scene: '12' }]]);
});

test('GitHub catalog outage does not discard readable Drive channel history', async () => {
  const history = { uploaded: [{ youtube_video_id: 'recorded-video', stats: { views: 12 } }] };
  const { GET } = load('app/api/dashboard/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null }), apiError: (e) => { throw e; } },
    '@/lib/github': { repositoryPath: () => 'owner/repo', githubFetch: async () => { throw new Error('GitHub unavailable'); } },
    '@/lib/workflows': load('lib/workflows.ts'), '@/lib/quota': load('lib/quota.ts'),
    '@/lib/drive': { folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }),
      getNamedJson: async () => ({ data: history }), listFiles: async () => [] },
  });
  const response = await GET();
  const data = await response.json();
  assert.equal(data.drive.state, 'ok');
  assert.deepEqual(data.drive.data.history, history);
  assert.equal(data.drive.data.assets, null);
  assert.equal(data.workflows.state, 'unavailable');
});

function youtubeFixture() {
  return { id: 'abcdefghijk', etag: 'current-etag', snippet: { channelId: 'UCowner', title: 'Original', description: 'Original description', categoryId: '27', tags: ['documentary'], defaultLanguage: 'hi', defaultAudioLanguage: 'hi', publishedAt: '2025-01-01T00:00:00Z' },
    status: { privacyStatus: 'private', license: 'creativeCommon', embeddable: true, publicStatsViewable: true, selfDeclaredMadeForKids: false, containsSyntheticMedia: true } };
}

test('YouTube metadata changes preserve tags/category/language and do not touch visibility', () => {
  const { updatePayload } = load('lib/youtube.ts');
  const current = youtubeFixture();
  const result = updatePayload(current, { edit: 'metadata', etag: current.etag, title: 'Updated Hindi documentary', description: 'New description', privacy: 'public' });
  assert.equal(result.part, 'snippet');
  assert.deepEqual(result.body.snippet, { title: 'Updated Hindi documentary', description: 'New description', categoryId: '27', tags: ['documentary'], defaultLanguage: 'hi', defaultAudioLanguage: 'hi' });
  assert.equal(result.body.status, undefined);
  assert.equal(current.snippet.title, 'Original');
});

test('YouTube visibility updates preserve disclosure and licensing fields', () => {
  const { updatePayload } = load('lib/youtube.ts');
  const current = youtubeFixture();
  current.status.publishAt = '2030-01-02T00:00:00Z';
  const result = updatePayload(current, { edit: 'visibility', etag: current.etag, privacy: 'unlisted', publishAt: '' });
  assert.equal(result.part, 'status');
  assert.equal(result.body.snippet, undefined);
  assert.deepEqual(result.body.status, { privacyStatus: 'unlisted', license: 'creativeCommon', embeddable: true, publicStatsViewable: true, selfDeclaredMadeForKids: false, containsSyntheticMedia: true });
});

test('YouTube stale edits, malformed metadata and unsafe schedules are rejected', () => {
  const { updatePayload } = load('lib/youtube.ts');
  const current = youtubeFixture();
  assert.throws(() => updatePayload(current, { edit: 'metadata', etag: 'old' }), (error) => error.status === 409);
  assert.throws(() => updatePayload(current, { edit: 'metadata', etag: current.etag, title: '<bad>', description: '' }), (error) => error.status === 400);
  const now = Date.parse('2030-01-01T00:00:00Z');
  const edit = { edit: 'visibility', etag: current.etag, privacy: 'private', publishAt: '2030-01-02T00:00:00Z' };
  assert.equal(Date.parse(updatePayload(current, edit, now).body.status.publishAt), Date.parse(edit.publishAt));
  for (const invalid of [{ ...edit, privacy: 'public' }, { ...edit, publishAt: 'yesterday' }, { ...edit, publishAt: '2020-01-01T00:00:00Z' }]) {
    assert.throws(() => updatePayload(current, invalid, now), (error) => error.status === 400);
  }
  current.status.privacyStatus = 'public';
  assert.throws(() => updatePayload(current, edit, now), (error) => error.status === 400);
});

test('YouTube display response excludes arbitrary provider metadata and unsafe thumbnail URLs', () => {
  const { videoSummary } = load('lib/youtube.ts');
  const video = youtubeFixture();
  video.snippet.thumbnails = { medium: { url: 'https://untrusted.example/track?private=value' } };
  video.privateProviderData = 'secret';
  const result = videoSummary(video);
  assert.equal(result.thumbnailUrl, null);
  assert.equal(result.privateProviderData, undefined);
  assert.equal(JSON.stringify(result).includes('secret'), false);
});

test('YouTube rejects foreign-channel videos before any mutation', async () => {
  const savedFetch = global.fetch;
  const savedEnv = { ...process.env };
  const requests = [];
  Object.assign(process.env, { GOOGLE_CLIENT_ID: 'test-client', GOOGLE_CLIENT_SECRET: 'test-secret', GOOGLE_YT_REFRESH_TOKEN: 'test-refresh' });
  delete process.env.YOUTUBE_CHANNEL_ID;
  global.fetch = async (url, init = {}) => {
    requests.push({ url: String(url), method: init.method || 'GET' });
    const data = String(url).includes('oauth2.googleapis.com') ? { access_token: 'test-access', expires_in: 3600 }
      : String(url).includes('/channels?') ? { items: [{ id: 'UCowner' }] }
      : { items: [{ ...youtubeFixture(), snippet: { ...youtubeFixture().snippet, channelId: 'UCforeign' } }] };
    return Response.json(data);
  };
  try {
    const { updateVideo } = load('lib/youtube.ts');
    await assert.rejects(updateVideo({ id: 'abcdefghijk', etag: 'current-etag', edit: 'metadata', title: 'Changed', description: '' }), (error) => error.status === 404);
    assert.equal(requests.some((request) => request.method === 'PUT'), false);
    assert.equal(requests.some((request) => request.url.includes('/upload/')), false);
  } finally { global.fetch = savedFetch; process.env = savedEnv; }
});

test('YouTube thumbnails reject forged MIME types and oversize images without network calls', async () => {
  const { setThumbnail } = load('lib/youtube.ts');
  await assert.rejects(setThumbnail('abcdefghijk', 'etag', new Uint8Array([1, 2, 3]), 'image/png'), (error) => error.status === 400);
  await assert.rejects(setThumbnail('abcdefghijk', 'etag', new Uint8Array(2 * 1024 * 1024 + 1), 'image/jpeg'), (error) => error.status === 400);
});

test('YouTube routes enforce session and same-origin before invoking mutations', async () => {
  const { NextRequest } = require('next/server');
  const unexpected = () => { throw new Error('Must not call YouTube'); };
  const helpers = { YouTubeError: class extends Error {}, updateVideo: unexpected, setThumbnail: unexpected };
  const denied = load('app/api/youtube/route.ts', { '@/lib/api-auth': { requireUser: async () => ({ response: new Response('Forbidden', { status: 403 }) }) }, '@/lib/youtube': helpers });
  for (const method of ['GET', 'PUT', 'POST']) assert.equal((await denied[method](new NextRequest('http://localhost/api/youtube', { method }))).status, 403);
  const allowed = load('app/api/youtube/route.ts', { '@/lib/api-auth': { requireUser: async () => ({ response: null }) }, '@/lib/youtube': helpers });
  for (const method of ['PUT', 'POST']) assert.equal((await allowed[method](new NextRequest('http://localhost/api/youtube', { method, headers: { Origin: 'https://attacker.invalid' } }))).status, 403);
});

test('YouTube page exposes channel-specific Studio links and renders live/manual uploads', () => {
  const video = { id: 'abcdefghijk', etag: 'etag', title: 'Manual channel upload', description: '', privacy: 'public', publishAt: null, publishedAt: '2025-01-01T00:00:00Z', thumbnailUrl: null, views: '12', likes: '3', comments: '1' };
  const h = harness('app/youtube/page.tsx', {
    channel: { id: 'UCowner', title: 'My channel', subscribers: '0', views: '12', videos: '1' }, videos: [video], nextPageToken: null,
    analytics: { state: 'unavailable', days: [], startDate: '2025-01-01', endDate: '2025-01-28', detail: 'Analytics scope missing' }, fetchedAt: '2025-01-29T00:00:00Z',
  });
  const tree = h.render();
  assert.equal(h.nodes(tree, (n) => n.type === 'a' && n.props.href === 'https://studio.youtube.com/video/abcdefghijk/edit').length, 1);
  assert.equal(h.nodes(tree, (n) => n.type === 'h3' && n.props.children === 'Manual channel upload').length, 1);
  // Header action is a React element prop, not part of children.
  const header = h.nodes(tree, (n) => n.type === 'header')[0];
  assert.equal(h.nodes(header.props.action, (n) => n.type === 'a' && n.props.href === 'https://studio.youtube.com/channel/UCowner').length, 1);
});

test('missing YouTube token gives a configuration error without borrowing Drive authorization', async () => {
  const saved = process.env.GOOGLE_YT_REFRESH_TOKEN;
  delete process.env.GOOGLE_YT_REFRESH_TOKEN;
  try {
    const { ownChannel } = load('lib/youtube.ts');
    await assert.rejects(ownChannel(), (error) => error.status === 503 && error.message.includes('GOOGLE_YT_REFRESH_TOKEN'));
  } finally { if (saved !== undefined) process.env.GOOGLE_YT_REFRESH_TOKEN = saved; }
});

const reportingKeys = ['ELEVENLABS_PAID_API_KEY', 'POLLINATIONS_API_KEY', 'OPENAI_ADMIN_KEY', 'OPENAI_PROJECT_ID', 'OPENAI_MONTHLY_BUDGET_USD', 'CLOUDFLARE_ANALYTICS_TOKEN', 'CLOUDFLARE_API_TOKEN', 'CLOUDFLARE_ACCOUNT_ID', 'CLOUDFLARE_DAILY_NEURON_ALLOWANCE', 'HF_BILLING_TOKEN', 'HF_TOKEN', 'HF_BILLING_ORGANIZATION', 'GOOGLE_MONITORING_PROJECT_ID', 'GOOGLE_MONITORING_SERVICE_ACCOUNT_JSON'];
async function withReporting(env, fetcher, run) {
  const saved = new Map(reportingKeys.map((key) => [key, process.env[key]]));
  const originalFetch = global.fetch;
  reportingKeys.forEach((key) => delete process.env[key]);
  Object.assign(process.env, env);
  global.fetch = fetcher;
  try { return await run(load('lib/provider-usage.ts', { '@/lib/quota': load('lib/quota.ts') }).providerUsage); }
  finally {
    global.fetch = originalFetch;
    for (const [key, value] of saved) if (value === undefined) delete process.env[key]; else process.env[key] = value;
  }
}

test('all six usage cards remain visible without credentials and make no network calls', async () => {
  await withReporting({}, () => { throw new Error('Must not fetch without credentials'); }, async (usage) => {
    const cards = await usage();
    assert.equal(cards.length, 6);
    assert.ok(cards.every((card) => card.state === 'not_configured' && card.metrics.length === 0));
  });
});

test('OpenAI paginated spend and token usage produce only labelled budget estimates', async () => {
  const seen = [];
  await withReporting({ OPENAI_ADMIN_KEY: 'PRIVATE-ADMIN', OPENAI_MONTHLY_BUDGET_USD: '50', OPENAI_PROJECT_ID: 'proj_test' }, async (url, init) => {
    const query = new URL(String(url)); seen.push(query);
    assert.equal(init.headers.Authorization, 'Bearer PRIVATE-ADMIN');
    assert.equal(query.searchParams.get('project_ids'), 'proj_test');
    if (query.pathname.endsWith('/costs')) return Response.json({ data: [{ results: [{ amount: { value: query.searchParams.has('page') ? 7 : 13, currency: 'usd' }, private: 'DO-NOT-RETURN' }] }], has_more: !query.searchParams.has('page'), next_page: query.searchParams.has('page') ? null : 'page2' });
    return Response.json({ data: [{ results: [{ input_tokens: 100, output_tokens: 20 }] }], has_more: false });
  }, async (usage) => {
    const card = (await usage(new Date('2026-12-12T12:00:00Z'))).find((item) => item.id === 'openai');
    assert.equal(card.state, 'ok');
    assert.equal(card.metrics.find((m) => m.label === 'Month-to-date spend').value, 20);
    assert.equal(card.metrics.find((m) => m.label === 'Text generation input').value, 100);
    const estimate = card.metrics.find((m) => m.label === 'Budget remaining (not prepaid credit)');
    assert.equal(estimate.value, 30); assert.equal(estimate.basis, 'estimated');
    assert.equal(seen.length, 3);
    assert.equal(JSON.stringify(card).includes('PRIVATE-ADMIN'), false);
    assert.equal(JSON.stringify(card).includes('DO-NOT-RETURN'), false);
  });
});

test('OpenAI missing cost permissions retains tokens but does not invent remaining balance', async () => {
  await withReporting({ OPENAI_ADMIN_KEY: 'test', OPENAI_MONTHLY_BUDGET_USD: '50' }, async (url) => String(url).includes('/costs?') ? Response.json({ secret: 'upstream-private-error' }, { status: 403 }) : Response.json({ data: [{ results: [{ input_tokens: 4, output_tokens: 3 }] }], has_more: false }), async (usage) => {
    const card = (await usage()).find((item) => item.id === 'openai');
    assert.equal(card.state, 'partial');
    assert.equal(card.metrics.length, 2);
    assert.ok(!card.metrics.some((m) => m.label.includes('remaining')));
    assert.equal(JSON.stringify(card).includes('upstream-private-error'), false);
  });
});

test('Hugging Face zero credits are reported without exposing account/payment metadata', async () => {
  await withReporting({ HF_BILLING_TOKEN: 'PRIVATE-HF' }, async (url) => {
    assert.equal(String(url), 'https://huggingface.co/api/settings/billing/credits');
    return Response.json({ balanceUsd: 0, billingMode: 'prepaid', balances: [{ type: 'included', balanceUsd: 0, name: 'Private grant', expiresAt: '2030-01-01' }], email: 'secret@example.test', payment: 'PRIVATE-PAYMENT' });
  }, async (usage) => {
    const card = (await usage()).find((item) => item.id === 'huggingface');
    assert.equal(card.state, 'ok'); assert.equal(card.metrics[0].value, 0);
    assert.equal(card.metrics[0].basis, 'reported');
    for (const hidden of ['PRIVATE-HF', 'PRIVATE-PAYMENT', 'Private grant', 'secret@example.test']) assert.equal(JSON.stringify(card).includes(hidden), false);
  });
});

test('Cloudflare GraphQL permission errors do not fail other providers or imply zero usage', async () => {
  await withReporting({ CLOUDFLARE_ANALYTICS_TOKEN: 'test', CLOUDFLARE_ACCOUNT_ID: 'a'.repeat(32), ELEVENLABS_PAID_API_KEY: 'test' }, async (url) => String(url).includes('cloudflare') ? Response.json({ errors: [{ message: 'private upstream error' }] }) : Response.json({ character_count: 20, character_limit: 100, tier: 'creator' }), async (usage) => {
    const cards = await usage();
    const cf = cards.find((item) => item.id === 'cloudflare');
    assert.equal(cf.state, 'unavailable'); assert.deepEqual(cf.metrics, []);
    assert.equal(JSON.stringify(cf).includes('private upstream error'), false);
    assert.equal(cards.find((item) => item.id === 'elevenlabs').metrics[0].value, 80);
  });
});

test('Cloudflare day window and optional allowance are explicitly estimates', async () => {
  await withReporting({ CLOUDFLARE_ANALYTICS_TOKEN: 'test', CLOUDFLARE_ACCOUNT_ID: 'a'.repeat(32), CLOUDFLARE_DAILY_NEURON_ALLOWANCE: '10000' }, async (_, init) => {
    const request = JSON.parse(init.body);
    assert.equal(request.variables.start, '2026-12-12T00:00:00.000Z');
    return Response.json({ data: { viewer: { accounts: [{ aiInferenceAdaptiveGroups: [{ count: 2, sum: { totalNeurons: 3000, totalInputTokens: 20, totalOutputTokens: 30 } }] }] } } });
  }, async (usage) => {
    const cf = (await usage(new Date('2026-12-12T12:00:00Z'))).find((item) => item.id === 'cloudflare');
    assert.equal(cf.state, 'ok');
    const remaining = cf.metrics.find((m) => m.label === 'Allowance remaining estimate');
    assert.equal(remaining.value, 7000); assert.equal(remaining.basis, 'estimated');
  });
});

test('Gemini monitoring uses a read-only service assertion and returns requests, not invented tokens', async () => {
  const { generateKeyPairSync } = require('node:crypto');
  const { privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
  const pem = privateKey.export({ type: 'pkcs8', format: 'pem' });
  await withReporting({ GOOGLE_MONITORING_PROJECT_ID: 'gemini-test', GOOGLE_MONITORING_SERVICE_ACCOUNT_JSON: JSON.stringify({ client_email: 'viewer@example.test', private_key: pem, token_uri: 'https://attacker.invalid/' }) }, async (url, init) => {
    if (String(url).includes('oauth2.googleapis.com')) {
      const claims = JSON.parse(Buffer.from(init.body.get('assertion').split('.')[1], 'base64url').toString());
      assert.equal(claims.scope, 'https://www.googleapis.com/auth/monitoring.read');
      assert.equal(claims.aud, 'https://oauth2.googleapis.com/token');
      return Response.json({ access_token: 'PRIVATE-MONITORING-ACCESS' });
    }
    const query = new URL(String(url));
    assert.equal(query.hostname, 'monitoring.googleapis.com');
    assert.ok(query.searchParams.get('filter').includes('generativelanguage.googleapis.com'));
    return Response.json({ timeSeries: [{ points: [{ value: { int64Value: '4' } }, { value: { int64Value: '6' } }] }] });
  }, async (usage) => {
    const card = (await usage()).find((item) => item.id === 'gemini');
    assert.equal(card.state, 'ok'); assert.equal(card.metrics.length, 1);
    assert.equal(card.metrics[0].value, 10); assert.equal(card.metrics[0].unit, 'requests');
    assert.equal(JSON.stringify(card).includes('PRIVATE-MONITORING-ACCESS'), false);
    assert.equal(JSON.stringify(card).includes('PRIVATE KEY'), false);
  });
});

test('usage API rejects anonymous access before reporting credentials are used', async () => {
  const { GET } = load('app/api/usage/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: new Response('Forbidden', { status: 403 }) }) },
    '@/lib/provider-usage': { providerUsage: () => { throw new Error('Must not fetch'); } },
  });
  assert.equal((await GET()).status, 403);
});

test('usage page visibly labels estimates and does not render missing reports as zero', () => {
  const h = harness('app/usage/page.tsx', { fetchedAt: '2026-12-12T12:00:00Z', providers: [
    { id: 'openai', name: 'OpenAI', state: 'ok', metrics: [{ label: 'Budget remaining', value: 10, unit: 'USD', basis: 'estimated' }], detail: 'Not prepaid credit', period: 'Month', setup: ['OPENAI_ADMIN_KEY'], dashboardUrl: 'https://platform.openai.com/usage' },
    { id: 'gemini', name: 'Gemini', state: 'not_configured', metrics: [], detail: 'Setup needed', period: 'Month', setup: [], dashboardUrl: 'https://aistudio.google.com/usage' },
  ] });
  const tree = h.render();
  assert.equal(h.nodes(tree, (n) => n.props?.className === 'estimate-tag').length, 1);
  assert.equal(h.nodes(tree, (n) => n.props?.className === 'empty-state' && n.props.children === 'Reporting credentials needed').length, 1);
  assert.equal(h.nodes(tree, (n) => n.type === 'dd').length, 1);
});

const routeAuth = { requireUser: async () => ({ response: null, session: { user: { name: 'editor' } } }),
  apiError: (error) => { throw error; } };
function portalRequest(path, body, origin = 'http://localhost', method = 'POST') {
  return new Request(`http://localhost${path}`, { method, headers: { origin, 'content-type': 'application/json' }, body: JSON.stringify(body) });
}

test('observations never auto-approve lessons and the signed-in editor can revoke an approval', async () => {
  let saved = { version: 1, rules: [] };
  const proposals = { candidates: [{ format: 'poetry', language: 'hi', episode_ids: ['ep_verse_p1'] }] };
  const { GET, POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': routeAuth, '@/lib/github': {},
    '@/lib/drive': {
      folioCaseRoot: async () => 'channel', findFolder: async (name) => ({ id: name }),
      getNamedJson: async (state, name) => {
        assert.equal(state, 'state');
        if (name === 'editorial_lessons.json') return { id: 'lessons', data: saved };
        if (name === 'editorial_observations.json') return { data: { promotion_review: proposals } };
        return null;
      },
      putFile: async (state, name, data) => {
        assert.equal(name, 'editorial_lessons.json');
        saved = JSON.parse(data);
      },
    },
  });
  const { NextRequest } = require('next/server');
  const queue = async () => (await GET(new NextRequest('http://localhost/api/drive?action=queue'))).json();
  const initial = await queue();
  assert.deepEqual(initial.promotionReview, proposals);
  assert.deepEqual(initial.lessons.rules, []);
  const rule = { ...proposals.candidates[0], id: 'rain', stage: 'opening', instruction: 'Start quietly',
    rationale: 'Listener feedback', approval: { editor: 'untrusted' } };
  const apply = { action: 'approveLesson', rule, revision: initial.lessonsRevision };
  assert.equal((await POST(portalRequest('/api/drive', apply, 'https://other.test'))).status, 403);
  assert.equal((await POST(portalRequest('/api/drive', apply))).status, 200);
  assert.equal(saved.rules[0].approval.editor, 'editor');
  assert.equal((await POST(portalRequest('/api/drive', apply))).status, 409);
  const revoke = { action: 'revokeLesson', id: rule.id, revision: (await queue()).lessonsRevision };
  assert.equal((await POST(portalRequest('/api/drive', revoke))).status, 200);
  assert.equal(saved.rules[0].approval, null);
});

test('preset library is root scoped, checks revisions and pins trusted settings at intake', async () => {
  let root = 'A';
  const files = new Map();
  const mocks = {
    '@/lib/api-auth': routeAuth,
    '@/lib/drive': {
      folioCaseRoot: async () => root, findFolder: async (name, parent) => ({ id: parent + '/' + name }),
      ensureFolder: async (name, parent) => parent + '/' + name,
      getNamedJson: async (folder, name) => files.get(folder + '/' + name),
      putFile: async (folder, name, value) => files.set(folder + '/' + name, { id: name, data: JSON.parse(value) }),
    },
  };
  for (const id of ['A', 'B']) {
    files.set(id + '/state/brand.json', { data: { content: { youtube_language: 'hi' } } });
    files.set(id + '/state/books.json', { data: { queue: [] } });
  }
  const api = load('app/api/creative-presets/route.ts', mocks);
  const intake = load('app/api/authored/route.ts', mocks);
  const get = async () => (await api.GET()).json();
  const save = (data) => api.POST(portalRequest('/api/creative-presets', data));
  const draft = { action: 'save', base: 'custom', name: 'Letters', writing: 'Start with a date.',
    review: 'Is the letter clear?', revision: (await get()).revision };
  assert.equal((await save(draft)).status, 200);
  assert.equal((await save(draft)).status, 409);
  const library = await get();
  const selected = library.presets[0];
  const add = () => intake.POST(portalRequest('/api/authored', { preset: 'custom', input_kind: 'brief',
    brief: 'A letter home', title: 'Letter', author: 'Editor', category: 'Family', rights_reference: 'Original',
    creative_preset_id: selected.id, creative_preset_version: 1, creative_preset: { writing: 'untrusted' } }));
  assert.equal((await add()).status, 201);
  const edit = { ...draft, id: selected.id, revision: library.revision, writing: 'Start with the address.' };
  assert.equal((await save({ ...edit, base: 'kids_story' })).status, 400);
  assert.equal((await save(edit)).status, 200);
  assert.equal((await add()).status, 409);
  assert.deepEqual(files.get('A/state/books.json').data.queue[0].content_submission.creative_preset, selected);
  root = 'B';
  assert.deepEqual((await get()).presets, []);
  assert.equal((await add()).status, 409);
  assert.deepEqual(files.get('B/state/books.json').data.queue, []);
  root = 'A';
  assert.equal((await save({ action: 'remove', id: selected.id, revision: (await get()).revision })).status, 200);
  assert.deepEqual((await get()).presets, []);
  assert.equal(files.get('A/state/books.json').data.queue[0].content_submission.creative_preset.version, 1);
});

test('channel settings preserve unfamiliar Drive fields and refuse stale or cross-origin writes', async () => {
  const { defaults } = load('lib/channel-profile.ts');
  const writes = [];
  const { PUT } = load('app/api/channel/route.ts', {
    '@/lib/api-auth': routeAuth,
    '@/lib/channel-store': { readChannel: async () => ({ state: 'state', revision: 'current',
      saved: { id: 'brand', data: { old_field: true, voice: { provider: 'edge-tts', unknown: 'keep' } } } }) },
    '@/lib/drive': { putFile: async (...args) => writes.push(args) },
  });
  const profile = { ...defaults, channel_name: 'कहानी घर', content: { ...defaults.content, default_tags: ['Hindi', ' Hindi '] } };
  assert.equal((await PUT(portalRequest('/api/channel', { profile, revision: 'current' }, 'https://other.test', 'PUT'))).status, 403);
  assert.equal((await PUT(portalRequest('/api/channel', { profile, revision: 'old' }, 'http://localhost', 'PUT'))).status, 409);
  assert.equal((await PUT(portalRequest('/api/channel', { profile, revision: 'current' }, 'http://localhost', 'PUT'))).status, 200);
  const saved = JSON.parse(writes[0][2]);
  assert.equal(saved.old_field, true);
  assert.equal(saved.voice.unknown, 'keep');
  assert.equal(saved.content.max_long_images, 'auto');
  assert.equal(saved.content.image_headroom_percent, 20);
  const { mergeProfile, viewProfile } = load('lib/channel-profile.ts');
  const budget = value => mergeProfile(saved, { ...profile, content: { ...profile.content, max_long_images: value } });
  assert.equal(budget(48).content.max_long_images, 48);
  assert.equal(viewProfile(budget(48)).content.max_long_images, 48);
  assert.throws(() => mergeProfile(saved, { ...profile, content: { ...profile.content, image_headroom_percent: 90 } }), /headroom/);
  assert.throws(() => budget(0), /image budget/);
  assert.deepEqual(saved.content.default_tags, ['Hindi']);
  assert.equal(writes[0][4], 'brand');
});

test('adding a pronunciation changes only the selected Drive dictionary and rejects conflicting writes', async () => {
  const { mergeProfile, viewProfile } = load('lib/channel-profile.ts');
  let brand = { future: 1, content: { preset: 'poetry', private: 'keep' } };
  let writes = 0;
  const { PUT } = load('app/api/channel/route.ts', {
    '@/lib/api-auth': routeAuth,
    '@/lib/channel-store': { readChannel: async () => ({ state: 'a/state', revision: String(writes),
      saved: { id: 'a/brand', data: brand } }) },
    '@/lib/drive': { putFile: async (folder, file, value, mime, id) => {
      assert.deepEqual([folder, file, id], ['a/state', 'brand.json', 'a/brand']);
      brand = JSON.parse(value);
      writes++;
    } },
  });
  const entry = { word: 'AI', say: 'एआई', language: 'hi' };
  const add = (row, revision = String(writes)) => PUT(portalRequest('/api/channel',
    { revision, addPronunciation: row }, 'http://localhost', 'PUT'));
  assert.equal((await add(entry)).status, 200);
  assert.deepEqual(brand, { future: 1, content: { preset: 'poetry', private: 'keep', pronunciation_dictionary: [entry] } });
  assert.equal((await add(entry, '0')).status, 409);
  assert.equal((await add({ ...entry, word: 'ai', language: 'HI' })).status, 400);
  assert.equal((await add({ ...entry, say: 'दो शब्द' })).status, 400);
  assert.equal((await add({ ...entry, language: 'en', say: 'aye' })).status, 200);
  assert.equal(writes, 2);
  const profile = viewProfile(brand);
  assert.equal(profile.content.pronunciation_dictionary.length, 2);
  const older = structuredClone(profile);
  delete older.content.pronunciation_dictionary;
  assert.deepEqual(mergeProfile(brand, older).content.pronunciation_dictionary, brand.content.pronunciation_dictionary);
  profile.content.pronunciation_dictionary = [];
  assert.deepEqual(mergeProfile(brand, profile).content.pronunciation_dictionary, []);
});

test('Buffer dictionary action is separate from changing an occurrence', async () => {
  const changes = [], requests = [];
  const editor = harness('components/pronunciation-editor.tsx', null, {}, 'PronunciationEditor', {
    language: 'hi', text: 'मीरा, मीरा!', saved: [], onChange: rows => changes.push(rows),
  });
  const find = (predicate) => editor.nodes(editor.render(), predicate)[0];
  find(node => node.type === 'select').props.onChange({ target: { value: '1' } });
  find(node => node.type === 'input').props.onChange({ target: { value: 'मीरा' } });
  const original = global.fetch;
  try {
    global.fetch = async (url, init) => {
      requests.push([url, init.body ? JSON.parse(init.body) : null]);
      return { ok: true, json: async () => ({ revision: 'r1' }) };
    };
    await find(node => node.props?.children === 'Save to dictionary for future drafts').props.onClick();
    assert.deepEqual(requests, [['/api/channel', null], ['/api/channel',
      { revision: 'r1', addPronunciation: { language: 'hi', word: 'मीरा', say: 'मीरा' } }]]);
    assert.deepEqual(changes, []);
    find(node => node.props?.children === 'Apply to this occurrence').props.onClick();
    assert.deepEqual(changes, [[{ anchor: 'मीरा', occurrence: 2, say: 'मीरा' }]]);
    assert.equal(requests.length, 2);
  } finally { global.fetch = original; }
});

test('authored intake preserves Hindi line breaks and checks rights and children’s audience', () => {
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const scene = { chapter: 'Opening', narration: 'पहली पंक्ति\nदूसरी पंक्ति', visual_prompt: 'A garden at dawn' };
  const input = { title: 'नई कविता', author: 'Creator', category: 'Poetry', preset: 'poetry', rights_reference: 'Original work', scenes: [scene, scene] };
  assert.equal(authoredQueueEntry(input, 'authored_1', false).content_submission.scenes[0].narration, scene.narration);
  assert.equal(authoredQueueEntry({ ...input, rights_reference: '' }, 'authored_1', false), null);
  assert.equal(authoredQueueEntry({ ...input, preset: 'kids_story' }, 'authored_1', false), null);
  assert.equal(authoredQueueEntry({ ...input, preset: 'kids_story' }, 'authored_1', true).parts_total, 1);
});

test('episode approvals dispatch only currently verified preview codes', async () => {
  const code = 'a'.repeat(64);
  const calls = [];
  const library = load('lib/episode-library.ts');
  const { POST } = load('app/api/episodes/route.ts', {
    '@/lib/api-auth': routeAuth, '@/lib/episode-library': { ...library, episodeDetail: async () => ({ episodeId: 'ep_book_014_p1', approvals: [{ code }] }) },
    '@/lib/github': { dispatchWorkflow: async (...args) => calls.push(args) },
  });
  const request = (value, origin) => portalRequest('/api/episodes', { action: 'approvePreview', id: 'buffer-folder-01', code: value }, origin);
  assert.equal((await POST(request(code, 'https://wrong.test'))).status, 403);
  assert.equal((await POST(request('b'.repeat(64)))).status, 409);
  assert.equal((await POST(request(code))).status, 202);
  assert.deepEqual(calls, [['m2_render_upload.yml', { episode: 'ep_book_014_p1', approve_preview: code }]]);
});

test('workflow picker scopes folders to Drive and returns the scenes of an existing trial snapshot', async () => {
  const episode = 'ep_book_014_p1';
  const folder = { id: 'buffer-folder-14', name: episode };
  const snapshot = { id: 'trial-folder-14', name: episode };
  const { GET } = load('app/api/workflow-options/route.ts', {
    '@/lib/api-auth': routeAuth,
    '@/lib/channel-store': { channelFolders: async () => ({ root: 'root', state: 'state' }) },
    '@/lib/drive': {
      findFolder: async (name, parent) => ({ buffer: { id: 'buffer' }, trials: { id: 'trials' },
        [episode]: parent === 'trials' ? snapshot : null })[name],
      listFiles: async (id) => id === 'buffer' ? [folder, { id: 'misc-folder-01', name: 'misc' }] : [],
      getNamedJson: async (id, name) => ({ data: name === 'books.json' ? { queue: [{ id: 'book_014', title: 'Selected book', status: 'pending' }] }
        : { episode_id: episode, script: { scenes: [{ scene_id: id === snapshot.id ? 3 : 8, chapter: 'Choice' }] } } }),
    },
  });
  const get = (query) => GET({ nextUrl: new URL(`https://portal.test/api/workflow-options?${query}`) });
  assert.deepEqual(await (await get('section=buffer')).json(), { items: [{ id: folder.id, episode, title: 'Selected book' }] });
  assert.deepEqual((await (await get(`section=buffer&id=${folder.id}&trial=true`)).json()).scenes, [{ id: 3, chapter: 'Choice' }]);
  assert.deepEqual((await (await get(`section=buffer&id=${folder.id}`)).json()).scenes, [{ id: 8, chapter: 'Choice' }]);
  assert.equal((await get(`section=buffer&id=${snapshot.id}`)).status, 404);
  assert.equal((await get('section=state')).status, 400);
});

test('Actions refuses unrelated runs and validates current retry status', async () => {
  let run = { path: '.github/workflows/unrelated.yml', status: 'completed', conclusion: 'failure' };
  const calls = [];
  const { POST } = load('app/api/actions/route.ts', {
    '@/lib/api-auth': routeAuth, '@/lib/github': { repositoryPath: () => 'owner/repo',
      githubFetch: async (path, init) => { if (init) calls.push([path, init.method]); return run; } },
  });
  const request = () => portalRequest('/api/actions', { action: 'rerunFailed', id: '12345' });
  assert.equal((await POST(request())).status, 404);
  run = { ...run, path: '.github/workflows/m2_render_upload.yml', conclusion: 'success' };
  assert.equal((await POST(request())).status, 409);
  run.conclusion = 'failure';
  assert.equal((await POST(request())).status, 202);
  assert.deepEqual(calls, [['/repos/owner/repo/actions/runs/12345/rerun-failed-jobs', 'POST']]);
});

test('Drive media scope uses real parent ancestry and blocks unrelated or trashed assets', async () => {
  const folderType = 'application/vnd.google-apps.folder';
  const files = {
    inside: { id: 'inside', parents: ['episode'], mimeType: 'video/mp4' },
    episode: { id: 'episode', parents: ['channel'], mimeType: folderType },
    outside: { id: 'outside', parents: ['other'], mimeType: 'video/mp4' },
    other: { id: 'other', mimeType: folderType },
    trashed: { id: 'trashed', parents: ['channel'], mimeType: 'video/mp4', trashed: true },
  };
  const { channelMedia } = load('lib/drive-scope.ts', {
    '@/lib/drive': { folioCaseRoot: async () => 'channel', fileMetadata: async (id) => files[id] },
  });
  assert.equal((await channelMedia('inside')).id, 'inside');
  assert.equal(await channelMedia('outside'), null);
  assert.equal(await channelMedia('trashed'), null);
});

test('portal allowlist exposes every declared workflow_dispatch input', () => {
  const { workflows } = load('lib/workflows.ts');
  for (const [file, config] of Object.entries(workflows)) {
    const yaml = fs.readFileSync(path.resolve(__dirname, '..', '..', '.github', 'workflows', file), 'utf8');
    const triggers = yaml.split(/^on:\s*$/m)[1].split(/^(?:env|jobs|concurrency):\s*$/m)[0];
    const inputs = [...triggers.matchAll(/^      ([a-z_]+):\s*$/gm)].map((match) => match[1]).sort();
    assert.deepEqual(Object.keys(config.inputs).sort(), inputs, file);
  }
});

test('TakeLab recovery dispatch validates the cut and keeps single-shot and bulk inputs separate', () => {
  const { workflowInputIssue } = load('lib/workflows.ts');
  const inputs = { mode: 'preview', episode: 'ep_story_p1' };
  const issue = (changes) => workflowInputIssue('m2_render_upload.yml', { ...inputs, ...changes });
  assert.equal(issue({ takelab_recover_held: '1, 2,short' }), '');
  assert.equal(issue({ takelab_recover_held: 'follow-up' }), '');
  assert.equal(issue({ takelab_retry_scene: 'short', takelab_retry_shot: 'shot-012' }), '');
  assert.match(issue({ takelab_retry_scene: 'short' }), /held shot/);
  assert.match(issue({ takelab_recover_held: 'all', takelab_retry_shot: 'shot-012' }), /bulk recovery/);
  assert.match(issue({ takelab_recover_held: 'all', takelab_pilot: 'batch' }), /pilot/);
  assert.match(issue({ takelab_recover_held: 'follow-up', takelab_correction: 'new direction' }), /bulk recovery/);
});

test('Drive comparison copies are scoped, resumable and never provide approval options', async () => {
  const code = 'a'.repeat(64), id = 'buffer-folder-14', version = 'version-folder-14';
  const folder = { id, name: 'ep_story_014_p1' };
  const originals = ['episode.mp4', 'short.mp4', 'timed_storyboard.json', 'approved_preview.json'].map(
    (name, i) => ({ name, id: 'source-' + i, md5Checksum: 'digest-' + i }));
  const assets = Object.fromEntries(originals.map(row => [row.name, { ...row }]));
  const detail = { folder, episodeId: folder.name, previewFolder: { id: 'production_review' }, previewFiles: originals,
    previewRecords: { 'preview.json': { episode_id: folder.name, preview_sha256: code, assets } } };
  const saved = [];
  let receipt, failShort = true, copies = 0;
  const { POST, GET } = load('app/api/preview-versions/route.ts', {
    '@/lib/api-auth': routeAuth,
    '@/lib/channel-store': { channelFolders: async () => ({ root: 'root' }) },
    '@/lib/episode-library': { ...load('lib/episode-library.ts'),
      episodeDetail: async (section, key) => section === 'buffer' && key === id ? detail : null },
    '@/lib/drive': {
      findFolder: async (name, parent) => parent === 'root' ? { id: name } :
        parent === id && name === 'preview_versions' ? { id: 'versions' } : null,
      ensureFolder: async (name, parent) => {
        if (name === 'preview_versions' && parent === id) return 'versions';
        assert.deepEqual([name, parent], [code, 'versions']);
        return version;
      },
      listFiles: async (parent) => ({ buffer: [folder], versions: [{ id: version, name: code }], [version]: saved }[parent] || []),
      copyReviewFile: async (source, parent) => {
        assert.equal(parent, version);
        copies++;
        const copy = { ...source, id: 'copy-' + source.id };
        if (failShort && source.name === 'short.mp4') copy.md5Checksum = 'changed-during-copy';
        saved.push(copy);
        return copy;
      },
      putFile: async (parent, name, body) => {
        assert.deepEqual([parent, name], [version, 'comparison.json']);
        if (!receipt) saved.push({ name, id: 'receipt' });
        receipt = JSON.parse(body);
      },
      getJson: async key => key === 'receipt' ? receipt : { sound_effects: [] },
    },
  });
  const write = (hash = code, origin) => POST(portalRequest('/api/preview-versions', { id, code: hash }, origin));
  const read = (variant = version, episode = id) => GET({ nextUrl: new URL(
    'http://localhost/api/preview-versions?section=buffer&id=' + episode + '&variant=' + variant) });
  assert.equal((await write(code, 'https://other.test')).status, 403);
  assert.equal((await write('b'.repeat(64))).status, 409);
  assert.equal(copies, 0);
  assert.equal((await write()).status, 409);
  assert.equal(receipt, undefined);
  assert.equal((await read()).status, 404);
  failShort = false;
  assert.equal((await write()).status, 200);
  assert.equal((await write()).status, 200);
  assert.equal(copies, 4);
  assert.equal((await read('other-version')).status, 404);
  assert.equal((await read(version, 'foreign-folder')).status, 404);
  const result = await (await read()).json();
  assert.equal(result.approvals, undefined);
  assert.deepEqual(result.previewFiles.map(file => file.name), ['episode.mp4', 'short.mp4', 'timed_storyboard.json']);
  assert.deepEqual(result.previewRecords, { 'timed_storyboard.json': { sound_effects: [] } });
  assert.equal((await (await read('')).json()).variants[0].id, version);
  saved.find(f => f.name === 'episode.mp4').md5Checksum = 'modified';
  assert.equal((await read()).status, 404);
});

test('comparison plays the matching cut at the same position, pauses other players and resets confirmation', () => {
  const version = { name: 'a'.repeat(64), id: 'saved-version' };
  const render = label => ({ previewFolder: label === 'saved' ? version : { id: 'current' },
    previewRecords: {}, previewFiles: ['episode.mp4', 'short.mp4'].map(name => ({ name, id: label + name })) });
  let resets = 0;
  const h = harness('components/render-review.tsx', url => url.includes('&variant=') ? render('saved') : { variants: [version] },
    {}, 'RenderReview', { data: { ...render('current'), folder: { id: 'buffer-folder' }, variants: [] },
      section: 'buffer', onComparisonChange: () => resets++ });
  h.nodes(h.render(), n => n.type === 'select')[0].props.onChange({ target: { value: version.id } });
  assert.equal(resets, 1);
  const pairs = h.nodes(h.render(), n => n.props?.players);
  const views = pairs.flatMap(pair => h.nodes(pair.type(pair.props), n => n.props?.players)
    .map(cut => cut.type(cut.props)));
  const players = views.map((view, i) => {
    const clip = h.nodes(view, n => n.type === 'video')[0];
    const player = { currentTime: i + 11, duration: 20, paused: false,
      pause() { this.paused = true; }, play() { this.paused = false; clip.props.onPlay(); } };
    clip.ref(player);
    return player;
  });
  assert.equal(players.length, 4);
  const switchTo = index => h.nodes(views[index], n => n.type === 'button')[0].props.onClick();
  switchTo(3);
  assert.equal(players[3].currentTime, 12);
  assert.deepEqual(players.map(player => player.paused), [true, true, true, false]);
  switchTo(0);
  assert.equal(players[0].currentTime, 13);
  assert.deepEqual(players.map(player => player.paused), [false, true, true, true]);
  players[0].currentTime = 25;
  switchTo(2);
  assert.equal(players[2].currentTime, 13);
});

test('trial comparison restricts both clips and receipts to the current episode folder', async () => {
  const { episodeDetail } = load('lib/episode-library.ts', {
    '@/lib/channel-store': { channelFolders: async () => ({ root: 'channel_a', state: 'state' }) },
    '@/lib/drive': {
      findFolder: async (name) => ({ id: name }), getJson: async (id) => ({ id }),
      listFiles: async (id) => ({
        trials: [{ id: 'episode', name: 'ep_demo_p1' }],
        episode: [{ name: 'cost_receipt_m2_trial_1_1_render.json', id: 'receipt' }],
        renders: [{ id: 'v1', modifiedTime: '2026-01' }, { id: 'v2', modifiedTime: '2026-02' }],
        v1: [{ id: 'clip1', name: 'episode.mp4' }], v2: [{ id: 'clip2', name: 'episode.mp4' }],
      }[id] || []),
    },
  });
  const latest = await episodeDetail('trials', 'episode');
  assert.equal(latest.previewFiles[0].id, 'clip2');
  assert.equal(latest.records['cost_receipt_m2_trial_1_1_render.json'].id, 'receipt');
  assert.equal((await episodeDetail('trials', 'episode', 'v1')).previewFiles[0].id, 'clip1');
  assert.equal(await episodeDetail('trials', 'episode', 'unrelated'), null);
  assert.deepEqual(latest.approvals, []);
});

test('episode library exposes approval only for the current manifest assets in this buffer', async () => {
  const expected = 'a'.repeat(64);
  const previewName = 'production_review';
  const folder = { id: 'buffer-folder-test', name: 'ep_author_001_p1' };
  const assets = ['episode.mp4', 'thumbnail.jpg', 'captions.srt', 'short.mp4'];
  const assetRows = assets.map((name, index) => ({ name, id: `asset-${index}`, md5Checksum: `md5-${index}` }));
  const manifest = { episode_id: folder.name, preview_sha256: expected,
    metadata: { long: { title: 'Reviewed title' } },
    assets: Object.fromEntries(assetRows.map(({ name, id, md5Checksum }) => [name, { id, md5Checksum }])) };
  let checksum = 'md5-0';
  let mode = 'review';
  let status = 'buffered';
  let manifestAvailable = true;
  let edit;
  let release = {};
  const { episodeDetail } = load('lib/episode-library.ts', {
    '@/lib/channel-store': { channelFolders: async () => ({ root: 'root', state: 'state' }) },
    '@/lib/drive': {
      findFolder: async (name) => ({ id: name, name }),
      getNamedJson: async () => ({ data: { content: { publication_mode: mode } } }),
      listFiles: async (id) => id === 'buffer' ? [folder] : id === folder.id ? [{ id: 'episode-json', name: 'episode.json' }]
        : id === previewName ? [{ id: 'preview-json', name: 'preview.json' }, ...assetRows.map((asset, index) => index === 0 ? { ...asset, md5Checksum: checksum } : asset)] : [],
      getJson: async (id) => id === 'episode-json' ? { episode_id: folder.name, status, youtube_upload: release, creator_edit_id: edit }
        : manifestAvailable ? manifest : Promise.reject(new Error('Missing preview manifest')),
    },
  });
  const read = () => episodeDetail('buffer', folder.id);
  assert.deepEqual((await read()).approvals, [{ title: 'Reviewed title', code: expected }]);
  assert.equal((await read()).approvalUnavailableReason, undefined);
  edit = 'new-mix';
  assert.deepEqual((await read()).approvals, []);
  manifest.metadata.creator_edit_id = edit;
  assert.equal((await read()).approvals.length, 1);
  release = { approved_preview_sha256: expected };
  assert.deepEqual((await read()).approvals, []);
  release = {};
  checksum = 'changed';
  assert.deepEqual((await read()).approvals, []);
  assert.match((await read()).approvalUnavailableReason, /files are incomplete or have changed/);
  checksum = 'md5-0';
  manifestAvailable = false;
  assert.match((await read()).approvalUnavailableReason, /manifest is missing, unreadable/);
  manifestAvailable = true;
  mode = 'private';
  assert.deepEqual((await read()).approvals, []);
  assert.match((await read()).approvalUnavailableReason, /Private previews only/);
  mode = 'review';
  status = 'awaiting_visuals';
  assert.match((await read()).approvalUnavailableReason, /Buffered status in M1/);
  status = 'buffered';
  release = { youtube_video_id: 'already-scheduled' };
  assert.match((await read()).approvalUnavailableReason, /already has a release receipt/);
  assert.equal(await episodeDetail('archive', folder.id), null);
});

test('scoped media returns partial video and refuses active image documents', async () => {
  const downloads = [];
  let file = { mimeType: 'video/mp4', size: '1000' };
  const { GET } = load('app/api/drive/media/route.ts', {
    '@/lib/api-auth': routeAuth,
    '@/lib/drive-scope': { channelMedia: async () => file },
    '@/lib/drive': { downloadFile: async (id, range) => { downloads.push({ id, range }); return { body: Buffer.alloc(10) }; } },
  });
  const request = { nextUrl: new URL('http://localhost/api/drive/media?fileId=media-fixture-01'),
    headers: new Headers({ Range: 'bytes=20-29' }) };
  const response = await GET(request);
  assert.equal(response.status, 206);
  assert.equal(response.headers.get('content-range'), 'bytes 20-29/1000');
  assert.deepEqual(downloads, [{ id: 'media-fixture-01', range: { start: 20, end: 29 } }]);
  file = { mimeType: 'image/svg+xml', size: '100' };
  assert.equal((await GET(request)).status, 415);
  file = null;
  assert.equal((await GET(request)).status, 404);
  assert.equal(downloads.length, 1);
});

test('Actions model setting normalizes pasted invisible characters before updating GitHub', async () => {
  const name = 'FOLIOCASE_ELEVENLABS_MODEL';
  const calls = [];
  const { GET, PUT } = load('app/api/settings/route.ts', {
    '@/lib/api-auth': routeAuth,
    '@/lib/github': { repositoryPath: () => 'owner/repo', githubFetch: async (path, init) => {
      if (init) { calls.push([path, init.method, JSON.parse(init.body)]); return null; }
      return path.includes('/secrets') ? { secrets: [] } : { variables: [{ name, value: '\u200beleven_v3' }] };
    } },
  });
  assert.equal((await (await GET()).json()).variables.find((item) => item.name === name).value, 'eleven_v3');
  assert.equal((await PUT(portalRequest('/api/settings', { name, value: '\ufeffother_model' }, undefined, 'PUT'))).status, 400);
  assert.equal((await PUT(portalRequest('/api/settings', { name, value: '\u200beleven_v3' }, undefined, 'PUT'))).status, 200);
  assert.deepEqual(calls, [[`/repos/owner/repo/actions/variables/${name}`, 'PATCH', { value: 'eleven_v3' }]]);
});

test('portal settings cover the pipeline switches, show the workflow defaults and reject other values', async () => {
  const { runtimeVariables, maxMotionShards } = load('lib/runtime-variables.ts');
  const root = path.resolve(__dirname, '../..');
  const workflows = fs.readdirSync(path.join(root, '.github/workflows')).map((name) => fs.readFileSync(path.join(root, '.github/workflows', name), 'utf8')).join('\n');
  for (const name of ['FOLIOCASE_WORK_AHEAD', 'FOLIOCASE_TAKELAB_DAILY', 'FOLIOCASE_MOTION_SHARDS', 'TAKELAB_DAILY_MOTION_TIER']) assert.ok(runtimeVariables[name], name);
  for (const [name, setting] of Object.entries(runtimeVariables)) {
    assert.ok(workflows.includes(`vars.${name}`), `${name} is not read by any workflow`);
    const fallback = workflows.match(new RegExp(`vars\\.${name} \\|\\| '([^']*)'`));
    if (fallback && setting.choices) assert.equal(setting.choices[0], fallback[1], `${name} shows a different default`);
  }
  const python = fs.readFileSync(path.join(root, 'src/foliocase/pipeline/motion_jobs.py'), 'utf8');
  assert.equal(maxMotionShards, Number(python.match(/^MAX_SHARDS = (\d+)/m)[1]));
  assert.equal(Number(python.match(/^DEFAULT_SHARDS = (\d+)/m)[1]), Number(runtimeVariables.FOLIOCASE_MOTION_SHARDS.choices[0]));
  assert.equal(runtimeVariables.FOLIOCASE_MOTION_SHARDS.choices.length, maxMotionShards + 1);
  const calls = [];
  const { GET, PUT } = load('app/api/settings/route.ts', {
    '@/lib/api-auth': routeAuth,
    '@/lib/github': { repositoryPath: () => 'owner/repo', githubFetch: async (path, init) => {
      if (init) { calls.push([path, init.method, JSON.parse(init.body)]); return null; }
      return path.includes('/secrets') ? { secrets: [] } : { variables: [{ name: 'FOLIOCASE_WORK_AHEAD', value: 'true' }] };
    } },
  });
  const listed = (await (await GET()).json()).variables.map((item) => item.name);
  assert.ok(listed.includes('TAKELAB_DAILY_MOTION_TIER') && listed.includes('FOLIOCASE_MOTION_SHARDS'));
  const put = (name, value) => PUT(portalRequest('/api/settings', { name, value }, undefined, 'PUT'));
  assert.equal((await put('FOLIOCASE_WORK_AHEAD', 'maybe')).status, 400);
  assert.equal((await put('FOLIOCASE_MOTION_SHARDS', '17')).status, 400);
  assert.equal((await put('TAKELAB_DAILY_MOTION_TIER', 'narration_ultra')).status, 400);
  assert.equal(calls.length, 0);
  assert.equal((await put('FOLIOCASE_WORK_AHEAD', 'false')).status, 200);
  assert.equal((await put('FOLIOCASE_MOTION_SHARDS', '6')).status, 200);
  assert.deepEqual(calls, [
    ['/repos/owner/repo/actions/variables/FOLIOCASE_WORK_AHEAD', 'PATCH', { value: 'false' }],
    ['/repos/owner/repo/actions/variables', 'POST', { name: 'FOLIOCASE_MOTION_SHARDS', value: '6' }],
  ]);
});

test('M1 and M2 workflow modes dispatch separately and reject conflicting options', async () => {
  const calls = [];
  const { POST } = load('app/api/workflows/route.ts', {
    '@/lib/api-auth': routeAuth,
    '@/lib/github': { dispatchWorkflow: async (workflow, inputs) => calls.push([workflow, inputs]) },
  });
  const m1 = 'm1_write_buffer.yml', m2 = 'm2_render_upload.yml', id = 'ep_book_014_p1';
  const send = (workflow, inputs) => POST(portalRequest('/api/workflows', { workflow, inputs }));
  for (const [workflow, inputs] of [
    [m1, {}], [m1, { episode: 'ep_authored_123_p1' }], [m1, { selection_only: true }], [m1, { mode: 'trial', trial_episode: id }],
    [m1, { review_episode: id, editorial_review: 'revise' }], [m1, { refresh_episode: id, refresh_scene: '2' }],
    ...['all', 'thumbnail', 'short_1', 'short_2', 'short_3'].map(refresh_asset => [m1, { refresh_episode: id, refresh_asset }]),
    [m1, { cloudflare_check: 'access' }], [m1, { cloudflare_check: 'samples' }],
    ...['auto', 'edge-tts', 'hf-parallel', 'hf-indic-parler'].map(voice_provider => [m2, { voice_provider }]),
    [m2, { mode: 'prod', episode: id }], [m2, { mode: 'preview', episode: id }], [m2, { mode: 'preview' }],
    [m2, { mode: 'preview', episode: id, background_music: 'Horror Score.mp3' }],
    [m2, { mode: 'preview', episode: id, takelab_retry_shot: 'shot-005', takelab_correction: 'Keep the bench clear.' }],
    [m2, { mode: 'prod', episode: id, background_music: 'horror_piano' }],
    [m2, { mode: 'trial', trial_episode: id, background_music: 'file:music-fixture-01' }],
    ...['auto', 'male', 'female', 'off'].map(narrator_avatar => [m2, { narrator_avatar }]),
    ...['reuse', 'klein', 'schnell', 'dev', 'cards'].map(trial_art => [m2, { mode: 'trial', trial_episode: id, trial_scene: '3', trial_art }]),
    [m2, { mode: 'trial', trial_episode: id, trial_scene: '3', trial_takelab: true }],
    [m2, { mode: 'trial', trial_episode: 'meera-grounded' }], [m2, { hf_voice_only_episode: id }],
    [m2, { approve_preview: 'a'.repeat(64) }], [m2, { retry_captions_episode: id }],
    ['m0_init.yml', {}], ['m3_autonomous_loop.yml', {}], ['editorial_pilots.yml', { action: 'draft' }],
    ['narrator_preview.yml', { avatar: 'both', side: 'left' }],
  ]) {
    assert.equal((await send(workflow, inputs)).status, 202, JSON.stringify([workflow, inputs]));
  }
  const valid = calls.length;
  for (const [workflow, inputs] of [
    [m1, { episode: 'bad' }], [m1, { episode: id, mode: 'trial' }], [m1, { episode: id, selection_only: true }],
    [m1, { episode: id, review_episode: id }], [m1, { episode: id, refresh_episode: id }],
    [m1, { mode: 'trial', refresh_episode: id }], [m1, { review_episode: id, cloudflare_check: 'access' }],
    [m1, { refresh_episode: id, refresh_scene: '1', refresh_asset: 'thumbnail' }], [m1, { refresh_asset: 'short_1' }],
    [m2, { trial_scene: '1' }], [m2, { mode: 'trial', approve_preview: 'a'.repeat(64) }],
    [m2, { mode: 'prod', episode: id, takelab_retry_shot: 'shot-005' }],
    [m2, { mode: 'preview', episode: id, takelab_correction: 'Missing shot' }],
    [m2, { mode: 'prod', trial_takelab: true }], [m2, { mode: 'preview', trial_takelab: true }],
    [m2, { mode: 'trial', trial_episode: id, trial_takelab: true }],
    [m2, { mode: 'trial', trial_scene: '3', trial_takelab: true }],
    [m2, { mode: 'trial', trial_episode: 'meera', trial_scene: '3', trial_takelab: true }],
    [m2, { hf_voice_only_episode: id, retry_captions_episode: id }],
    [m2, { mode: 'trial', trial_episode: 'meera-grounded', trial_art: 'cards' }],
    [m2, { mode: 'trial', episode: id }], [m2, { mode: 'preview', approve_preview: 'a'.repeat(64) }],
    [m2, { mode: 'preview', retry_captions_episode: id }], [m2, { mode: 'preview', hf_voice_only_episode: id }],
    [m2, { mode: 'prod', background_music: 'horror_piano' }],
    [m2, { mode: 'prod', episode: id, approve_preview: 'a'.repeat(64), background_music: 'auto' }],
    [m2, { mode: 'preview', episode: id, background_music: '../../bad.mp3' }],
  ]) {
    assert.equal((await send(workflow, inputs)).status, 400, JSON.stringify([workflow, inputs]));
  }
  assert.equal(calls.length, valid);
});

// Original fiction: genre profile, Story Bible intake, story concepts and the story approval gate.
const pilot = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../../tests/fixtures/story_pilot.json'), 'utf8'));
const storyIntake = { title: 'आख़िरी चिट्ठी', author: 'Creator', category: 'Fiction', preset: 'original_story',
  input_kind: 'brief', brief: 'Letters that predict tomorrow', rights_reference: 'Original story' };

test('story catalog and channel defaults match the Python catalog', () => {
  const python = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../../src/foliocase/channel/story_catalog.json'), 'utf8'));
  const { storyCatalog } = load('lib/story-profile.ts');
  const { storyDefaultOptions } = load('lib/channel-profile.ts');
  for (const key of ['channel_identity', 'tones', 'moods', 'audience_profiles', 'visual_styles', 'ending_types',
    'intensities', 'duration_modes', 'age_bands', 'character_roles']) assert.deepEqual(storyCatalog[key], python[key], key);
  assert.deepEqual(Object.fromEntries(Object.entries(python.genres).map(([key, { checks, ...genre }]) => [key, genre])),
    storyCatalog.genres);
  assert.deepEqual(storyDefaultOptions.genres, Object.keys(python.genres).filter((key) => python.genres[key].enabled));
  assert.deepEqual(storyDefaultOptions.tones, python.tones);
  assert.deepEqual(storyDefaultOptions.audiences, python.audience_profiles);
});

test('story profiles are validated at intake and copied into the queue entry with the chosen concept', () => {
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const profile = pilot.profile;
  const concept = { title: 'Aakhri Chitthi', premise: 'चिट्ठियाँ अगले दिन की घटनाएँ बताती हैं।', conflict: 'Who writes them?' };
  const item = authoredQueueEntry({ ...storyIntake, story_profile: profile, selected_concept: concept }, 'a', false);
  assert.equal(item.content_submission.story_profile.genre, 'mystery_thriller_suspense');
  assert.equal(item.content_submission.story_profile.setting, profile.setting);
  assert.deepEqual(item.content_submission.selected_concept, concept);
  for (const change of [{ genre: 'horror_supernatural' }, { originality_declared: false }, { tone: 'loud' },
    { audience_profile: 'family_all_ages', intensity: 'high' },
    { delivery: { long: true, short: false, duration_mode: 'story_decides' } }, { ending_type: 'series_cliffhanger' }]) {
    assert.equal(authoredQueueEntry({ ...storyIntake, story_profile: { ...profile, ...change } }, 'a', false), null, JSON.stringify(change));
  }
  assert.equal(authoredQueueEntry({ ...storyIntake, story_profile: profile }, 'a', true), null);
  assert.equal(authoredQueueEntry({ ...storyIntake, preset: 'poetry', story_profile: profile }, 'a', false), null);
  assert.equal(authoredQueueEntry({ ...storyIntake, selected_concept: concept }, 'a', false), null);
  assert.equal(authoredQueueEntry({ ...storyIntake, story_profile: profile, selected_concept: { title: 'x' } }, 'a', false), null);
  const legacy = authoredQueueEntry(storyIntake, 'a', false);
  assert.equal(legacy.content_submission.story_profile, undefined);
});

test('authored Story Bible metadata is kept beside locked narration', () => {
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const scene = { chapter: 'One', narration: 'पहली पंक्ति', visual_prompt: 'A green door', location_id: 'home',
    character_ids: ['meera'], dialogue_turns: [{ character_id: 'meera', text: 'पहली पंक्ति' }], ignored: true };
  const draft = { ...storyIntake, input_kind: 'authored', brief: undefined, story_profile: pilot.profile,
    story_bible: pilot.outline.story_bible, scenes: [scene, { ...scene, character_ids: [] }] };
  const item = authoredQueueEntry(draft, 'a', false);
  assert.equal(item.content_submission.scenes[0].narration, 'पहली पंक्ति');
  assert.deepEqual(item.content_submission.scenes[0].character_ids, ['meera']);
  assert.equal(item.content_submission.scenes[0].ignored, undefined);
  assert.equal(item.content_submission.story_bible.story_id, 'aakhri_chitthi');
  assert.equal(authoredQueueEntry({ ...draft, scenes: [{ ...scene, continuity: 'Same room' }, scene] }, 'a', false), null);
  assert.equal(authoredQueueEntry({ ...draft, scenes: [{ ...scene, location_id: undefined }, scene] }, 'a', false), null);
  assert.equal(authoredQueueEntry({ ...draft, story_profile: undefined }, 'a', false), null);
});

test('genre presets build on original story and intake must use the pinned genre', async () => {
  const { updatePresets, mysteryTemplate } = load('lib/creative-presets.ts');
  const saved = updatePresets([], { action: 'save', ...mysteryTemplate, subgenre: 'detective_mystery' });
  assert.equal(saved[0].genre, 'mystery_thriller_suspense');
  assert.equal(updatePresets([], { action: 'save', ...mysteryTemplate, base: 'custom' }), null);
  assert.equal(updatePresets([], { action: 'save', ...mysteryTemplate, genre: 'horror_supernatural' }), null);
  assert.equal(updatePresets([], { action: 'save', ...mysteryTemplate, subgenre: 'folk_horror' }), null);
  const plain = updatePresets(saved, { action: 'save', id: saved[0].id, ...mysteryTemplate, genre: undefined });
  assert.equal(plain[0].genre, undefined);
  assert.equal(plain[0].version, 2);
  const files = new Map([['A/state/brand.json', { data: { content: { youtube_language: 'hi' } } }],
    ['A/state/books.json', { data: { queue: [] } }],
    ['A/state/creative_presets.json', { id: 'p', data: { schema_version: 1, presets: saved } }]]);
  const intake = load('app/api/authored/route.ts', { '@/lib/api-auth': routeAuth, '@/lib/drive': {
    folioCaseRoot: async () => 'A', findFolder: async (name, parent) => ({ id: parent + '/' + name }),
    ensureFolder: async (name, parent) => parent + '/' + name,
    getNamedJson: async (folder, name) => files.get(folder + '/' + name),
    putFile: async (folder, name, value) => files.set(folder + '/' + name, { id: name, data: JSON.parse(value) }) } });
  const add = (extra) => intake.POST(portalRequest('/api/authored', { ...storyIntake, creative_preset_id: saved[0].id,
    creative_preset_version: 1, ...extra }));
  assert.equal((await add({})).status, 400);
  assert.equal((await add({ story_profile: pilot.profile })).status, 201);
  const queued = files.get('A/state/books.json').data.queue[0].content_submission;
  assert.equal(queued.creative_preset.genre, queued.story_profile.genre);
});

test('story approval needs the exact review, no blockers and a decision for every similarity flag', () => {
  const { storyDecision } = load('lib/story-approval.ts');
  const flag = (key, series) => ({ key, field: 'premise', previous_episode: 'ep_old_p1', current: 'a', previous: 'a',
    similarity: 0.9, series_exception_available: series });
  const episode = { status: 'awaiting_visuals', story_review: { status: 'revise', review_sha256: 'abc', findings: [],
    similarity: [flag('premise:ep_old_p1', false), flag('cast:ep_two_p1', true)], questions: [] } };
  const body = { review_sha256: 'abc', similarity_decisions: { 'premise:ep_old_p1': 'distinct', 'cast:ep_two_p1': 'intentional_series' } };
  const ok = storyDecision(episode, body, 'editor');
  assert.equal(ok.decision.approved, true);
  assert.equal(ok.decision.approved_by, 'editor');
  assert.match(storyDecision(episode, { ...body, review_sha256: 'old' }, 'editor').error, /changed/);
  assert.match(storyDecision(episode, { ...body, similarity_decisions: { 'premise:ep_old_p1': 'distinct' } }, 'editor').error, /Decide/);
  assert.match(storyDecision(episode, { ...body, similarity_decisions: { ...body.similarity_decisions,
    'premise:ep_old_p1': 'intentional_series' } }, 'editor').error, /series/);
  assert.match(storyDecision(episode, { ...body, similarity_decisions: { ...body.similarity_decisions, extra: 'distinct' } }, 'editor').error, /match/);
  assert.match(storyDecision({ ...episode, story_review: { ...episode.story_review, status: 'blocked' } }, body, 'editor').error, /blocking/);
  assert.match(storyDecision({ ...episode, status: 'buffered' }, body, 'editor').error, /moved past/);
});

test('fiction concepts must differ and use a valid story profile', () => {
  const { cleanConcepts, conceptRequest } = load('lib/story-concepts.ts');
  const concept = (n) => ({ title: `Title ${n}`, premise: `Premise ${n}`, protagonist_goal: 'Goal', conflict: `Conflict ${n}`,
    distinctness: 'New', emotional_direction: 'Dread', opening_question: 'Who?', payoff: 'Answer', risks: 'None' });
  assert.equal(cleanConcepts({ concepts: [concept(1), concept(2)] }).length, 2);
  assert.throws(() => cleanConcepts({ concepts: [concept(1), { ...concept(2), premise: 'Premise 1' }] }), /distinct/);
  assert.throws(() => cleanConcepts({ concepts: [concept(1)] }));
  assert.equal(conceptRequest({ brief: 'Letters', story_profile: pilot.profile }).story_profile.genre, 'mystery_thriller_suspense');
  assert.equal(conceptRequest({ brief: '', story_profile: pilot.profile }), null);
  assert.equal(conceptRequest({ brief: 'Letters', story_profile: { ...pilot.profile, genre: 'horror_supernatural' } }), null);
});

test('genre-scoped lesson approval matches the Python fingerprint and keeps format-wide lessons unchanged', () => {
  const { approveLesson } = load('lib/lesson-approval.ts');
  const lesson = { id: 'fair-clue', stage: 'outline', instruction: 'दूसरा सुराग बीच से पहले रखें।', rationale: 'Unearned reveal',
    episode_ids: ['ep_a_p1'], format: 'original_story', language: 'hi', genre: 'mystery_thriller_suspense' };
  const approved = approveLesson(lesson, 'Editor');
  assert.equal(approved.approval.sha256, 'dea11f965874262c78d42693dbb64b4119835697e2be1367d7a3d9f9dbddcf1b');
  assert.equal(approved.genre, 'mystery_thriller_suspense');
  const wide = approveLesson({ ...lesson, genre: '' }, 'Editor');
  assert.equal(wide.genre, undefined);
  assert.equal(wide.approval.sha256, approveLesson({ ...lesson, genre: undefined }, 'Editor').approval.sha256);
  assert.equal(approveLesson({ ...lesson, genre: 'unknown' }, 'Editor'), null);
});

test('series episodes need a series ID and the intake rejects a repeated episode number', async () => {
  const { storyProfile } = load('lib/story-profile.ts');
  const series = { ...pilot.profile, series_id: 'atharahwaan_musafir', episode_number: 2, series_title: ' अठारहवाँ  मुसाफ़िर ',
    recurring_character_ids: ['meera'] };
  const valid = storyProfile(series, 'original_story', false);
  assert.equal(valid.episode_number, 2);
  assert.equal(valid.series_title, 'अठारहवाँ मुसाफ़िर');
  for (const change of [{ episode_number: 0 }, { episode_number: 2.5 }, { series_title: 'x'.repeat(101) },
    { series_id: '', recurring_character_ids: [] }]) {
    assert.equal(storyProfile({ ...series, ...change }, 'original_story', false), null, JSON.stringify(change));
  }
  const files = new Map([['A/state/brand.json', { data: { content: { youtube_language: 'hi' } } }],
    ['A/state/books.json', { data: { queue: [] } }]]);
  const intake = load('app/api/authored/route.ts', { '@/lib/api-auth': routeAuth, '@/lib/drive': {
    folioCaseRoot: async () => 'A', findFolder: async (name, parent) => ({ id: parent + '/' + name }),
    ensureFolder: async (name, parent) => parent + '/' + name,
    getNamedJson: async (folder, name) => files.get(folder + '/' + name),
    putFile: async (folder, name, value) => files.set(folder + '/' + name, { id: name, data: JSON.parse(value) }) } });
  const add = (profile) => intake.POST(portalRequest('/api/authored', { ...storyIntake, story_profile: profile }));
  assert.equal((await add(series)).status, 201);
  assert.equal((await add(series)).status, 409);
  assert.equal((await add({ ...series, episode_number: 3 })).status, 201);
  assert.equal(files.get('A/state/books.json').data.queue.length, 2);
});

test('imported JSON can name its series at the top level or in the Story Bible', () => {
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const top = authoredQueueEntry({ ...storyIntake, story_profile: pilot.profile, series_id: 'atharahwaan_musafir',
    episode_number: 3 }, 'a', false);
  assert.equal(top.content_submission.story_profile.series_id, 'atharahwaan_musafir');
  assert.equal(top.content_submission.story_profile.episode_number, 3);
  const scene = { chapter: 'One', narration: 'पहली पंक्ति', visual_prompt: 'A green door', location_id: 'home' };
  const authored = { ...storyIntake, input_kind: 'authored', brief: undefined, story_profile: pilot.profile, scenes: [scene, scene],
    story_bible: { ...pilot.outline.story_bible, series_id: 'atharahwaan_musafir', episode_number: 4 } };
  assert.equal(authoredQueueEntry(authored, 'a', false).content_submission.story_profile.episode_number, 4);
  assert.equal(authoredQueueEntry({ ...authored, episode_number: 5 }, 'a', false), null);
  assert.equal(authoredQueueEntry({ ...storyIntake, series_id: 'atharahwaan_musafir' }, 'a', false), null);
});

test('missing or broken timestamps never render as Invalid Date', () => {
  const { formatDate } = load('lib/format-date.ts');
  assert.equal(formatDate(undefined), '—');
  assert.equal(formatDate('', 'time', 'Not yet'), 'Not yet');
  assert.equal(formatDate('not a date', 'date', 'previously'), 'previously');
  assert.equal(formatDate('2026-12-12T12:00:00Z'), new Date('2026-12-12T12:00:00Z').toLocaleString());
  assert.ok(!formatDate('2026-12-12T12:00:00Z', 'time').includes('Invalid'));
});

test('content queue keeps intake, books and lessons in separate tabs', () => {
  const h = harness('app/queue/page.tsx', { books: { queue: [{ id: 'b1', status: 'pending', title: 'A', author: 'B', category: 'C',
    content_submission: { preset: 'original_story', story_profile: { series_id: 'night-bus', episode_number: 2 } } }] }, lessons: [] });
  const tree = h.render();
  const panels = h.nodes(tree, (n) => n.type === 'tab-panel').map((n) => n.props.id);
  assert.deepEqual(panels, ['queue', 'episode', 'book', 'lessons']);
  const chips = h.nodes(tree, (n) => n.props?.className?.startsWith?.('chip')).map((n) => [].concat(n.props.children).join(''));
  assert.ok(chips.includes('night-bus · E2'));
});

test('custom sound cues need a plain English description and a safe name', () => {
  const { validDirections } = load('lib/production-plan.ts');
  const scenes = [{ narration: 'उसने दो तालियाँ बजाईं।' }];
  const words = { anchor: 'तालियाँ', occurrence: 1, offset_ms: 0, duration_ms: 900 };
  const ok = (cue) => validDirections([{ silent: false, protect: [], cues: [{ ...words, ...cue }] }], scenes);
  assert.equal(ok({ kind: 'glass_clink' }), true);
  assert.equal(ok({ kind: 'hand_claps', prompt: 'Two crisp hand claps in a stone courtyard' }), true);
  assert.equal(ok({ kind: 'temple_bell', prompt: 'A distant brass temple bell', source: 'freesound', duration_ms: 4000 }), true);
  assert.equal(ok({ kind: 'hand_claps' }), false);
  assert.equal(ok({ kind: 'Hand-Claps', prompt: 'Two crisp hand claps' }), false);
  assert.equal(ok({ kind: 'hand_claps', prompt: 'दो ताली' }), false);
  assert.equal(ok({ kind: 'hand_claps', prompt: 'Two  claps ' }), false);
  assert.equal(ok({ kind: 'hand_claps', prompt: 'Two claps', source: 'spotify' }), false);
  assert.equal(ok({ kind: 'glass_clink', source: 'elevenlabs' }), false);
  assert.equal(ok({ kind: 'glass_clink', duration_ms: 4001 }), false);
});

test('series editor approves, retires and edits portraits and world rules safely', () => {
  const { applySeriesChange, validPortrait, validRecord } = load('lib/series.ts');
  const record = { schema_version: 1, series_id: 'night_bus', title: 'Night Bus', episodes: {},
    cast: [{ id: 'meera', name: 'Meera', appearance_lock: 'Round glasses', wardrobe_rules: ['Grey shawl'] }],
    characters: { meera: { file_id: 'file-meera', image_file: 'series/night_bus/characters/meera.jpg' } } };
  assert.equal(validRecord(record, 'night_bus'), true);
  assert.equal(validRecord(record, 'other'), false);
  const approved = applySeriesChange(record, { action: 'approvePortrait', character_id: 'meera' }, 'NOW');
  assert.deepEqual(approved.record.characters.meera, { ...record.characters.meera, approved: true, approved_at: 'NOW' });
  assert.equal(record.characters.meera.approved, undefined);
  const reset = applySeriesChange(record, { action: 'resetPortrait', character_id: 'meera' });
  assert.deepEqual(reset.record.characters, {});
  assert.equal(reset.retire, 'file-meera');
  assert.match(applySeriesChange(record, { action: 'approvePortrait', character_id: 'kabir' }).error, /no saved portrait/);

  const renamed = applySeriesChange(record, { action: 'saveCharacter', character_id: 'meera', name: ' Meera  Rao ',
    appearance_lock: 'Round glasses', wardrobe_rules: ['Grey shawl'] });
  assert.equal(renamed.record.cast[0].name, 'Meera Rao');
  assert.equal(renamed.retire, undefined);
  assert.ok(renamed.record.characters.meera);
  const newLook = applySeriesChange(record, { action: 'saveCharacter', character_id: 'meera', name: 'Meera',
    appearance_lock: 'Short hair, no glasses', wardrobe_rules: ['Grey shawl'] });
  assert.equal(newLook.retire, 'file-meera');
  assert.deepEqual(newLook.record.characters, {});

  const world = { action: 'saveWorld', title: 'Night Bus', shorts_playlist: true, require_portrait_approval: true,
    continuity_rules: ['The bus is always route 18', '', 'The bus is always route 18'],
    locations: [{ id: 'depot', name: 'Depot', visual_anchor: 'Rusty gate under sodium light', rules: ['Always raining', ''] }] };
  const saved = applySeriesChange(record, world);
  assert.deepEqual(saved.record.continuity_rules, ['The bus is always route 18']);
  assert.deepEqual(saved.record.locations, [{ id: 'depot', name: 'Depot', visual_anchor: 'Rusty gate under sodium light', rules: ['Always raining'] }]);
  assert.equal(saved.record.shorts_playlist, true);
  assert.match(applySeriesChange(record, { ...world, locations: [world.locations[0], world.locations[0]] }).error, /location/);
  assert.match(applySeriesChange(record, { ...world, continuity_rules: Array(9).fill('x') }).error, /continuity rules/);
  assert.match(applySeriesChange(record, { ...world, title: '' }).error, /title/);

  assert.equal(validPortrait(Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1])), true);
  assert.equal(validPortrait(Buffer.from('\x89PNG\r\n')), false);
  assert.equal(validPortrait(Buffer.alloc(4 * 1024 * 1024 + 1, 0xff)), false);
});

test('portal Story Bible check passes the example and explains broken references', () => {
  const { bibleProblems } = load('lib/story-bible-check.ts');
  const { example } = load('lib/episode-examples.ts');
  const scenes = example.scenes;
  assert.deepEqual(bibleProblems(example.story_bible, scenes, scenes, { mystery: true }), []);
  const broken = JSON.parse(JSON.stringify(example));
  broken.story_bible.characters[0].role = 'hero';
  broken.story_bible.characters.push({ ...broken.story_bible.characters[1] });
  broken.scenes[0].location_id = 'moon';
  broken.scenes[1].character_ids = ['ghost'];
  broken.story_bible.mystery.clues[0].evidence = 'शब्द जो कहानी में नहीं है';
  const problems = bibleProblems(broken.story_bible, broken.scenes, broken.scenes, { mystery: true });
  assert.ok(problems.some((row) => /Choose a role for/.test(row)), problems.join('\n'));
  assert.ok(problems.some((row) => /used twice/.test(row)));
  assert.ok(problems.some((row) => /Scene 1: choose a location/.test(row)));
  assert.ok(problems.some((row) => /Scene 2: ghost is not among/.test(row)));
  assert.ok(problems.some((row) => /quoted exactly/.test(row)));
  assert.ok(problems.some((row) => /protagonist/.test(row)));
});

test('guided Story Bible starts empty, explains what is missing and cleans blank rows', () => {
  const { emptyBible, cleanBible } = load('components/story-bible-editor.tsx');
  const { bibleProblems } = load('lib/story-bible-check.ts');
  const scenes = [{ narration: 'मीरा ने पीली चिट्ठी खोली।' }, { narration: 'कबीर हँसा। स्याही वही थी।' }];
  const start = emptyBible(true, 2);
  assert.equal(start.mystery.reveal.scene_id, 2);
  assert.ok(bibleProblems(start, scenes, [], { mystery: true }).some((row) => /premise/.test(row)));
  const filled = cleanBible({ ...start, premise: 'Letters predict tomorrow.', continuity_rules: ['Yellow envelopes', ' ', ''],
    world: { summary: 'A small town.', locations: [{ id: 'home', name: 'Home', visual_anchor: 'Green gate', rules: [''] }] },
    characters: [{ id: 'meera', name: 'Meera', role: 'protagonist', age_band: 'adult', appearance_lock: 'Round glasses', wardrobe_rules: ['', 'Grey shawl'] },
      { id: 'kabir', name: 'Kabir', role: 'ally', age_band: 'young_adult', appearance_lock: 'Curly hair' }],
    mystery: { central_question: 'Who writes the letters?', stakes: 'Meera may lose her brother.', payoff: 'Kabir confesses.',
      clues: [{ id: 'ink', kind: 'clue', description: 'Same ink', planted_scene_id: 1, evidence: 'पीली चिट्ठी' },
        { id: 'laugh', kind: 'clue', description: 'He laughs', planted_scene_id: 1, evidence: 'चिट्ठी खोली' }],
      reveal: { scene_id: 2, explanation: 'Kabir wrote them.', clue_ids: ['ink', 'laugh'] } } });
  assert.deepEqual(filled.continuity_rules, ['Yellow envelopes']);
  assert.deepEqual(filled.world.locations[0], { id: 'home', name: 'Home', visual_anchor: 'Green gate' });
  assert.deepEqual(filled.characters[0].wardrobe_rules, ['Grey shawl']);
  assert.equal('wardrobe_rules' in filled.characters[1], false);
  const links = [{ location_id: 'home', character_ids: ['meera'] }, { location_id: 'home', character_ids: ['meera', 'kabir'] }];
  assert.deepEqual(bibleProblems(filled, scenes, links, { mystery: true }), []);
  assert.ok(bibleProblems(filled, scenes, [{ location_id: 'home' }, {}], { mystery: true }).includes('Scene 2: choose a location from the Story Bible.'));
  // M1's story review blocks a clue with no spoken line, so the portal asks for it before queueing.
  const unquoted = JSON.parse(JSON.stringify(filled));
  delete unquoted.mystery.clues[1].evidence;
  assert.ok(bibleProblems(unquoted, scenes, links, { mystery: true }).includes('Clue laugh: quote the exact words the listener hears in scene 1.'));
});

test('story approval requires a decision for each real-world statement and keeps question answers', () => {
  const { storyDecision } = load('lib/story-approval.ts');
  const episode = { status: 'awaiting_visuals', story_review: { status: 'pass', review_sha256: 'abc', similarity: [],
    questions: [{ question: 'Is the reveal fair?' }, { question: 'Is the stake clear?' }],
    claims: [{ key: 's1-x', scene_id: 1, sentence: '1947 में…', marker: '1947' }] } };
  const base = { review_sha256: 'abc', similarity_decisions: {} };
  assert.match(storyDecision(episode, base, 'editor').error, /real-world/);
  assert.match(storyDecision(episode, { ...base, claim_decisions: { 's1-x': { decision: 'verified', source: ' ' } } }, 'e').error, /real-world/);
  assert.match(storyDecision(episode, { ...base, claim_decisions: { 's1-x': { decision: 'remove' } } }, 'e').error, /real-world/);
  assert.match(storyDecision(episode, { ...base, claim_decisions: { 's1-x': { decision: 'fictional' }, other: { decision: 'fictional' } } }, 'e').error, /real-world/);
  const ok = storyDecision(episode, { ...base, claim_decisions: { 's1-x': { decision: 'verified', source: ' Census 1951 ' } },
    question_decisions: { 0: { answer: 'yes' }, 1: { answer: 'no', note: ' Raise the stake ' } } }, 'editor');
  assert.deepEqual(ok.decision.claim_decisions, { 's1-x': { decision: 'verified', source: 'Census 1951' } });
  assert.deepEqual(ok.decision.question_decisions, { 0: { answer: 'yes' }, 1: { answer: 'no', note: 'Raise the stake' } });
  assert.match(storyDecision(episode, { ...base, claim_decisions: { 's1-x': { decision: 'fictional' } },
    question_decisions: { 5: { answer: 'yes' } } }, 'e').error, /question/);
  const legacy = { ...episode, story_review: { ...episode.story_review, claims: undefined } };
  assert.equal(storyDecision(legacy, base, 'e').decision.claim_decisions, undefined);
});

test('cast decisions approve the exact portraits or request a bounded retake', () => {
  const { castDecision } = load('lib/cast-approval.ts');
  const episode = { status: 'awaiting_visuals', cast_review: { fingerprint: 'fp1', retakes: { meera: 1 },
    portraits: [{ character_id: 'meera', name: 'Meera', image_file: 'character_references/ref_meera.jpg' }] } };
  assert.match(castDecision(episode, { action: 'approveCast', fingerprint: 'old' }, 'e').error, /changed/);
  assert.deepEqual(castDecision(episode, { action: 'approveCast', fingerprint: 'fp1' }, 'editor', 'NOW').decision,
    { approved: true, fingerprint: 'fp1', retakes: { meera: 1 }, approved_at: 'NOW', approved_by: 'editor' });
  assert.deepEqual(castDecision(episode, { action: 'retakePortrait', character_id: 'meera' }, 'editor', 'NOW').decision,
    { approved: false, retakes: { meera: 2 }, requested_at: 'NOW', requested_by: 'editor' });
  assert.match(castDecision(episode, { action: 'retakePortrait', character_id: 'ghost' }, 'e').error, /portrait/);
  const maxed = { ...episode, cast_review: { ...episode.cast_review, retakes: { meera: 9 } } };
  assert.match(castDecision(maxed, { action: 'retakePortrait', character_id: 'meera' }, 'e').error, /retakes/);
  assert.match(castDecision({ ...episode, status: 'buffered' }, { action: 'approveCast', fingerprint: 'fp1' }, 'e').error, /no longer/);
});

test('concept distinctness compares premises with recent channel episodes', () => {
  const { premiseSimilarity, closestEpisode, recentStory, historyNote, stem } = load('lib/concept-distinctness.ts');
  const old = 'एक औरत को ऐसी चिट्ठियाँ मिलती हैं जो अगले दिन की घटनाएँ बताती हैं, और आख़िरी चिट्ठी उसकी अपनी लिखावट में है।';
  const reworded = 'अगले दिन की घटनाएँ बताने वाली चिट्ठियाँ एक औरत तक पहुँचती हैं; आख़िरी चिट्ठी में उसकी अपनी लिखावट है।';
  const other = 'एक लड़का गाँव की दौड़ जीतने के लिए आवारा कुत्ते को सिखाता है।';
  assert.equal(stem('चिट्ठियाँ'), stem('चिट्ठी'));
  assert.ok(premiseSimilarity(old, reworded) >= 0.55, String(premiseSimilarity(old, reworded)));
  assert.ok(premiseSimilarity(old, other) < 0.3);
  const recent = [recentStory('ep_old_p1', { book_title: 'आखिरी चिट्ठी', script: { story_bible: { premise: old } } }),
    recentStory('ep_dog_p1', { script: { youtube_title: 'दौड़', format_outline: { promise: other } } })];
  assert.equal(recentStory('ep_none', { script: {} }), null);
  const match = closestEpisode(reworded, recent);
  assert.deepEqual([match.episode_id, match.title], ['ep_old_p1', 'आखिरी चिट्ठी']);
  assert.equal(closestEpisode('एक बिल्कुल अलग समुद्री डाकू की कहानी जहाँ खज़ाना खो जाता है', recent), null);
  assert.match(historyNote(recent), /avoid repeating/);
  assert.equal(historyNote([]), '');
});

test('creative mode shapes new queue entries but never relaxes release approval', () => {
  const { creativeModeProblem, mergeProfile, defaults: defaultProfile } = load('lib/channel-profile.ts');
  assert.equal(creativeModeProblem('auto', { input_kind: 'brief', story_profile: {} }), '');
  assert.match(creativeModeProblem('guided', { input_kind: 'brief', story_profile: {} }), /pick one/);
  assert.equal(creativeModeProblem('guided', { input_kind: 'brief', story_profile: {}, selected_concept: {} }), '');
  assert.equal(creativeModeProblem('guided', { input_kind: 'authored', story_profile: {} }), '');
  assert.match(creativeModeProblem('manual', { input_kind: 'brief' }), /final narration/);
  assert.equal(creativeModeProblem('manual', { input_kind: 'authored' }), '');
  if (defaultProfile) {
    const profile = JSON.parse(JSON.stringify(defaultProfile));
    profile.content.creative_mode = 'reckless';
    assert.throws(() => mergeProfile({}, profile), /creative mode/);
  }
});

test('script history snapshots restore narration and sound plans only onto the same scenes', () => {
  const { historyName, historyPattern, historySnapshot, restoredEpisode } = load('lib/episode-history.ts');
  const name = historyName(new Date('2026-12-22T10:11:12.345Z'));
  assert.equal(name, '20261222T101112Z.json');
  assert.ok(historyPattern.test(name));
  const old = { creator_edit_id: 'e1', script: { scenes: [{ scene_id: 1, narration: 'पुरानी', visual_prompt: 'Old', beats: ['x'] }] },
    production_plan: { revision: 1, directions: [{ cues: [], protect: [], silent: true }] } };
  const snapshot = historySnapshot(old);
  assert.deepEqual(snapshot.scenes, old.script.scenes);
  const current = { status: 'awaiting_visuals', script: { title: 't', scenes: [{ scene_id: 1, narration: 'नई', visual_prompt: 'New', beats: ['y'] }] },
    production_plan: { revision: 3, directions: [{ cues: [], protect: [], silent: false }] } };
  const restored = restoredEpisode(current, snapshot);
  assert.equal(restored.script.scenes[0].narration, 'पुरानी');
  assert.deepEqual(restored.script.scenes[0].beats, ['y']);
  assert.equal(restored.production_plan.revision, 3);
  assert.equal(restored.production_plan.directions[0].silent, true);
  assert.equal(restored.status, 'awaiting_visuals');
  assert.equal(restoredEpisode({ script: { scenes: [{ scene_id: 2 }] } }, snapshot), null);
});

test('run estimate counts fresh work, subtracts cached files and applies a bounded reserve', () => {
  const { runEstimate, imageBudget } = load('lib/run-estimate.ts');
  const episode = { script: {
    scenes: [{ scene_id: 1, narration: 'abcd', image_file: 'scene_001.jpg' },
      { scene_id: 2, narration: 'efgh', visual_pool: [{ visual_id: 'a' }, { visual_id: 'b', image_file: 'pool_b.jpg' }],
        beats: [{ sfx_triggers: [{ kind: 'gate', prompt: 'An old gate' }, { kind: 'door_close' }] }] }],
    characters: [{ id: 'meera' }, { id: 'kabir', series_portrait: { file_id: 'x' } }, { id: 'raghu', reference: { image_file: 'r.jpg' } }],
    short_story: [{ narration: 'xy' }] },
    production_plan: { directions: [{ cues: [{ kind: 'bell', prompt: 'A temple bell' }] }] } };
  const brand = { content: { max_long_images: 'auto', image_headroom_percent: 20 } };
  assert.equal(imageBudget(brand.content, 2), 12);
  const row = runEstimate(episode, brand, ['scene_001.jpg', 'pool_b.jpg', 'episode.json'], 20);
  assert.deepEqual([row.plannedFrames, row.cachedFrames, row.freshFrames], [3, 2, 1]);
  assert.equal(row.portraits, 1);
  assert.equal(row.narrationCharacters, 10);
  assert.equal(row.customSounds, 2);
  assert.deepEqual(row.withReserve, { frames: 2, portraits: 2, narrationCharacters: 12 });
  assert.equal(runEstimate(episode, brand, [], 50).reservePercent, 0);
  assert.equal(runEstimate(episode, { content: { max_long_images: 1, image_headroom_percent: 0 } }, [], 0).freshFrames, 1);
});

test('thumbnail layouts match the renderer and thumbnail text is short', () => {
  const { thumbnailStyles } = load('lib/channel-profile.ts');
  const python = fs.readFileSync(path.resolve(__dirname, '../../src/foliocase/publishing/thumbnail_styles.py'), 'utf8');
  const block = python.slice(python.indexOf('STYLE_LABELS = {'), python.indexOf('}', python.indexOf('STYLE_LABELS = {')));
  const labels = Object.fromEntries([...block.matchAll(/"(\w+)": "([^"]+)"/g)].map((match) => [match[1], match[2]]));
  assert.deepEqual(thumbnailStyles, labels);
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const draft = { title: 'Cooling', author: 'Creator', category: 'Science', preset: 'original_story', input_kind: 'brief',
    brief: 'A story about letters.', rights_reference: 'Own work' };
  assert.equal(authoredQueueEntry({ ...draft, thumbnail_text: ' किसने  लिखा? ' }, 'a', false).content_submission.thumbnail_text, 'किसने लिखा?');
  assert.equal(authoredQueueEntry({ ...draft, thumbnail_text: 'one two three four five six seven' }, 'a', false), null);
  assert.equal('thumbnail_text' in authoredQueueEntry(draft, 'a', false).content_submission, false);
});

test('auto-split plans 2-3 parts and queues them as one series with cliffhangers', () => {
  const { cleanPartPlan, partEntries, partSeriesId } = load('lib/part-plan.ts');
  const plan = { title: ' चिट्ठियों  का रहस्य ', arc_question: 'चिट्ठियाँ कौन भेज रहा है?', final_payoff: 'कबीर ने भेजीं।',
    parts: [{ part: 9, title: 'पहली चिट्ठी', summary: 'मीरा को पहली चिट्ठी मिलती है।', plants: 'नीली स्याही', ends_on: 'चिट्ठी उसकी अपनी लिखावट में है।' },
      { title: 'आख़िरी चिट्ठी', summary: 'सच सामने आता है।', ends_on: 'कबीर शहर चला जाता है।' }] };
  const clean = cleanPartPlan(plan, 2);
  assert.equal(clean.title, 'चिट्ठियों का रहस्य');
  assert.deepEqual(clean.parts.map((row) => row.part), [1, 2]);
  assert.equal(clean.parts[1].plants, '');
  assert.equal(cleanPartPlan(plan, 3), null);
  assert.equal(cleanPartPlan({ ...plan, parts: [plan.parts[0], { ...plan.parts[1], ends_on: '' }] }, 2), null);
  assert.equal(cleanPartPlan(plan, 4), null);

  const item = { id: 'authored_abc', title: 'आख़िरी चिट्ठी', status: 'pending', parts_total: 1, parts_done: 0,
    content_submission: { input_kind: 'brief', brief: 'b', story_profile: { genre: 'mystery_thriller_suspense', ending_type: 'resolved' } } };
  const entries = partEntries(item, clean, true);
  assert.deepEqual(entries.map((row) => row.id), ['authored_abc_part1', 'authored_abc_part2']);
  assert.deepEqual(entries.map((row) => row.title), ['आख़िरी चिट्ठी · भाग 1', 'आख़िरी चिट्ठी · भाग 2']);
  const [one, two] = entries.map((row) => row.content_submission.story_profile);
  assert.equal(one.series_id, two.series_id);
  assert.match(one.series_id, /^[a-z][a-z0-9_]{0,31}$/);
  assert.deepEqual([one.episode_number, two.episode_number], [1, 2]);
  assert.equal(one.ending_type, 'series_cliffhanger');
  assert.equal(two.ending_type, 'resolved');
  assert.equal(one.series_title, 'चिट्ठियों का रहस्य');
  assert.deepEqual(entries[1].content_submission.part_plan, { part: 2, of: 2, plan: clean });
  assert.equal(item.content_submission.story_profile.series_id, undefined);
  assert.equal(partSeriesId({ series_id: 'night_bus' }, 'x'), 'night_bus');
  assert.match(partSeriesId({}, 'The Night Bus!'), /^the_night_bus_[a-f0-9]{8}$/);
  const numbered = partEntries({ ...item, content_submission: { ...item.content_submission,
    story_profile: { series_id: 'night_bus', episode_number: 4 } } }, clean, false);
  assert.deepEqual(numbered.map((row) => row.content_submission.story_profile.episode_number), [4, 5]);
  assert.equal(numbered[0].title, 'आख़िरी चिट्ठी · Part 1');
});

test('new queue entries keep their content in a checked submission file, not in books.json', async () => {
  const { createHash } = require('node:crypto');
  const files = new Map([['A/state/brand.json', { data: { content: { youtube_language: 'hi' } } }],
    ['A/state/books.json', { data: { queue: [] } }]]);
  const raw = new Map();
  const intake = load('app/api/authored/route.ts', { '@/lib/api-auth': routeAuth, '@/lib/drive': {
    folioCaseRoot: async () => 'A', findFolder: async (name, parent) => ({ id: parent + '/' + name }),
    ensureFolder: async (name, parent) => parent + '/' + name,
    getNamedJson: async (folder, name) => files.get(folder + '/' + name),
    putFile: async (folder, name, value) => { raw.set(folder + '/' + name, Buffer.from(value));
      files.set(folder + '/' + name, { id: name, data: JSON.parse(value) }); } } });
  const scenes = [{ chapter: 'एक', narration: 'पहला दृश्य।', visual_prompt: 'A door' }, { chapter: 'दो', narration: 'दूसरा दृश्य।', visual_prompt: 'A key' }];
  const response = await intake.POST(portalRequest('/api/authored', { preset: 'original_story', input_kind: 'authored',
    title: 'Two scenes', author: 'Creator', category: 'Drama', rights_reference: 'Original', scenes }));
  assert.equal(response.status, 201);
  const entry = files.get('A/state/books.json').data.queue[0];
  assert.equal(entry.content_submission.scenes, undefined);
  assert.equal(entry.content_submission.preset, 'original_story');
  const name = `A/state/submissions/${entry.submission_ref.file}`;
  assert.deepEqual(files.get(name).data.scenes.map((row) => row.narration), ['पहला दृश्य।', 'दूसरा दृश्य।']);
  assert.equal(entry.submission_ref.sha256, createHash('sha256').update(raw.get(name)).digest('hex'));
  assert.deepEqual(entry.submission_ref.keys, ['scenes']);
});

test('shot locks copy the previewed plan per scene or for the whole episode', () => {
  const { updateShotLocks } = load('lib/shot-locks.ts');
  const episode = { script: { scenes: [{ scene_id: 1 }, { scene_id: 2 }] }, shot_locks: {} };
  const plan = { 1: { version: 1, frames: 200, shots: [{ number: 1 }] }, 2: { version: 1, frames: 90, shots: [{ number: 1 }] } };
  const one = updateShotLocks(episode, plan, [2], true, 'editor', 'NOW');
  assert.deepEqual(Object.keys(one.locks), ['2']);
  assert.equal(one.locks['2'].frames, 90);
  assert.equal(one.locks['2'].locked_by, 'editor');
  const all = updateShotLocks({ ...episode, shot_locks: one.locks }, plan, 'all', true, 'editor');
  assert.deepEqual(Object.keys(all.locks).sort(), ['1', '2']);
  assert.deepEqual(updateShotLocks({ ...episode, shot_locks: all.locks }, null, [1], false, 'editor').locks, { 2: all.locks['2'] });
  assert.match(updateShotLocks(episode, null, 'all', true, 'e').error, /Drive Preview first/);
  assert.match(updateShotLocks(episode, plan, [7], true, 'e').error, /scenes from this episode/);
  assert.match(updateShotLocks({ ...episode, youtube_upload: { youtube_video_id: 'v' } }, plan, 'all', true, 'e').error, /uploaded/);
});

test('auto-repair offers every repairable scene finding and stages chosen repairs without saving', () => {
  const scene = { scene_id: 2, narration: 'फोन बजा। क्या हुआ?', visual_prompt: 'Phone' };
  const folder = { id: 'episode', name: 'ep_book_010_p1' };
  let current = { folder, files: [], episode: { script: { scenes: [scene, { scene_id: 3, narration: 'अंत।', visual_prompt: 'End' }] } },
    editRevision: 'original',
    review: { issues: [{ scene_id: 2, issue: 'Original example not labeled', suggested_fix: 'Label it' },
      { scene_id: 3, issue: 'Quote gone', claim_trace: { spoken: 'यह लाइन अब नहीं है' } }, { scene_id: null, issue: 'Whole episode' }] } };
  const writes = [];
  const h = harness('app/buffer/page.tsx', null, {
    '@/components/cue-editor': { CueEditor: 'cue-editor' },
    '@/components/pronunciation-editor': { PronunciationEditor: 'pronunciation-editor' },
    '@/components/draft-review': { DraftReview: 'draft-review', hasDraftReview: () => false },
    'next/image': { __esModule: true, default: 'image' },
    '@/components/scene-repair-dialog': { SceneRepairDialog: 'scene-repair' },
    '@/components/story-review-panel': { StoryReviewPanel: 'story-review-panel' },
    '@/components/cast-review-panel': { CastReviewPanel: 'cast-review-panel' },
    '@/components/episode-history-panel': { EpisodeHistoryPanel: 'episode-history-panel' },
    '@/components/auto-repair-panel': { AutoRepairPanel: 'auto-repair-panel' },
    '@/components/visual-checks': { VisualChecks: 'visual-checks' },
    '@/components/ui': {
      Loading: 'loading', Notice: 'notice', PageHeader: 'header', StatusPill: 'status',
      useTabs: (items, fallback) => ({ active: fallback || items[0].id, select() {}, prefix: 'review' }),
      TabList: 'tab-list', TabPanel: 'tab-panel',
      useApi: (url) => ({ data: url.includes('action=buffer') ? { episodes: [folder] } : current,
        setData: (value) => { current = value; }, refresh: async () => {} }),
      postJson: async (_, payload) => { writes.push(payload); },
    },
  });
  h.nodes(h.render(), (node) => node.type === 'button' && node.props.className?.includes('episode-item'))[0].props.onClick();
  const panel = h.nodes(h.render(), (node) => node.type === 'auto-repair-panel')[0];
  assert.deepEqual(panel.props.targets.map((row) => row.scene.scene_id), [2]);
  assert.equal(panel.props.targets[0].finding.suggestion, 'Label it');
  panel.props.onApply([{ scene, segments: ['एक काल्पनिक मिसाल: फोन बजा। क्या हुआ?'], key: 'auto-2-0' }]);
  assert.equal(current.episode.script.scenes[0].narration, 'एक काल्पनिक मिसाल: फोन बजा। क्या हुआ?');
  assert.equal(current.episode.script.scenes[1].narration, 'अंत।');
  assert.equal(writes.length, 0);
});

test('story sounds validate room, climax and echo and keep narrator holds in step with the cues', () => {
  const { validDirections, directionHolds, withStoryHolds, emptyDirection } = load('lib/production-plan.ts');
  const scenes = [{ narration: 'नील ने दो बार ताली बजाई। फिर सब चुप हो गए।' }];
  const cue = { kind: 'double_clap', prompt: 'Two sharp hand claps in a stone courtyard', source: 'auto',
    anchor: 'बजाई', occurrence: 1, offset_ms: 0, duration_ms: 800 };
  const direction = (changes) => [{ ...emptyDirection(), cues: [{ ...cue, ...changes }] }];
  assert.ok(validDirections(direction({ room: true, moment: 'climax' }), scenes));
  assert.ok(validDirections(direction({ echo: true }), scenes));
  for (const changes of [{ moment: 'climax' }, { room: 'yes' }, { echo: 1 }, { room: true, moment: 'finale' }])
    assert.equal(validDirections(direction(changes), scenes), false);
  // Same numbers as src/foliocase/audio/story_sounds.py.
  assert.deepEqual(directionHolds(direction({ room: true })[0]), [{ anchor: 'बजाई', occurrence: 1, hold_ms: 1950 }]);
  assert.deepEqual(directionHolds(direction({ room: true, moment: 'climax', duration_ms: 3000 })[0]),
    [{ anchor: 'बजाई', occurrence: 1, hold_ms: 6100, moment: 'climax' }]);
  assert.deepEqual(directionHolds(direction({ room: true, gain_percent: 0 })[0]), []);
  assert.deepEqual(directionHolds({ ...direction({ room: true })[0], silent: true }), []);
  const stale = { scene_id: 1, narration: scenes[0].narration, story_holds: [{ anchor: 'old', occurrence: 1, hold_ms: 1 }] };
  assert.equal('story_holds' in withStoryHolds(stale, emptyDirection()), false);
  assert.equal(withStoryHolds(stale, direction({ room: true })[0]).story_holds[0].hold_ms, 1950);
  assert.equal(stale.story_holds[0].anchor, 'old');
});

test('the cue editor turns a sound into a story moment, a climax or a memory', () => {
  const changes = [];
  const direction = { silent: false, protect: [], cues: [{ kind: 'glass_clink', anchor: 'बजाई', occurrence: 1, offset_ms: 0, duration_ms: 450 }] };
  const h = harness('components/cue-editor.tsx', null, {}, 'CueEditor',
    { narration: 'नील ने ताली बजाई।', direction, onChange: (value) => changes.push(value) });
  const box = (text) => h.nodes(h.render(), (node) => node.type === 'label' &&
    JSON.stringify(node.props.children).includes(text))[0].props.children[0];
  box('its own moment').props.onChange({ target: { checked: true } });
  box('as a memory').props.onChange({ target: { checked: true } });
  assert.equal(changes[0].cues[0].room, true);
  assert.equal(changes[1].cues[0].echo, true);
  const climax = harness('components/cue-editor.tsx', null, {}, 'CueEditor',
    { narration: 'नील ने ताली बजाई।', direction: changes[0], onChange: (value) => changes.push(value) });
  const label = climax.nodes(climax.render(), (node) => node.type === 'label' && JSON.stringify(node.props.children).includes('Climax'))[0];
  label.props.children[0].props.onChange({ target: { checked: true } });
  assert.equal(changes[2].cues[0].moment, 'climax');
});

test('ending_card false passes through import and the queue, other values are refused', () => {
  const { example } = load('lib/episode-examples.ts');
  const { parseEpisode } = load('lib/episode-import.ts');
  const { authoredQueueEntry } = load('lib/authored-queue.ts');
  const { draft } = parseEpisode(JSON.stringify({ ...example, ending_card: false }), false);
  assert.equal(authoredQueueEntry(draft, 'a', false).content_submission.ending_card, false);
  assert.equal('ending_card' in authoredQueueEntry({ ...draft, ending_card: true }, 'a', false).content_submission, false);
  assert.equal(authoredQueueEntry({ ...draft, ending_card: 'no' }, 'a', false), null);
  assert.throws(() => parseEpisode(JSON.stringify({ ...example, ending_card: 'no' }), false), /ending_card/);
});

test('fiction hides the narrator portrait by default and the setting must be a boolean', () => {
  const { defaults: profileDefaults, mergeProfile } = load('lib/channel-profile.ts');
  assert.equal(profileDefaults.content.narrator_avatar_fiction, false);
  const profile = JSON.parse(JSON.stringify(profileDefaults));
  profile.content.narrator_avatar_fiction = true;
  assert.equal(mergeProfile({}, profile).content.narrator_avatar_fiction, true);
  profile.content.narrator_avatar_fiction = 'yes';
  assert.throws(() => mergeProfile({}, profile), /narrator portrait/);
});

test('Buffer shows each scene its prompt corrections and image checks', () => {
  const { sceneVisualChecks } = load('lib/visual-checks.ts');
  const script = {
    visual_review: { status: 'done', corrections: [
      { scene_id: 2, issues: [{ kind: 'prop', detail: 'candle, not thread' }], original: 'Red thread', corrected: 'Candle stub' },
      { scene_id: 3, issues: [], original: 'x', corrected: 'y' }] },
    visual_qa: [{ file: 'scene_002.jpg', scene_id: 2, verdict: 'fail', action: 'regenerated', retry_verdict: 'pass',
      problems: [{ kind: 'photo_style', detail: 'photographic' }] }, { file: 'bad', scene_id: 2, verdict: 'maybe' }],
  };
  const checks = sceneVisualChecks(script, 2);
  assert.equal(checks.reviewStatus, 'done');
  assert.deepEqual(checks.corrections.map((row) => row.corrected), ['Candle stub']);
  assert.deepEqual(checks.qa.map((row) => [row.file, row.action, row.retry_verdict]), [['scene_002.jpg', 'regenerated', 'pass']]);
  assert.deepEqual(sceneVisualChecks({}, 2), { corrections: [], qa: [] });
});

test('restoring a script version brings back the story-sound holds of its cues', () => {
  const { restoredEpisode, historySnapshot } = load('lib/episode-history.ts');
  const { validDirections } = load('lib/production-plan.ts');
  const cue = { kind: 'glass_clink', anchor: 'बजाई', occurrence: 1, offset_ms: 0, duration_ms: 450, room: true };
  const scene = { scene_id: 1, narration: 'नील ने ताली बजाई।', visual_prompt: 'Neel' };
  const old = { script: { scenes: [scene] }, production_plan: { revision: 1, directions: [{ silent: false, protect: [], cues: [cue] }] } };
  const current = { script: { scenes: [{ ...scene }] }, production_plan: { revision: 2, directions: [{ silent: false, protect: [], cues: [] }] } };
  const restored = restoredEpisode(current, historySnapshot(old));
  assert.deepEqual(restored.script.scenes[0].story_holds, [{ anchor: 'बजाई', occurrence: 1, hold_ms: 1600 }]);
  const back = restoredEpisode({ ...old, script: { scenes: [{ ...scene, story_holds: [{ anchor: 'x', occurrence: 1, hold_ms: 1 }] }] } },
    historySnapshot(current));
  assert.equal('story_holds' in back.script.scenes[0], false);
  assert.ok(validDirections([{ silent: false, protect: [], cues: [{ ...cue, moment: null }] }], [scene]));
});

test('the preview shows each cut’s loudness and explains audio warnings in plain words', () => {
  const { audioLevel, audioWarnings } = load('lib/audio-level.ts');
  const python = fs.readFileSync(path.resolve(__dirname, '../../src/foliocase/publishing/production_review.py'), 'utf8');
  const block = python.slice(python.indexOf('AUDIO_WARNINGS = {'), python.indexOf('}', python.indexOf('AUDIO_WARNINGS = {')));
  assert.deepEqual(Object.keys(audioWarnings).sort(), [...block.matchAll(/"([a-z_]+)":/g)].map((m) => m[1]).sort());
  const manifest = { media_checks: {
    'episode.mp4': { integrated_lufs: -13.6, true_peak_dbtp: -2.1, audio_warnings: [] },
    'short.mp4': { integrated_lufs: -13.7, true_peak_dbtp: -1.5, audio_warnings: ['heavy_limiting', 'new_kind'],
      loudness_master: { limiter_loss_lu: 3.4 } } } };
  assert.deepEqual(audioLevel(manifest, 'episode.mp4'), { summary: '-13.6 LUFS · true peak -2.1 dBTP', warnings: [] });
  assert.deepEqual(audioLevel(manifest, 'short.mp4'), { summary: '-13.7 LUFS · true peak -1.5 dBTP · limiter 3.4 LU',
    warnings: [audioWarnings.heavy_limiting, 'new_kind'] });
  assert.equal(audioLevel({}, 'episode.mp4'), null);
  const render = { previewFolder: { id: 'current' }, previewRecords: { 'preview.json': manifest },
    previewFiles: ['episode.mp4', 'short.mp4'].map(name => ({ name, id: name })) };
  const h = harness('components/render-review.tsx', { variants: [] }, {}, 'RenderReview',
    { data: { ...render, folder: { id: 'buffer-folder' }, variants: [] }, section: 'buffer', onComparisonChange() {} });
  const pair = h.nodes(h.render(), n => n.props?.players)[0];
  const cuts = h.nodes(pair.type(pair.props), n => n.props?.players).map(cut => cut.type(cut.props));
  const lines = cuts.map(view => h.nodes(view, n => n.type === 'p' && JSON.stringify(n.props.children).includes('Audio'))[0]);
  assert.equal(lines[0].props.role, undefined);
  assert.equal(lines[1].props.role, 'alert');
  assert.ok(JSON.stringify(lines[1].props.children).includes('listen before approving'));
});

test('Buffer lists thumbnail and Short image checks apart from the scenes', () => {
  const { assetVisualChecks, sceneVisualChecks, assetLabel } = load('lib/visual-checks.ts');
  const script = { visual_qa: [
    { file: 'short_002.jpg', asset: 'short_2', scene_id: 2, verdict: 'pass', problems: [] },
    { file: 'thumbnail_base.jpg', asset: 'thumbnail', verdict: 'fail', action: 'regenerated',
      problems: [{ kind: 'text_in_image', detail: 'letters' }] },
    { file: 'scene_002.jpg', scene_id: 2, verdict: 'pass', problems: [] },
    { file: 'scene_002_v02.jpg', scene_id: 2, verdict: 'unchecked', problems: [], action: 'not checked: run budget reached' }] };
  assert.deepEqual(assetVisualChecks(script).map((row) => row.asset), ['thumbnail', 'short_2']);
  assert.deepEqual(sceneVisualChecks(script, 2).qa.map((row) => [row.file, row.verdict]),
    [['scene_002.jpg', 'pass'], ['scene_002_v02.jpg', 'unchecked']]);
  assert.equal(assetLabel('thumbnail'), 'Thumbnail');
  assert.equal(assetLabel('short_2'), 'Short image 2');
});

test('video styles match the renderer and the channel defaults validate', () => {
  const { defaults, mergeProfile, videoStyles, viewProfile } = load('lib/channel-profile.ts');
  const python = fs.readFileSync(path.resolve(__dirname, '../../src/foliocase/video/video_style.py'), 'utf8');
  const styles = [...python.match(/^STYLES = \(([^)]*)\)/m)[1].matchAll(/"([^"]+)"/g)].map((match) => match[1]);
  assert.deepEqual(Object.keys(videoStyles), styles);
  const pythonDefaults = Object.fromEntries([...python.match(/^DEFAULTS = \{([^}]*)\}/m)[1].matchAll(/"(\w+)": "([^"]+)"/g)]
    .map((match) => [match[1], match[2]]));
  assert.deepEqual({ books: defaults.content.video_style_books, fiction: defaults.content.video_style_fiction }, pythonDefaults);
  const profile = structuredClone(defaults);
  const choose = (books, fiction) => mergeProfile({}, { ...profile, content: { ...profile.content, video_style_books: books, video_style_fiction: fiction } });
  assert.equal(choose('image', '2.5d').content.video_style_fiction, '2.5d');
  assert.equal(viewProfile(choose('image', 'image')).content.video_style_books, 'image');
  assert.equal(choose('video', 'image').content.video_style_books, 'video');
  assert.throws(() => choose('2.5d', ''), /Video \(TakeLab\)/);
  assert.equal(viewProfile({}).content.video_style_books, '2.5d');
});

test('an episode video style can change until its release starts', () => {
  const { pinnedVideoStyle, updateVideoStyle, videoStyleLocked } = load('lib/video-style.ts');
  const episode = { episode_id: 'ep_book_001_p1', script: { scenes: [] } };
  assert.equal(pinnedVideoStyle(episode), null);
  const changed = updateVideoStyle(episode, '2.5d');
  assert.equal(changed.episode.video_style, '2.5d');
  assert.equal(episode.video_style, undefined);
  assert.equal(pinnedVideoStyle(changed.episode), '2.5d');
  assert.equal(updateVideoStyle(episode, 'video').episode.video_style, 'video');
  const takeLab = { ...episode, video_style: 'video', takelab_preview: { scene_id: 1 } };
  assert.equal(updateVideoStyle(takeLab, 'video').episode.takelab_preview, takeLab.takelab_preview);
  assert.equal(updateVideoStyle(takeLab, 'image').episode.takelab_preview, undefined);
  for (const upload of [{ youtube_video_id: 'v' }, { approved_preview_sha256: 'a' }, { short_status: 'failed' }]) {
    assert.equal(videoStyleLocked({ ...episode, youtube_upload: upload }), true);
    assert.match(updateVideoStyle({ ...episode, youtube_upload: upload }, 'image').error, /release has started/);
  }
  assert.equal(videoStyleLocked({ ...episode, youtube_upload: {} }), false);
});

test('the preview shows how many shots used 2.5D and why any kept the still image', () => {
  const { videoStyleReport } = load('lib/video-style.ts');
  assert.equal(videoStyleReport({}), null);
  assert.deepEqual(videoStyleReport({ video_style: { style: 'video' }, takelab: { scene_id: 1 } }), {
    title: 'Video (TakeLab)', lines: ['TakeLab motion in Long scene 1'], fallbacks: [],
  });
  const report = videoStyleReport({ video_style: {
    style: '2.5d',
    long: { modes: { depth: 40, image: 1 }, clips_from_shards: 33, fallbacks: { s004_sh02: 'depth render failed (timeout)' } },
    short: { modes: { depth: 9 }, clips_from_shards: 0 },
  } });
  assert.equal(report.title, '2.5D');
  assert.deepEqual(report.lines, ['Long: 40 2.5D shots, 1 still (33 made by parallel jobs)', 'Short: 9 2.5D shots']);
  assert.deepEqual(report.fallbacks, ['s004_sh02: depth render failed (timeout)']);
  const unavailable = videoStyleReport({ video_style: { style: '2.5d', fallback: 'depth model not installed' } });
  assert.deepEqual(unavailable.fallbacks, ['Whole episode: depth model not installed']);
  assert.deepEqual(videoStyleReport({ video_style: { style: 'image' } }), { title: 'Image', lines: [], fallbacks: [] });
});

test('portal clue lines match whole words with spaces collapsed, like the M1 story review', () => {
  const { spokenPhrase, bibleProblems } = load('lib/story-bible-check.ts');
  const line = 'सिक्का रिसीवर से चिपककर हल्का सा काँपा';
  assert.equal(spokenPhrase(`तभी  सिक्का रिसीवर से\nचिपककर हल्का सा काँपा।`, line), true);
  assert.equal(spokenPhrase(`तभी ${line}कर रुका।`, line), false);
  assert.equal(spokenPhrase(`एक${line}।`, line), false);
  assert.equal(spokenPhrase('(a+b) बराबर', 'a+b'), true);
  assert.equal(spokenPhrase('कुछ भी', ''), false);
  const { example } = load('lib/episode-examples.ts');
  const story = JSON.parse(JSON.stringify(example));
  const clue = story.story_bible.mystery.clues[0];
  const scene = story.scenes[clue.planted_scene_id - 1];
  scene.narration = scene.narration.replace(clue.evidence, `${clue.evidence}कर`);
  assert.ok(bibleProblems(story.story_bible, story.scenes, story.scenes, { mystery: true }).some((row) => /whole words/.test(row)));
  clue.evidence = '';
  assert.ok(bibleProblems(story.story_bible, story.scenes, story.scenes, { mystery: true }).some((row) => /quote the exact words/.test(row)));
});

test('a Buffer edit to a story waiting at review asks for a re-check, and approval waits for it', async () => {
  const { storyDecision, storyEditNeedsReview, storyRecheckNeeded } = load('lib/story-approval.ts');
  const waiting = { status: 'awaiting_visuals', story_review: { version: 2, status: 'blocked', review_sha256: 'r', findings: [], similarity: [] } };
  assert.equal(storyEditNeedsReview(waiting, ['क', 'ख'], ['क', 'ख']), false);
  assert.equal(storyEditNeedsReview(waiting, ['क', 'ख'], ['क', 'ग']), true);
  assert.equal(storyEditNeedsReview({ ...waiting, status: 'buffered' }, ['क'], ['ग']), false);
  assert.equal(storyEditNeedsReview({ status: 'awaiting_visuals' }, ['क'], ['ग']), false);
  assert.equal(storyRecheckNeeded(waiting), false);
  assert.equal(storyRecheckNeeded({ ...waiting, story_review_outdated: true }), true);
  assert.equal(storyRecheckNeeded({ ...waiting, story_review_outdated: true, youtube_upload: { youtube_video_id: 'v' } }), false);
  const passing = { ...waiting, story_review: { ...waiting.story_review, status: 'pass' }, story_review_outdated: true };
  assert.match(storyDecision(passing, { review_sha256: 'r', similarity_decisions: {} }, 'editor').error, /Re-check/);

  const calls = [], writes = [];
  let saved = { episode_id: 'ep_story_007_p1', ...waiting, story_review_outdated: true, script: { scenes: [] } };
  const { POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null, session: { user: { name: 'Editor' } } }), apiError: (error) => { throw error; } },
    '@/lib/github': { dispatchWorkflow: async (...args) => { calls.push(args); } },
    '@/lib/request-origin': { sameOrigin: () => true },
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }), listFiles: async () => [{ id: 'episode' }],
      getNamedJson: async () => ({ id: 'file', data: saved }),
      putFile: (...args) => { writes.push(args); },
    },
  });
  const recheck = () => POST(new Request('http://localhost/api/drive', { method: 'POST',
    body: JSON.stringify({ action: 'recheckStory', id: 'episode' }) }));
  assert.equal((await recheck()).status, 202);
  assert.deepEqual(calls, [['m1_write_buffer.yml', { episode: 'ep_story_007_p1' }]]);
  assert.deepEqual(writes, []);
  saved = { ...saved, story_review_outdated: undefined };
  assert.equal((await recheck()).status, 409);
  assert.equal(calls.length, 1);
});

test('a locked story can fix a clue line by quoting words its scene actually says', async () => {
  const { updateClueLine } = load('lib/story-approval.ts');
  const episode = { status: 'awaiting_visuals', story_review: { status: 'blocked' }, script: {
    scenes: [{ scene_id: 11, narration: 'तभी सिक्का रिसीवर से चिपक गया और हल्का सा काँपा।' }],
    story_bible: { premise: 'p', mystery: { clues: [{ id: 'jail_call', planted_scene_id: 11, evidence: 'सिक्का रिसीवर से चिपककर हल्का सा काँपा' }] } } } };
  const ok = updateClueLine(episode, 'jail_call', '  सिक्का रिसीवर से  चिपक गया ');
  assert.equal(ok.episode.script.story_bible.mystery.clues[0].evidence, 'सिक्का रिसीवर से चिपक गया');
  assert.equal(ok.episode.story_review_outdated, true);
  assert.equal(ok.episode.script.story_bible.premise, 'p');
  assert.equal(episode.script.story_bible.mystery.clues[0].evidence, 'सिक्का रिसीवर से चिपककर हल्का सा काँपा');
  assert.match(updateClueLine(episode, 'jail_call', 'सिक्का रिसीवर से चिपककर').error, /Scene 11 does not say/);
  assert.match(updateClueLine(episode, 'jail_call', 'सिक्का रिसी').error, /Scene 11 does not say/);
  assert.match(updateClueLine(episode, 'other', 'सिक्का').error, /Choose a clue/);
  assert.match(updateClueLine(episode, 'jail_call', ' ').error, /at most 200/);
  assert.match(updateClueLine({ ...episode, status: 'buffered' }, 'jail_call', 'सिक्का').error, /waiting at its review/);
  assert.match(updateClueLine({ ...episode, youtube_upload: { approved_preview_sha256: 'a' } }, 'jail_call', 'सिक्का').error, /waiting/);

  const writes = [];
  const { POST } = load('app/api/drive/route.ts', {
    '@/lib/api-auth': { requireUser: async () => ({ response: null, session: { user: { name: 'Editor' } } }), apiError: (error) => { throw error; } },
    '@/lib/request-origin': { sameOrigin: () => true },
    '@/lib/drive': {
      folioCaseRoot: async () => 'root', findFolder: async (name) => ({ id: name }), listFiles: async () => [{ id: 'episode' }],
      ensureFolder: async () => 'history', getNamedJson: async () => ({ id: 'file', data: episode }),
      putFile: async (...args) => { writes.push(args); },
    },
  });
  const send = (evidence) => POST(new Request('http://localhost/api/drive', { method: 'POST',
    body: JSON.stringify({ action: 'setClueLine', id: 'episode', clue_id: 'jail_call', evidence }) }));
  assert.equal((await send('चिपककर')).status, 409);
  assert.equal(writes.length, 0);
  assert.equal((await send('हल्का सा काँपा')).status, 200);
  assert.equal(writes[0][0], 'history');
  const saved = JSON.parse(writes[1][2]);
  assert.equal(writes[1][1], 'episode.json');
  assert.equal(saved.script.story_bible.mystery.clues[0].evidence, 'हल्का सा काँपा');
  assert.equal(saved.story_review_outdated, true);
});

test('a blocked story review from older checks offers a re-check; an older passing one does not', () => {
  const { storyRecheckNeeded, storyReviewVersion } = load('lib/story-approval.ts');
  const python = fs.readFileSync(path.resolve(__dirname, '../../src/foliocase/editorial/story_review.py'), 'utf8');
  assert.equal(storyReviewVersion, Number(python.match(/^REVIEW_VERSION = (\d+)/m)[1]));
  const waiting = { status: 'awaiting_visuals' };
  assert.equal(storyRecheckNeeded({ ...waiting, story_review: { status: 'blocked', version: 1 } }), true);
  assert.equal(storyRecheckNeeded({ ...waiting, story_review: { status: 'blocked' } }), true);
  assert.equal(storyRecheckNeeded({ ...waiting, story_review: { status: 'blocked', version: storyReviewVersion } }), false);
  assert.equal(storyRecheckNeeded({ ...waiting, story_review: { status: 'pass', version: 1 } }), false);
});
