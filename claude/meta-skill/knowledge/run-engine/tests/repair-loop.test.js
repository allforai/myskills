// Declared QA repair loops: a failed QA node with a usable current report must
// reach its declared repair node, bounded, without letting an arbitrary failed
// dependency satisfy a successor and without releasing closure before the QA
// rerun passes.
const test = require('node:test')
const assert = require('node:assert/strict')
const core = require('../engine-core.js')
const { pipeline } = require('./harness-doubles.js')
const { makeFakeAgent } = require('./fake-agent.js')
const { makeLedgerDouble, ledgerResponses } = require('./ledger-double.js')

const LOOP = {
  scope: 'orders-export',
  qa_node_ids: ['verify'],
  repair_node_id: 'repair',
  closure_node_ids: ['accept'],
  max_attempts: 2
}

// The spent budget is no longer summarized out of workflow.json by the load-dag agent:
// it is read from the canonical repair-authorization ledger. These tests answer the
// engine's ledger prompts from `ledger-double.js` — a documented mock of the helper's
// decisions. `declared-loop.test.js` drives the REAL `repair_authorization.py` through
// the same prompts, and that test is the authority if the two ever disagree.
const ledgerFor = (spent = {}, loop = LOOP) => makeLedgerDouble({
  spent: Object.fromEntries((loop.qa_node_ids || [])
    .map(qa => [`${loop.repair_node_id}::${qa}`, spent[qa] || 0]).filter(([, n]) => n > 0))
})

// A fake agent that answers every ledger label from `ledger` and the rest from the test.
const agentWith = (ledger, responses) => makeFakeAgent({ ...ledgerResponses(ledger), ...responses })

// The authorize/start labels a dispatch of `repairNodeId` produces, in order.
const ledgerLabels = agent => agent.calls.map(c => c.label)
  .filter(l => /^repair-(authorize|start|settle):/.test(l))

const nodes = () => [
  { node_id: 'implement', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
  { node_id: 'verify', capability: 'x', hard_blocked_by: ['implement'], exit_artifacts: [] },
  { node_id: 'repair', capability: 'x', hard_blocked_by: ['verify'], exit_artifacts: [] },
  { node_id: 'accept', capability: 'x', hard_blocked_by: ['repair'], exit_artifacts: [] }
]

const passed = id => ({ node_id: id, outcome: 'passed', artifacts_written: [`art/${id}`], blocking_findings: [] })
const qaFailed = id => ({
  node_id: id, outcome: 'hard_fail', artifacts_written: [`art/${id}-report.json`],
  blocking_findings: [{ type: 'cross_node', detail: 'export column missing', suspected_root_node: 'implement' }]
})

test('DAG_SCHEMA carries repair_loops', () => {
  assert.ok(core.DAG_SCHEMA.properties.repair_loops, 'repair_loops missing from DAG_SCHEMA')
})

test('loadDagPrompt asks for the declared required_repair_loops', () => {
  const p = core.loadDagPrompt()
  assert.match(p, /unattended-run-readiness-spec\.json/)
  assert.match(p, /required_repair_loops/)
})

test('qaReportUsable: a QA verdict on disk is repairable', () => {
  assert.equal(core.qaReportUsable(qaFailed('verify')), true)
})

test('qaReportUsable: a QA node that published nothing is not repairable', () => {
  assert.equal(core.qaReportUsable({
    node_id: 'verify', outcome: 'hard_fail', artifacts_written: [],
    blocking_findings: [{ type: 'cross_node' }]
  }), false)
})

test('qaReportUsable: infrastructure failures carry no QA verdict', () => {
  for (const type of ['invalid_artifact_gate', 'deadlock', 'safety_warning', 'needs_iteration', 'exhausted_retries']) {
    assert.equal(core.qaReportUsable({
      node_id: 'verify', outcome: 'hard_fail', artifacts_written: ['art/verify-report.json'],
      blocking_findings: [{ type }]
    }), false, `${type} must not open a repair loop`)
  }
})

test('qaReportUsable: a passing node is never a repair trigger', () => {
  assert.equal(core.qaReportUsable(passed('verify')), false)
})

const ctx = (open = []) => ({ loops: [LOOP], open: new Map(open) })

test('computeReady: the declared repair node is ready on an open failed QA', () => {
  const ready = core.computeReady(nodes(), new Set(['implement']), ctx([['verify', LOOP]])).map(n => n.node_id)
  assert.deepEqual(ready, ['repair'])
})

test('computeReady: an undeclared successor never runs on a failed dependency', () => {
  const extra = nodes().concat([{ node_id: 'ship', capability: 'x', hard_blocked_by: ['verify'], exit_artifacts: [] }])
  const ready = core.computeReady(extra, new Set(['implement']), ctx([['verify', LOOP]])).map(n => n.node_id)
  assert.ok(!ready.includes('ship'), 'a failed dependency must not satisfy an undeclared successor')
})

test('computeReady: declared closure waits for the QA rerun, not the repair', () => {
  const ready = core.computeReady(nodes(), new Set(['implement', 'repair']), ctx([['verify', LOOP]])).map(n => n.node_id)
  assert.ok(!ready.includes('accept'), 'closure must not start while its QA node is still failed')
})

test('computeReady: closing the loop re-queues the QA node before closure', () => {
  const ready = core.computeReady(nodes(), new Set(['implement', 'repair']), ctx()).map(n => n.node_id)
  assert.deepEqual(ready, ['verify'], 'closure stays blocked until the QA node itself completes')
})

test('computeReady: closure is released only once the QA node completes', () => {
  const ready = core.computeReady(nodes(), new Set(['implement', 'repair', 'verify']), ctx()).map(n => n.node_id)
  assert.deepEqual(ready, ['accept'])
})

test('runEngine: failed QA reaches repair, reruns QA, then releases closure', async () => {
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: [qaFailed('verify'), passed('verify')],
    repair: passed('repair'),
    accept: passed('accept'),
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete')
  assert.equal(agent.counters.repair, 1, 'repair node must be dispatched')
  assert.equal(agent.counters.verify, 2, 'QA must rerun after repair')
  assert.equal(agent.counters['commit:verify'], 1, 'only the passing QA run commits')
  const order = agent.calls.filter(c => ['verify', 'repair', 'accept'].includes(c.label)).map(c => c.label)
  assert.deepEqual(order, ['verify', 'repair', 'verify', 'accept'])
})

test('runEngine: a QA failure with no usable report is not routed to repair', async () => {
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: { node_id: 'verify', outcome: 'hard_fail', artifacts_written: [], blocking_findings: [{ type: 'cross_node' }] },
    'commit:implement': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters.repair, undefined)
})

test('runEngine: an undeclared QA failure still stops the run', async () => {
  const dag = { nodes: nodes(), completed: [], repair_loops: [] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: qaFailed('verify'),
    'commit:implement': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters.repair, undefined)
})

test('runEngine: repair attempts are bounded by the declared budget', async () => {
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: qaFailed('verify'),
    repair: passed('repair'),
    'commit:implement': {}, 'commit:repair': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters.repair, LOOP.max_attempts, 'repair must stop at max_attempts')
  assert.equal(agent.counters.accept, undefined, 'closure never runs on an unrepaired QA failure')
  assert.equal(agent.counters['commit:verify'], undefined, 'a failed QA node is never committed')
})

// --- a routed repair never swallows another node's terminal policy signal ---

// Wave cap: an engine that never settles must fail loudly instead of spinning.
// phase() is called outside the pipeline's error handling, so a throw here escapes.
const cappedPhase = (max = 40) => {
  let calls = 0
  return () => { if (++calls > max) throw new Error('engine did not settle: wave cap exceeded') }
}

const withIter = () => nodes().concat([
  { node_id: 'iter', capability: 'x', hard_blocked_by: ['implement'], exit_artifacts: [] }
])

const runPolicy = onNeedsIteration => ({
  status: 'run_policy_ready',
  policy: { on_repeated_failure: 'halt', on_safety_warning: 'continue', on_needs_iteration: onNeedsIteration }
})

// The concept-acceptance coverage gate (ADR 0008): every behaviour mapping either has
// evidence or is named in missing_mappings. There is no score and no verdict; the gate
// fires on a non-empty list and proceeds on an empty one.
const MISSING = [{ mapping_id: 'bm-3', behaviour: 'frustration lowers difficulty', expected_evidence: 'runtime probe' }]
const gateNamed = (id, missing = MISSING) => ({
  node_id: id, outcome: 'passed', artifacts_written: ['.allforai/concept-acceptance/acceptance-report.json'],
  blocking_findings: [], missing_mappings: missing
})
const gateCovered = id => gateNamed(id, [])

test('runEngine: an accepted-with-gaps node in a repair wave is not reported complete', async () => {
  const dag = { nodes: withIter(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'run-policy': runPolicy('accept'),
    'load-dag': dag,
    implement: passed('implement'),
    verify: [qaFailed('verify'), passed('verify')],
    repair: passed('repair'),
    accept: passed('accept'),
    // A re-run of an accepted node may report anything; it must never be re-run.
    iter: [gateNamed('iter'), gateCovered('iter')],
    'policy:on_needs_iteration': { action: 'accept' },
    'iteration-report:iter': {},
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}, 'commit:iter': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'accepted_with_gaps', 'the recorded accept decision must survive the repair route')
  assert.equal(res.verified, false)
  assert.equal(agent.counters.iter, 1, 'an accepted node is never re-run into a passing verdict')
})

test('runEngine: an empty missing-mapping list proceeds without consulting the policy', async () => {
  const dag = { nodes: withIter(), completed: [], repair_loops: [] }
  const agent = agentWith(ledgerFor(), {
    'run-policy': runPolicy('halt_with_report'),
    'load-dag': dag,
    implement: passed('implement'), verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    iter: gateCovered('iter'),
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}, 'commit:iter': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'complete')
  assert.equal(agent.counters['policy:on_needs_iteration'], undefined, 'nothing fired')
  assert.equal(agent.counters['commit:iter'], 1)
})

test('runEngine: a scored acceptance verdict is refused by name, never read as a gate result', async () => {
  const dag = { nodes: withIter(), completed: [], repair_loops: [] }
  const agent = agentWith(ledgerFor(), {
    'run-policy': runPolicy('auto_fix_once'),
    'load-dag': dag,
    implement: passed('implement'), verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    iter: { ...gateCovered('iter'), acceptance_verdict: 'pass', overall_score: 91 },
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  const finding = res.hardFailures.find(f => f.node_id === 'iter').blocking_findings[0]
  assert.equal(finding.type, 'invalid_artifact_gate')
  assert.match(finding.detail, /scored verdict/)
  assert.equal(agent.counters['commit:iter'], undefined)
})

// A missing mapping under auto_fix_once is a bounded QA repair request: it reaches its
// declared repair node only through the ledger (ADR 0005, ADR 0006), and it is granted
// exactly once by the recorded policy however much budget the loop still holds.
const ITER_LOOP = { scope: 'concept', qa_node_ids: ['iter'], repair_node_id: 'iter-repair', closure_node_ids: [], max_attempts: 2 }
const withIterLoop = () => withIter().concat([
  { node_id: 'iter-repair', capability: 'x', hard_blocked_by: ['iter'], exit_artifacts: [] }
])
const iterAuthorizations = ledger => ledger.calls.filter(c => c.operation === 'authorize')

test('runEngine: a missing mapping is repaired once through the declared loop and the ledger, then the run stops', async () => {
  const dag = { nodes: withIterLoop(), completed: [], repair_loops: [ITER_LOOP] }
  const ledger = ledgerFor({}, ITER_LOOP)
  const agent = agentWith(ledger, {
    'run-policy': runPolicy('auto_fix_once'),
    'load-dag': dag,
    implement: passed('implement'), verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    iter: [gateNamed('iter'), gateCovered('iter')],
    'iter-repair': passed('iter-repair'),
    'policy:on_needs_iteration': { action: 'auto_fix_once' },
    'iteration-report:iter': {},
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}, 'commit:iter': {}, 'commit:iter-repair': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'iteration_repair_stopped', 'one repair, one rerun, then stop')
  assert.equal(agent.counters['iter-repair'], 1, 'the declared repair node ran once')
  assert.equal(agent.counters['iteration-repair:iter'], undefined, 'no in-node repair bypasses the ledger')
  const grants = iterAuthorizations(ledger)
  assert.equal(grants.length, 1, 'the repair was charged through the ledger')
  assert.deepEqual(grants[0].obligations, ['iter'])
  assert.equal(grants[0].repair_node_id, 'iter-repair')
  assert.equal(ledger.spentOf('iter-repair', 'iter'), 1)
  assert.equal(agent.counters.iter, 2, 'the gate reran after the repair')
  assert.equal(agent.counters['commit:iter'], 1, 'the passing rerun is committed')
})

test('runEngine: a mapping still missing after the one recorded repair stops the run, not a second route', async () => {
  const dag = { nodes: withIterLoop(), completed: [], repair_loops: [ITER_LOOP] }
  const ledger = ledgerFor({}, ITER_LOOP)
  const agent = agentWith(ledger, {
    'run-policy': runPolicy('auto_fix_once'),
    'load-dag': dag,
    implement: passed('implement'), verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    iter: gateNamed('iter'),
    'iter-repair': passed('iter-repair'),
    'policy:on_needs_iteration': { action: 'auto_fix_once' },
    'iteration-report:iter': {},
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}, 'commit:iter-repair': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters['iter-repair'], 1, 'the loop still had budget; the policy is what stopped it')
  assert.equal(iterAuthorizations(ledger).length, 1)
  assert.equal(agent.counters.iter, 2)
  const finding = res.hardFailures.find(f => f.node_id === 'iter').blocking_findings[0]
  assert.equal(finding.type, 'needs_iteration')
  assert.equal(agent.counters['commit:iter'], undefined)
})

test('runEngine: a missing mapping with no declared repair loop is an unauthorized repair and halts', async () => {
  const dag = { nodes: withIter(), completed: [], repair_loops: [] }
  const ledger = ledgerFor()
  const agent = agentWith(ledger, {
    'run-policy': runPolicy('auto_fix_once'),
    'load-dag': dag,
    implement: passed('implement'), verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    iter: gateNamed('iter'),
    'policy:on_needs_iteration': { action: 'auto_fix_once' },
    'iteration-report:iter': {},
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters.iter, 1, 'nothing repaired, nothing rerun')
  assert.equal(iterAuthorizations(ledger).length, 0, 'no grant was ever charged')
  assert.equal(agent.counters['iteration-repair:iter'], undefined)
})

test('runEngine: a missing mapping whose declared budget is spent halts without a dispatch', async () => {
  const dag = { nodes: withIterLoop(), completed: [], repair_loops: [ITER_LOOP] }
  const ledger = ledgerFor({ iter: ITER_LOOP.max_attempts }, ITER_LOOP)
  const agent = agentWith(ledger, {
    'run-policy': runPolicy('auto_fix_once'),
    'load-dag': dag,
    implement: passed('implement'), verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    iter: gateNamed('iter'),
    'iter-repair': passed('iter-repair'),
    'policy:on_needs_iteration': { action: 'auto_fix_once' },
    'iteration-report:iter': {},
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters['iter-repair'], undefined, 'an over-budget repair never runs')
  assert.equal(iterAuthorizations(ledger).length, 0)
  assert.equal(ledger.spentOf('iter-repair', 'iter'), ITER_LOOP.max_attempts, 'nothing further charged')
})

// --- the declared budget is per QA node, and it survives a restart ---

test('repairBudget: an omitted budget falls back to the documented default', () => {
  assert.equal(core.repairBudget({ repair_node_id: 'repair' }), 3)
})

test('repairBudget: an explicitly invalid budget fails closed, never to a default', () => {
  for (const max_attempts of [0, -1, 2.5, '2', null, true, {}]) {
    assert.equal(core.repairBudget({ repair_node_id: 'repair', max_attempts }), null,
      `max_attempts ${JSON.stringify(max_attempts)} must not silently become a default`)
  }
})

test('runEngine: an explicitly invalid budget routes nothing and stops the run', async () => {
  const badLoop = { ...LOOP, max_attempts: 0 }
  const dag = { nodes: nodes(), completed: [], repair_loops: [badLoop] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: qaFailed('verify'),
    'commit:implement': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters.repair, undefined, 'an unbounded loop must never dispatch a repair')
})

test('runEngine: recorded prior attempts are not reset by a restart', async () => {
  const dag = { nodes: nodes(), completed: ['implement'], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor({ verify: LOOP.max_attempts }), {
    'load-dag': dag,
    verify: qaFailed('verify'),
    repair: passed('repair'),
    'commit:repair': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters.repair, undefined, 'a spent budget must stay spent across a restart')
})

test('runEngine: a resumed run spends only the attempts it has left', async () => {
  const dag = { nodes: nodes(), completed: ['implement'], repair_loops: [LOOP] }
  const ledger = ledgerFor({ verify: 1 })
  const agent = agentWith(ledger, {
    'load-dag': dag,
    verify: qaFailed('verify'),
    repair: passed('repair'),
    'commit:repair': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters.repair, 1, 'one attempt was already recorded; only one remains')
  assert.equal(ledger.spentOf('repair', 'verify'), 2, 'and the ledger records the second, never a third')
})

test('runEngine: an unreadable ledger obligation stops the run instead of restarting the budget', async () => {
  // Consumption answers, but one obligation's spend cannot be read. The remaining budget
  // is then unknown, and a guess would hand out an attempt whose work may already exist.
  const base = ledgerFor()
  const corrupt = { fromPrompt: prompt => {
    const verdict = base.fromPrompt(prompt)
    if (verdict.obligations) {
      verdict.obligations = [{ repair_node_id: 'repair', qa_node_id: 'verify', spent: 'two' }]
    }
    return verdict
  } }
  const agent = agentWith(corrupt, {
    'load-dag': { nodes: nodes(), completed: ['implement'], repair_loops: [LOOP] },
    verify: qaFailed('verify'),
    repair: passed('repair'),
    'commit:repair': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(res.hardFailures[0].blocking_findings[0].type, 'invalid_repair_authorization')
  assert.match(res.hardFailures[0].blocking_findings[0].detail, /unreadable ledger obligation/)
  assert.equal(agent.counters.verify, undefined, 'no node runs on unreadable repair state')
})

test('loadDagPrompt no longer claims any authority over the spent budget', () => {
  const p = core.loadDagPrompt()
  assert.doesNotMatch(p, /repair_attempts/, 'the load-dag agent no longer reports attempts')
  assert.doesNotMatch(p, /repair_routes/, 'and no longer counts the legacy route ledger')
  assert.match(p, /Do NOT report repair budgets here/)
})

test('DAG_SCHEMA no longer accepts an agent-inferred attempt history', () => {
  assert.equal(core.DAG_SCHEMA.properties.repair_attempts, undefined)
})

// --- the attempt is charged through the canonical repair-authorization ledger ---

test('authorizationPrompt runs the canonical helper and forbids inventing a verdict', () => {
  const p = core.authorizationPrompt({ operation: 'consumption' })
  assert.match(p, /repair_authorization\.py/)
  assert.match(p, /repair-authorizations\.json/)
  assert.match(p, /exactly as the/)
  assert.match(p, /Do NOT invent/)
  assert.match(p, /edit the ledger file by hand/)
  assert.match(p, /\{"operation":"consumption"\}/, 'the request travels in the command itself')
})

test('authorizationPrompt shell-quotes a request that contains a quote', () => {
  const p = core.authorizationPrompt({ operation: 'authorize', repair_node_id: "it's" })
  assert.match(p, /'\\''/, 'a single quote is escaped for the shell, never left to split the command')
})

test('authorizationId is durable across a restart and unique per attempt', () => {
  const first = core.authorizationId('run-1', 'repair', { verify: 0 })
  assert.equal(first, core.authorizationId('run-1', 'repair', { verify: 0 }),
    'the same dispatch recomputes the same id, so the helper sees a replay, not a new charge')
  assert.notEqual(first, core.authorizationId('run-1', 'repair', { verify: 1 }),
    'the next attempt has a different prior spend, so it is a different dispatch')
  assert.notEqual(first, core.authorizationId('run-2', 'repair', { verify: 0 }))
  assert.equal(core.authorizationId('r', 'x', { b: 0, a: 1 }), core.authorizationId('r', 'x', { a: 1, b: 0 }),
    'obligation order is not part of the identity')
})

test('ledgerReceiptError refuses a forged, mismatched or missing receipt', () => {
  const ok = { status: 'authorized', authorization_id: 'a1', repair_node_id: 'repair', execution_allowed: false }
  const expect = { status: 'authorized', operation: 'authorize', authorization_id: 'a1',
    repair_node_id: 'repair', execution_allowed: false }
  assert.equal(core.ledgerReceiptError(ok, expect), null)
  assert.match(core.ledgerReceiptError(null, expect), /no verdict/)
  assert.match(core.ledgerReceiptError({ ...ok, authorization_id: 'other' }, expect), /names authorization/)
  assert.match(core.ledgerReceiptError({ ...ok, repair_node_id: 'elsewhere' }, expect), /names repair node/)
  assert.match(core.ledgerReceiptError({ ...ok, execution_allowed: true }, expect), /execution_allowed/)
  assert.match(core.ledgerReceiptError({ status: 'budget_exhausted' }, expect), /budget_exhausted/)
  assert.match(core.ledgerReceiptError({ status: 'blocked', untrusted: 'unresolved_authorization' }, expect),
    /unresolved_authorization/)
})

test('runEngine: the attempt is charged at the dispatch, after the route and before the work', async () => {
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: [qaFailed('verify'), passed('verify')],
    repair: passed('repair'),
    accept: passed('accept'),
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'complete')
  const labels = agent.calls.map(c => c.label)
  assert.deepEqual(ledgerLabels(agent),
    ['repair-authorize:repair', 'repair-start:repair', 'repair-settle:repair'],
    'one dispatch: charge, then the launch claim, then the settlement of what was observed')
  assert.ok(labels.indexOf('repair-route:verify:1') < labels.indexOf('repair-authorize:repair'),
    'the route opens first')
  assert.ok(labels.indexOf('repair-authorize:repair') < labels.indexOf('repair-start:repair'),
    'the charge is durable before the launch is claimed')
  assert.ok(labels.indexOf('repair-start:repair') < labels.indexOf('repair'),
    'and both are durable before the repair node runs')
  assert.ok(labels.indexOf('repair') < labels.indexOf('repair-settle:repair'),
    'the settlement records an execution that already happened')
})

test('runEngine: a repair that never delivers spends the declared budget, then stops', async () => {
  // The failure mode delivery-accounting could not bound: every attempt runs, produces
  // nothing measurable, and would cost nothing if the budget only charged for success.
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const ledger = ledgerFor()
  const agent = agentWith(ledger, {
    'load-dag': dag,
    implement: passed('implement'),
    verify: qaFailed('verify'),
    repair: passed('repair'),
    'verify:repair': { node_id: 'repair', status: 'repair', blocking_findings: [{ type: 'code_gaps' }] },
    'measure:repair': {},
    'commit:implement': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(res.hardFailures[0].node_id, 'repair')
  assert.equal(res.hardFailures[0].blocking_findings[0].type, 'unmeasured_repair_delivery')
  assert.equal(agent.counters.repair, LOOP.max_attempts, 'each non-delivery spent one declared attempt')
  assert.equal(agent.counters.verify, 1, 'and no non-delivery released the QA rerun')
  assert.equal(agent.counters.accept, undefined, 'closure never runs on an unrepaired QA failure')
  assert.equal(ledger.spentOf('repair', 'verify'), LOOP.max_attempts,
    'the canonical ledger charged one attempt per dispatch, delivery or not')
  assert.equal(ledgerLabels(agent).filter(l => l === 'repair-authorize:repair').length, LOOP.max_attempts)
})

// 2026-11-24: a repair edits shared source and stales completed nodes — some of them below
// its own direct dependencies, which the gate's withheld_by cannot name. After a delivery
// the engine re-checks completions the way the startup check does and reruns the stale ones
// in the same run, before the QA rerun, at no charge.
const staleNodes = () => [
  { node_id: 'build', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
  { node_id: 'lint', capability: 'x', hard_blocked_by: ['build'], exit_artifacts: [] },
  { node_id: 'verify', capability: 'x', hard_blocked_by: ['build'], exit_artifacts: [] },
  { node_id: 'repair', capability: 'x', hard_blocked_by: ['verify', 'lint'], exit_artifacts: ['art/repair.json'] },
  { node_id: 'accept', capability: 'x', hard_blocked_by: ['repair'], exit_artifacts: [] }
]
const repairArtifact = digest => [{ path: 'art/repair.json', exists: true, digest }]
// The repair's first dispatch delivers (gate withheld by its QA node and a completed
// sibling); once the QA rerun passed it is dispatched again and its gate passes.
const deliveringRepair = (ledger, responses) => agentWith(ledger, {
  'load-dag': { nodes: staleNodes(), completed: [], repair_loops: [LOOP] },
  build: passed('build'), lint: passed('lint'),
  verify: [qaFailed('verify'), passed('verify')],
  repair: passed('repair'), accept: passed('accept'),
  'measure:repair': { measurement: { artifacts: repairArtifact('d0'), withheld_by: ['verify'] } },
  'verify:repair': [
    { node_id: 'repair', status: 'repair', blocking_findings: [],
      measurement: { artifacts: repairArtifact('d1'), withheld_by: ['verify', 'lint'] } },
    { node_id: 'repair', status: 'passed', blocking_findings: [] }
  ],
  'commit-failures': {},
  ...responses
})
const stale = id => ({ node_id: id, status: 'repair', blocking_findings: [{ type: 'stale_evidence' }] })
const runsOf = (agent, ids) => agent.calls.map(c => c.label).filter(l => ids.includes(l))

test('runEngine: a delivery that stales a node below the repair\'s direct dependencies reruns it before the QA rerun', async () => {
  const ledger = ledgerFor()
  const agent = deliveringRepair(ledger, { 'regate:build': stale('build') })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete', JSON.stringify(res))
  assert.equal(agent.counters.build, 2, 'the stale node reran in the same run')
  assert.equal(agent.counters.lint, 2, 'and so did the completion built on it')
  assert.equal(agent.counters.verify, 2)
  const order = runsOf(agent, ['build', 'verify'])
  assert.deepEqual(order, ['build', 'verify', 'build', 'verify'], 'the QA rerun waited for the stale node')
  assert.equal(ledgerLabels(agent).filter(l => l === 'repair-authorize:repair').length, 1,
    'the delivery cost one attempt and the reruns cost none')
  assert.equal(ledger.spentOf('repair', 'verify'), 1)
})

test('runEngine: a completion whose re-check passes after a delivery is not rerun', async () => {
  const agent = deliveringRepair(ledgerFor(), {})
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete', JSON.stringify(res))
  assert.equal(agent.counters['regate:build'], 1, 'it was asked')
  assert.equal(agent.counters.build, 1)
  assert.equal(agent.counters.lint, 1)
})

test('runEngine: a missing re-check answer reruns the node', async () => {
  const agent = deliveringRepair(ledgerFor(), { 'regate:build': () => null })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete', JSON.stringify(res))
  assert.equal(agent.counters.build, 2, 'an unanswered gate is never a pass')
})

test('runEngine: a node broken by the repair fails on its own, with no extra charge', async () => {
  const ledger = ledgerFor()
  const agent = deliveringRepair(ledger, {
    'regate:build': stale('build'),
    build: [passed('build'), { node_id: 'build', outcome: 'hard_fail', artifacts_written: [],
      blocking_findings: [{ type: 'invalid_artifact_gate', detail: 'the build no longer compiles' }] }]
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'needs_diagnosis')
  assert.ok(res.hardFailures.some(f => f.node_id === 'build'), JSON.stringify(res.hardFailures))
  assert.equal(ledger.spentOf('repair', 'verify'), 1)
})

test('runEngine: a wave without a delivery asks no re-check', async () => {
  const agent = agentWith(ledgerFor(), {
    'load-dag': { nodes: nodes(), completed: [], repair_loops: [LOOP] },
    implement: passed('implement'), verify: [qaFailed('verify'), passed('verify')],
    repair: passed('repair'), accept: passed('accept')
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete')
  assert.ok(!agent.calls.some(c => c.label.startsWith('regate:')))
})

// 2026-11-23: the repair node waits on every QA node of its loop, and some of those wait on
// the one that failed, so they never run and the repair node never became ready. The run
// ended "exhausted" with nothing spent.
const PAIR_LOOP = { scope: 's', qa_node_ids: ['qa-a', 'qa-b'], repair_node_id: 'fix',
  closure_node_ids: [], max_attempts: 2 }
const chained = () => [
  { node_id: 'impl', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
  { node_id: 'qa-a', capability: 'x', hard_blocked_by: ['impl'], exit_artifacts: [] },
  { node_id: 'qa-b', capability: 'x', hard_blocked_by: ['qa-a'], exit_artifacts: [] },
  { node_id: 'fix', capability: 'x', hard_blocked_by: ['qa-a', 'qa-b'], exit_artifacts: [] }
]
const pairCtx = { loops: [PAIR_LOOP], open: new Map([['qa-a', PAIR_LOOP]]) }

test('computeReady: an open loop\'s repair node is ready while its sibling QA node waits on the failed one', () => {
  const ready = core.computeReady(chained(), new Set(['impl']), pairCtx).map(n => n.node_id)
  assert.deepEqual(ready, ['fix'])
})

test('computeReady: a routed repair node still waits on a dependency outside its loop', () => {
  const withPrep = [...chained().slice(0, 3),
    { node_id: 'prep', capability: 'x', hard_blocked_by: ['impl'], exit_artifacts: [] },
    { node_id: 'fix', capability: 'x', hard_blocked_by: ['qa-a', 'qa-b', 'prep'], exit_artifacts: [] }]
  const ready = core.computeReady(withPrep, new Set(['impl']), pairCtx).map(n => n.node_id)
  assert.deepEqual(ready, ['prep'])
})

// The waiver is only for a QA node that cannot run until the repair has: one that is ready,
// or merely waiting for unrelated work, must run first — otherwise it would judge source
// the repair is editing in the same wave.
test('computeReady: a routed repair node waits for a sibling QA node that can still run', () => {
  const independent = [
    { node_id: 'impl', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
    { node_id: 'docs', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
    { node_id: 'qa-a', capability: 'x', hard_blocked_by: ['impl'], exit_artifacts: [] },
    { node_id: 'qa-b', capability: 'x', hard_blocked_by: ['impl', 'docs'], exit_artifacts: [] },
    { node_id: 'fix', capability: 'x', hard_blocked_by: ['qa-a', 'qa-b'], exit_artifacts: [] }
  ]
  const ids = done => core.computeReady(independent, new Set(done), pairCtx).map(n => n.node_id)
  assert.deepEqual(ids(['impl', 'docs']), ['qa-b'], 'the sibling is ready: it runs, the repair waits')
  assert.deepEqual(ids(['impl']), ['docs'], 'the sibling waits on unrelated work: so does the repair')
  assert.deepEqual(ids(['impl', 'docs', 'qa-b']), ['fix'])
})

test('computeReady: a QA node of a loop that is not open is never waived', () => {
  const other = { scope: 't', qa_node_ids: ['qa-c'], repair_node_id: 'fix', closure_node_ids: [], max_attempts: 2 }
  const two = [...chained().slice(0, 3),
    { node_id: 'qa-c', capability: 'x', hard_blocked_by: ['later'], exit_artifacts: [] },
    { node_id: 'later', capability: 'x', hard_blocked_by: ['impl'], exit_artifacts: [] },
    { node_id: 'fix', capability: 'x', hard_blocked_by: ['qa-a', 'qa-b', 'qa-c'], exit_artifacts: [] }]
  const ready = core.computeReady(two, new Set(['impl']),
    { loops: [PAIR_LOOP, other], open: new Map([['qa-a', PAIR_LOOP]]) }).map(n => n.node_id)
  assert.deepEqual(ready, ['later'])
})

test('runEngine: a repair blocked behind never-run sibling QA nodes is dispatched, not reported exhausted', async () => {
  const ledger = makeLedgerDouble({})
  const agent = agentWith(ledger, {
    'load-dag': { nodes: chained(), completed: [], repair_loops: [PAIR_LOOP] },
    impl: passed('impl'), 'qa-a': [qaFailed('qa-a'), passed('qa-a')],
    'qa-b': passed('qa-b'), fix: passed('fix')
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete', JSON.stringify(res))
  assert.deepEqual(runsOf(agent, ['qa-a', 'qa-b', 'fix']).slice(0, 4), ['qa-a', 'fix', 'qa-a', 'qa-b'])
  assert.equal(ledger.spentOf('fix', 'qa-a'), 1)
  assert.equal(ledger.spentOf('fix', 'qa-b'), 0, 'a QA node that never failed is charged nothing')
})

test('runEngine: a repair node that can never run is reported unreachable, not exhausted', async () => {
  const blocked = [
    { node_id: 'impl', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
    { node_id: 'verify', capability: 'x', hard_blocked_by: ['impl'], exit_artifacts: [] },
    { node_id: 'prep', capability: 'x', hard_blocked_by: ['verify'], exit_artifacts: [] },
    { node_id: 'repair', capability: 'x', hard_blocked_by: ['verify', 'prep'], exit_artifacts: [] }
  ]
  const agent = agentWith(ledgerFor(), {
    'load-dag': { nodes: blocked, completed: [], repair_loops: [{ ...LOOP, closure_node_ids: [] }] },
    impl: passed('impl'), verify: qaFailed('verify'), 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'needs_diagnosis')
  const finding = res.hardFailures[0].blocking_findings[0]
  assert.equal(finding.type, 'unreachable_repair_node')
  assert.match(finding.detail, /0 of 2 attempts spent/)
  assert.equal(agent.counters.repair, undefined)
})

test('runEngine: a structural failure on the repair node stops the run without a retry', async () => {
  // A recorded safety halt or a broken gate is not an attempt that fell short: dispatching
  // it again cannot make it truer, so the loop's budget does not apply to it.
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: qaFailed('verify'),
    repair: passed('repair'),
    'verify:repair': { node_id: 'repair', status: 'hard_fail',
      blocking_findings: [{ type: 'invalid_readiness_gate', detail: 'readiness gate unreadable' }] },
    'measure:repair': {},
    'commit:implement': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(res.hardFailures[0].blocking_findings[0].type, 'invalid_readiness_gate')
  assert.equal(agent.counters.repair, 1, 'a structural blocker is never re-dispatched')
})

test('runEngine: an interrupted dispatch keeps its charge across a restart', async () => {
  // The restart reads a charged attempt whose repair never finished. It must resume on
  // the remaining attempt, not re-grant the interrupted one.
  const dag = { nodes: nodes(), completed: ['implement'], repair_loops: [LOOP] }
  const ledger = ledgerFor({ verify: 1 })
  const agent = agentWith(ledger, {
    'load-dag': dag,
    verify: qaFailed('verify'),
    repair: passed('repair'),
    'commit:repair': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(ledger.spentOf('repair', 'verify'), 2,
    'the resumed run charges attempt 2, never attempt 1 again')
  assert.deepEqual(ledgerLabels(agent).filter(l => l.startsWith('repair-authorize:')),
    ['repair-authorize:repair'], 'and it authorizes exactly one further dispatch')
})

test('runEngine: one repair node serving two QA nodes budgets each of them separately', async () => {
  const sharedLoop = {
    scope: 'orders-export', qa_node_ids: ['verifyA', 'verifyB'],
    repair_node_id: 'repair', closure_node_ids: ['accept'], max_attempts: 1
  }
  const sharedNodes = [
    { node_id: 'implement', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
    { node_id: 'verifyA', capability: 'x', hard_blocked_by: ['implement'], exit_artifacts: [] },
    { node_id: 'verifyB', capability: 'x', hard_blocked_by: ['implement'], exit_artifacts: [] },
    { node_id: 'repair', capability: 'x', hard_blocked_by: ['verifyA', 'verifyB'], exit_artifacts: [] },
    { node_id: 'accept', capability: 'x', hard_blocked_by: ['repair'], exit_artifacts: [] }
  ]
  const dag = { nodes: sharedNodes, completed: [], repair_loops: [sharedLoop] }
  const ledger = ledgerFor({}, sharedLoop)
  const agent = agentWith(ledger, {
    'load-dag': dag,
    implement: passed('implement'),
    verifyA: [qaFailed('verifyA'), passed('verifyA')],
    verifyB: [qaFailed('verifyB'), passed('verifyB')],
    repair: passed('repair'),
    accept: passed('accept'),
    'commit:implement': {}, 'commit:verifyA': {}, 'commit:verifyB': {},
    'commit:repair': {}, 'commit:accept': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'complete')
  assert.equal(agent.counters.verifyA, 2, 'each QA node keeps its own attempt')
  assert.equal(agent.counters.verifyB, 2, 'a sibling QA node must not consume the budget')
  assert.equal(ledger.spentOf('repair', 'verifyA'), 1)
  assert.equal(ledger.spentOf('repair', 'verifyB'), 1)
  assert.deepEqual(ledgerLabels(agent).filter(l => l.startsWith('repair-authorize:')),
    ['repair-authorize:repair'],
    'one dispatch answering two QA nodes is ONE atomic grant charging one attempt of each')
})

test('runEngine: a ledger that cannot be read at all stops the run before any node', async () => {
  // The replacement for the old "no recorded attempt history" rule. Absence of records is
  // still never a fresh budget — but which absence matters has changed. An unreadable or
  // foreign ledger is untrusted state and stops the run; only `missing_ledger` may be
  // initialized, and only the helper decides that.
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith({ fromPrompt: () => ({ status: 'blocked', untrusted: 'unreadable_ledger',
    reason: 'Repair-authorization ledger is unreadable' }) },
    { 'load-dag': dag, implement: passed('implement'), 'commit:implement': {} })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(res.hardFailures[0].blocking_findings[0].type, 'invalid_repair_authorization')
  assert.match(res.hardFailures[0].blocking_findings[0].detail, /unreadable_ledger/)
  assert.equal(agent.counters.implement, undefined, 'no node runs on untrusted repair state')
  assert.equal(agent.counters['ledger:initialize'], undefined,
    'and a ledger that exists but cannot be read is never re-initialized')
})

test('runEngine: an unresolved authorization at startup blocks instead of resuming', async () => {
  // A grant that never reached an outcome leaves it unknown whether that attempt ran.
  // Resuming would either replay uncertain work or spend a budget twice, so the run stops
  // for reconciliation and does neither (ADR 0006).
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(makeLedgerDouble({
    unresolved: [{ authorization_id: 'grant-7', state: 'started',
      repair_node_id: 'repair', obligations: ['verify'] }]
  }), { 'load-dag': dag, implement: passed('implement'), 'commit:implement': {} })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(res.hardFailures[0].blocking_findings[0].type, 'invalid_repair_authorization')
  assert.match(res.hardFailures[0].blocking_findings[0].detail, /grant-7/)
  assert.match(res.hardFailures[0].blocking_findings[0].detail, /neither replays nor refunds/)
  assert.equal(agent.counters.implement, undefined, 'no node runs while an attempt is unaccounted for')
})

test('runEngine: only a missing ledger is initialized, and the helper proves it', async () => {
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const ledger = makeLedgerDouble({ missing: true })
  const agent = agentWith(ledger, {
    'load-dag': dag, implement: passed('implement'),
    verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'complete')
  const ops = ledger.calls.map(c => c.operation)
  assert.deepEqual(ops.slice(0, 3), ['consumption', 'initialize', 'consumption'],
    'consumption first; initialize only after the helper reported missing_ledger; then re-read')
  assert.equal(ops.filter(o => o === 'initialize').length, 1, 'and exactly once')
  const init = ledger.calls.find(c => c.operation === 'initialize')
  assert.match(init.run_id, /^run-[0-9a-f]{8}$/, 'a stable run identity, not a clock or a random value')
})

test('shared repair never charges an exhausted sibling while another still has budget', async () => {
  const loop = { qa_node_ids: ['qaA', 'qaB'], repair_node_id: 'repair', max_attempts: 2 }
  const dag = { nodes: [
    { node_id: 'qaA', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
    { node_id: 'qaB', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
    { node_id: 'repair', capability: 'x', hard_blocked_by: ['qaA', 'qaB'], exit_artifacts: [] }
  ], completed: [], repair_loops: [loop] }
  const ledger = ledgerFor({ qaA: 1 }, loop)
  const agent = agentWith(ledger, { 'load-dag': dag, qaA: qaFailed('qaA'), qaB: qaFailed('qaB'),
    repair: passed('repair'), 'measure:repair': {},
    'verify:repair': { node_id: 'repair', status: 'repair', blocking_findings: [{ type: 'code_gaps' }] } })
  const result = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(result.status, 'needs_diagnosis')
  assert.equal(ledger.spentOf('repair', 'qaA'), 2, 'qaA spent its last attempt and no more')
  assert.equal(ledger.spentOf('repair', 'qaB'), 2, 'qaB kept its own, untouched by its sibling')
  for (const request of ledger.calls.filter(c => c.operation === 'authorize')) {
    assert.ok(!(request.obligations.includes('qaA') && (ledger.calls.filter(c =>
      c.operation === 'authorize' && c.obligations.includes('qaA')).length > 2)),
      'an exhausted sibling is never named in a further grant')
  }
})

test('overlapping QA and repair roles cannot absorb another terminal failure', async () => {
  const first = { qa_node_ids: ['qa1'], repair_node_id: 'R', max_attempts: 2 }
  const second = { qa_node_ids: ['R'], repair_node_id: 'R2', max_attempts: 2 }
  const node = (id, deps = []) => ({ node_id: id, capability: 'x', hard_blocked_by: deps, exit_artifacts: [] })
  const agent = agentWith(makeLedgerDouble(), {
    'load-dag': { nodes: [node('qa1'), node('trigger'), node('R', ['qa1']),
      node('other', ['trigger']), node('R2', ['R'])], completed: [],
      repair_loops: [first, second] },
    qa1: qaFailed('qa1'), trigger: passed('trigger'), R: qaFailed('R'), R2: passed('R2'),
    other: { ...qaFailed('other'), artifacts_written: [], blocking_findings: [{ type: 'invalid_artifact_gate' }] }
  })
  const result = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(result.status, 'needs_diagnosis')
  assert.equal(agent.counters.other, 1)
  assert.equal(agent.counters.R, 1)
  assert.equal(agent.counters.R2, undefined)
  assert.ok(result.hardFailures.some(f => f.node_id === 'other'))
})

test('an obligation the trusted ledger does not list has provably spent nothing', async () => {
  // This replaces the old "every QA node must state its attempts" rule, and why it can be
  // replaced is the whole point of the ledger. That rule existed because an agent
  // summarizing workflow.json could silently omit a QA node, and an omission was
  // indistinguishable from a zero. The ledger's origin is verified when it is created —
  // `initialize` refuses a workflow that already shows execution — so an obligation with
  // no entry really has no history. Absence is trustworthy only because the document is.
  const sharedLoop = {
    scope: 'orders-export', qa_node_ids: ['verifyA', 'verifyB'],
    repair_node_id: 'repair', closure_node_ids: [], max_attempts: 1
  }
  const sharedNodes = [
    { node_id: 'verifyA', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
    { node_id: 'verifyB', capability: 'x', hard_blocked_by: [], exit_artifacts: [] },
    { node_id: 'repair', capability: 'x', hard_blocked_by: ['verifyA', 'verifyB'], exit_artifacts: [] }
  ]
  // verifyA has spent its only attempt; verifyB is simply absent from the ledger.
  const ledger = makeLedgerDouble({ spent: { 'repair::verifyA': 1 } })
  const agent = agentWith(ledger, {
    'load-dag': { nodes: sharedNodes, completed: [], repair_loops: [sharedLoop] },
    verifyA: qaFailed('verifyA'), verifyB: qaFailed('verifyB'),
    repair: passed('repair'), 'measure:repair': {}, 'commit-failures': {},
    'verify:repair': { node_id: 'repair', status: 'repair', blocking_findings: [{ type: 'code_gaps' }] }
  })
  const res = await core.runEngine({ agent, pipeline, phase: cappedPhase() })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(ledger.spentOf('repair', 'verifyA'), 1, 'the exhausted sibling is not charged again')
  assert.equal(ledger.spentOf('repair', 'verifyB'), 1, 'and the unlisted one gets its declared attempt')
  assert.deepEqual(ledger.calls.filter(c => c.operation === 'authorize').map(g => g.obligations),
    [['verifyB']], 'the grant names only the obligation that still had budget')
})

// --- the budget counts attempts without progress (ADR 0017) ---

const qaFailedWith = (id, count) => ({ ...qaFailed(id), blocking_count: count })

test('runEngine: a loop whose QA verdicts keep falling runs past the declared budget', async () => {
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const counts = [9, 7, 5, 3, 2]
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: idx => (idx < counts.length ? qaFailedWith('verify', counts[idx]) : passed('verify')),
    repair: passed('repair'),
    accept: passed('accept'),
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete')
  assert.ok(counts.length > LOOP.max_attempts, 'the scenario needs more repairs than the budget')
  assert.equal(agent.counters.repair, counts.length, 'every falling verdict earned another attempt')
  const ids = agent.calls.filter(c => c.label === 'repair-authorize:repair')
    .map(c => /"authorization_id":"([^"]+)"/.exec(c.prompt)[1])
  assert.equal(new Set(ids).size, ids.length, 'a renewed count never reuses a dispatch identity')
})

test('runEngine: verdicts that stop falling spend the declared budget and stop the run', async () => {
  const dag = { nodes: nodes(), completed: [], repair_loops: [LOOP] }
  const counts = [9, 4, 4, 6, 4, 4]
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    verify: idx => qaFailedWith('verify', counts[Math.min(idx, counts.length - 1)]),
    repair: passed('repair'),
    'commit:implement': {}, 'commit:repair': {}, 'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'needs_diagnosis')
  // one attempt that made progress (9 -> 4), then max_attempts in a row that did not
  assert.equal(agent.counters.repair, 1 + LOOP.max_attempts)
})

// --- inline review: a node revises its own output before anything consumes it ---

const reviewed = () => nodes().map(n => n.node_id === 'implement'
  ? { ...n, node_spec_path: 'specs/implement.md', inline_review: { qa_node_id: 'verify' } } : n)
const review = (count) => ({ node_id: 'implement', status: count ? 'findings' : 'passed',
  blocking_count: count, findings_path: '.allforai/bootstrap/inline-review/implement.json' })

test('runEngine: a reviewed node revises until its review passes, then is committed once', async () => {
  const dag = { nodes: reviewed(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    'inline-review:implement:1': review(4),
    'inline-review:implement:2': review(1),
    'inline-review:implement:3': review(0),
    verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete')
  assert.equal(agent.counters.implement, 3, 'the original run and two revisions')
  assert.equal(agent.counters['commit:implement'], 1)
  const revision = agent.calls.filter(c => c.label === 'implement')[1].prompt
  assert.match(revision, /inline review 1/)
  assert.match(revision, /\.allforai\/bootstrap\/inline-review\/implement\.json/)
  const order = agent.calls.map(c => c.label).filter(l => l === 'verify' || l.startsWith('inline-review:'))
  assert.equal(order[order.length - 1], 'verify', 'the QA node runs only after the review is over')
})

test('runEngine: a review that stops finding fewer problems lets the node through to its QA node', async () => {
  const dag = { nodes: reviewed(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: passed('implement'),
    'inline-review:implement:1': review(3),
    'inline-review:implement:2': review(3),
    'inline-review:implement:3': review(3),
    verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'complete', 'an unconverged review is never why a run stops')
  assert.equal(agent.counters['inline-review:implement:3'], 1)
  assert.equal(agent.counters['inline-review:implement:4'], undefined)
  assert.equal(agent.counters.implement, 3)
})

test('runEngine: a revision that fails the node fails it; a node without the declaration is never reviewed', async () => {
  const dag = { nodes: reviewed(), completed: [], repair_loops: [LOOP] }
  const agent = agentWith(ledgerFor(), {
    'load-dag': dag,
    implement: [passed('implement'), { node_id: 'implement', outcome: 'hard_fail', artifacts_written: [],
      blocking_findings: [{ type: 'cross_node', detail: 'revision broke the build' }] }],
    'inline-review:implement:1': review(2),
    'commit-failures': {}
  })
  const res = await core.runEngine({ agent, pipeline })
  assert.equal(res.status, 'needs_diagnosis')
  assert.equal(agent.counters['commit:implement'], undefined)

  const plain = agentWith(ledgerFor(), {
    'load-dag': { nodes: nodes(), completed: [], repair_loops: [LOOP] },
    implement: passed('implement'), verify: passed('verify'), repair: passed('repair'), accept: passed('accept'),
    'commit:implement': {}, 'commit:verify': {}, 'commit:repair': {}, 'commit:accept': {}
  })
  assert.equal((await core.runEngine({ agent: plain, pipeline })).status, 'complete')
  assert.equal(plain.calls.some(c => c.label.startsWith('inline-review:')), false)
})

test('inlineReviewPrompt keeps the reviewer independent and writing one file', () => {
  const prompt = core.inlineReviewPrompt(reviewed()[0], 2)
  assert.match(prompt, /You did not produce its output and you change none of it/)
  assert.match(prompt, /specs\/implement\.md/)
  assert.match(prompt, /Node verify will judge this output later/)
  assert.match(prompt, /\.allforai\/bootstrap\/inline-review\/implement\.json/)
  assert.match(prompt, /and nothing else/)
})
