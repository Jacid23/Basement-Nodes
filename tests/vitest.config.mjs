import { fileURLToPath } from 'node:url';

export default {
  esbuild: { jsx: 'automatic' },
  root: fileURLToPath(new URL('..', import.meta.url)),
  resolve: { alias: {
    '../../scripts/app.js': fileURLToPath(new URL('./comfy_app_stub.js', import.meta.url)),
    '../../scripts/api.js': fileURLToPath(new URL('./comfy_api_stub.js', import.meta.url)),
    '../../scripts/widgets.js': fileURLToPath(new URL('./comfy_widgets_stub.js', import.meta.url)),
  } },
  test: { environment: 'jsdom', include: ['tests/*.test.js'], pool: 'forks', poolOptions: { forks: { singleFork: true } } },
};
