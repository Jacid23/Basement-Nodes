import { app } from '../../scripts/app.js';
import { api } from '../../scripts/api.js';

// One Queue press = the whole story, always starting from the first shot.
// When the graph has an active Basement Story Loader, Queue asks the server
// how many shots the story (and its shots filter) has, then queues one job
// per shot with "run" set to 0, 1, 2... A batch count above 1 repeats the
// whole set. Graphs without a Story Loader queue exactly as before.

const NODE = 'BasementStoryLoader';

// Run values in the order they must be queued. "Queue front" (number -1)
// puts each job ahead of the last, so it is queued in reverse to still play
// in story order.
export function runOrder(count, batchCount, front) {
  const runs = Array.from({ length: count * Math.max(1, batchCount || 1) }, (_, run) => run);
  return front ? runs.reverse() : runs;
}

function activeLoader(graph) {
  return (graph?._nodes || []).find((node) => node.comfyClass === NODE && node.mode === 0);
}

function notify(detail) {
  const toast = app.extensionManager?.toast;
  if (toast) toast.add({ severity: 'error', summary: 'Story Loader', detail, life: 8000 });
  else alert(`Story Loader: ${detail}`);
}

let installed = false;
app.registerExtension({
  name: 'Basement.StoryLoader',
  beforeRegisterNodeDef(_nodeType, nodeData) {
    if (nodeData.name !== NODE || installed) return;
    installed = true;
    const queuePrompt = app.queuePrompt.bind(app);
    app.queuePrompt = async (number, batchCount = 1, options) => {
      const loader = activeLoader(app.graph);
      const widget = (name) => loader?.widgets?.find((item) => item.name === name);
      const run = widget('run');
      if (!loader || !run) return queuePrompt(number, batchCount, options);

      const query = new URLSearchParams({ story: String(widget('story')?.value ?? ''), shots: String(widget('shots')?.value ?? '') });
      let info;
      try {
        const response = await api.fetchApi(`/basement/story_shots?${query}`, { cache: 'no-store' });
        info = await response.json();
        if (!response.ok) throw new Error(info.error || response.statusText);
      } catch (error) {
        notify(error.message);
        return false;
      }

      let result = true;
      try {
        for (const value of runOrder(info.count, batchCount, number === -1)) {
          run.value = value;
          result = await queuePrompt(number, 1, options);
          if (result === false) break;
        }
      } finally {
        run.value = 0;
        app.graph.setDirtyCanvas(true, true);
      }
      return result;
    };
  },
});
