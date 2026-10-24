import assert from "node:assert/strict";
import test from "node:test";
import { useScreening } from "../src/features/cv_workspace/screening/useScreening.js";
const workspace = (id) => ({
  job: { id },
  matches: [],
  eligible_ids: [],
  search: null,
  active_search: null,
});
function fixture(onAction) {
  return async (path, options = {}) => {
    if (options.method) return onAction?.(path, options) || { id: "queued" };
    if (path.includes("/ranking"))
      return {
        candidates: [],
        total: 0,
        scored_total: 0,
        email_available: 0,
        cohort: null,
      };
    if (path.endsWith("/batches")) return [];
    if (path.includes("/shortlist")) return { candidates: [], total: 0 };
    if (path.includes("/results/"))
      return { id: "result", cv_id: "cv", contact: { name: "Test" } };
    return workspace(path.split("/")[4].split("?")[0]);
  };
}
function clock() {
  const callbacks = new Map();
  let next = 0;
  return {
    callbacks,
    schedule: (callback) => {
      callbacks.set(++next, callback);
      return next;
    },
    cancel: (id) => callbacks.delete(id),
    tick: async () => {
      const entry = callbacks.entries().next().value;
      if (entry) {
        callbacks.delete(entry[0]);
        await entry[1]();
      }
    },
  };
}

test("loading and polling never enqueue semantic search or scoring", async () => {
  let actions = 0;
  const timer = clock();
  const screen = useScreening(
    "scoring",
    fixture(() => {
      actions++;
    }),
    timer.schedule,
    timer.cancel,
  );
  await screen.load("job-a");
  await timer.tick();
  assert.equal(actions, 0);
  assert.equal(screen.data.value.job.id, "job-a");
  screen.stop();
  assert.equal(timer.callbacks.size, 0);
});
test("search settings are submitted once and persisted progress is polled", async () => {
  const calls = [];
  const timer = clock();
  const screen = useScreening(
    "search",
    fixture((path, options) => {
      calls.push({ path, options });
      return { id: "search" };
    }),
    timer.schedule,
    timer.cancel,
  );
  await screen.load("job");
  await screen.search({
    cv_ids: ["one-cv"],
    retry_failed: false,
  });
  await timer.tick();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, "/cv-workspace/screening/jobs/job/search");
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    cv_ids: ["one-cv"], retry_failed: false,
  });
  screen.stop();
});
test("scoring sends only explicitly selected CV identifiers", async () => {
  let body;
  const screen = useScreening(
    "scoring",
    fixture((path, options) => {
      body = JSON.parse(options.body);
      return { id: "batch" };
    }),
    () => 1,
    () => {},
  );
  await screen.load("job");
  await screen.score({
    search_id: "search",
    cv_ids: ["matched", "close"],
    provider: "gemini",
    model: "fast",
  });
  assert.deepEqual(body.cv_ids, ["matched", "close"]);
  assert.equal(body.timeout_seconds, undefined);
  assert.equal(body.max_attempts, undefined);
  screen.stop();
});
test("changing jobs ignores slow earlier ranking responses", async () => {
  let release;
  const base = fixture();
  const screen = useScreening(
    "scoring",
    async (path, options) =>
      path.startsWith("/cv-workspace/screening/jobs/old?")
        ? new Promise((resolve) => {
            release = resolve;
          })
        : base(path, options),
    () => 1,
    () => {},
  );
  const pending = screen.load("old");
  await screen.load("new");
  release(workspace("old"));
  await pending;
  assert.equal(screen.data.value.job.id, "new");
  screen.stop();
});
test("cancellation targets the search or scoring batch without starting new work", async () => {
  const paths = [];
  const screen = useScreening(
    "scoring",
    fixture((path) => {
      paths.push(path);
      return { id: "cancelled" };
    }),
    () => 1,
    () => {},
  );
  await screen.load("job");
  await screen.cancelSearch("search-id");
  await screen.cancelBatch("batch-id");
  assert.deepEqual(paths, [
    "/cv-workspace/screening/jobs/job/search/search-id/cancel",
    "/cv-workspace/screening/jobs/job/batches/batch-id/cancel",
  ]);
  screen.stop();
});
test("contact edits use the private CV endpoint and refresh displayed contact", async () => {
  let action;
  const screen = useScreening(
    "scoring",
    fixture((path, options) => {
      action = { path, options };
      return { name: "Reviewed", email: "reviewed@example.invalid" };
    }),
    () => 1,
    () => {},
  );
  await screen.load("job");
  await screen.openDetail("result");
  await screen.saveContact("cv", {
    name: "Reviewed",
    email: "reviewed@example.invalid",
    phone: null,
    address: null,
  });
  assert.equal(action.options.method, "PATCH");
  assert.equal(action.path, "/cv-workspace/screening/jobs/job/files/cv/contact");
  assert.equal(screen.detail.value.contact.email, "reviewed@example.invalid");
  screen.stop();
});


test('scoring workspace loads the unscored shortlist and paginates it', async () => {
  const paths = []
  const base = fixture()
  const screen = useScreening('scoring', async (path, options) => {
    paths.push(path)
    if (path.includes('/shortlist')) return { candidates: [{ cv_id: 'pending', eligible: true }], total: 30 }
    return base(path, options)
  }, () => 1, () => {})
  await screen.load('job')
  assert.equal(screen.shortlist.value.candidates[0].cv_id, 'pending')
  await screen.filterShortlist(25)
  assert.ok(paths.includes('/cv-workspace/screening/jobs/job/shortlist?limit=25&offset=25'))
  screen.stop()
})

test('individual semantic cancellation targets only the selected CV item', async () => {
  const paths = []
  const screen = useScreening('search', fixture(path => { paths.push(path); return {id:'cancelled'} }), () => 1, () => {})
  await screen.load('job')
  await screen.cancelMatch('batch', 'cv-item')
  assert.deepEqual(paths, ['/cv-workspace/screening/jobs/job/search/batch/items/cv-item/cancel'])
  screen.stop()
})


test('saved invitation email updates only its CV in ranking and open details', async () => {
  const screen = useScreening('scoring', fixture(), () => 1, () => {})
  await screen.load('job')
  screen.ranks.value = { candidates: [{ cv_id: 'cv', contact: { name: 'Alex', email: null } }, { cv_id: 'other', contact: { email: 'other@example.com' } }], email_available: 1 }
  await screen.openDetail('result')
  screen.updateContact('cv', { name: 'Alex', email: 'correct@example.com', confirmed: true })
  assert.equal(screen.ranks.value.candidates[0].contact.email, 'correct@example.com')
  assert.equal(screen.ranks.value.candidates[1].contact.email, 'other@example.com')
  assert.equal(screen.ranks.value.email_available, 2)
  assert.equal(screen.detail.value.contact.email, 'correct@example.com')
  screen.stop()
})


test('a ranking read started before an email save cannot restore the old recipient', async () => {
  const base = fixture()
  let hold = false
  let release
  const previous = { candidates: [{ cv_id: 'cv', contact: { email: 'wrong@example.com' } }], email_available: 1 }
  const timer = clock()
  const screen = useScreening('scoring', async (path, options) => {
    if (path.includes('/ranking')) return hold ? new Promise((resolve) => { release = resolve }) : previous
    return base(path, options)
  }, timer.schedule, timer.cancel)
  await screen.load('job')
  hold = true
  const pending = screen.refresh()
  screen.updateContact('cv', { email: 'correct@example.com' })
  release(previous)
  await pending
  assert.equal(screen.ranks.value.candidates[0].contact.email, 'correct@example.com')
  assert.equal(timer.callbacks.size, 1)
  screen.stop()
})
